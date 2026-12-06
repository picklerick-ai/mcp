import json
import unittest
from pathlib import Path
import tomllib

from picklerick_mcp import __version__

from picklerick_mcp.setup import ENDPOINT, matches_endpoint, pair


class SetupTests(unittest.TestCase):
    def test_release_and_native_endpoints_agree(self):
        root = Path(__file__).resolve().parents[1]
        project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
        self.assertEqual(project["version"], __version__)
        for file in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
            self.assertEqual(json.loads((root / file).read_text())["version"], __version__)
        for file in (".mcp.json", "mcp.json"):
            self.assertEqual(json.loads((root / file).read_text())["mcpServers"]["picklerick"]["url"], ENDPOINT)

    def test_url_equivalence(self):
        self.assertTrue(matches_endpoint("HTTPS://WWW.PICKLERICK.AI:443/mcp/account/"))
        for url in [ENDPOINT + s for s in ["//", "?", "?foo", "#", "/alt"]]:
            self.assertFalse(matches_endpoint(url), url)
        for url in [
            "https://a@www.picklerick.ai/mcp/account",
            ENDPOINT.replace("account", "Account"),
            ENDPOINT.replace("/mcp", ":444/mcp"),
            ENDPOINT.replace("https:", "http:"),
        ]:
            self.assertFalse(matches_endpoint(url), url)

    @staticmethod
    def codex(name, url=ENDPOINT, enabled=True, auth="not_logged_in", **transport):
        return {
            "name": name,
            "enabled": enabled,
            "auth_status": auth,
            "transport": {"type": "streamable_http", "url": url, **transport},
        }

    def assert_flow(self, host, outputs, commands):
        pending = list(outputs)

        def read(args):
            expected, output = pending.pop(0)
            self.assertEqual(args, expected)
            return output

        actions = []

        def run(args, check):
            self.assertTrue(check)
            self.assertLess(
                len(pending), len(outputs), "Inspect the inventory before writing."
            )
            actions.append(args)

        name = pair(host, read=read, run=run)
        self.assertEqual(actions, commands)
        self.assertEqual(pending, [])
        return name

    def test_matching_codex_and_login(self):
        for state, commands in [
            ("o_auth", []),
            ("not_logged_in", [["codex", "mcp", "login", "existing"]]),
        ]:
            row = self.codex(
                "existing", url="https://WWW.picklerick.ai:443/mcp/account/", auth=state
            )
            self.assertEqual(
                self.assert_flow(
                    "codex",
                    [(["codex", "mcp", "list", "--json"], json.dumps([row]))],
                    commands,
                ),
                "existing",
            )

    def test_conflicts_are_preserved(self):
        rows = [
            self.codex("picklerick-account", enabled=False),
            self.codex("picklerick-account-2", bearer_token_env_var="EXAMPLE"),
            self.codex("picklerick-account-3", url=ENDPOINT + "?x=1"),
        ]
        chosen = "picklerick-account-4"
        self.assert_flow(
            "codex",
            [
                (["codex", "mcp", "list", "--json"], json.dumps(rows)),
                (
                    ["codex", "mcp", "list", "--json"],
                    json.dumps(rows + [self.codex(chosen, auth="o_auth")]),
                ),
            ],
            [["codex", "mcp", "add", chosen, "--url", ENDPOINT]],
        )

    def test_claude_inspects_matching_url_and_authentication(self):
        name = "existing"
        for status, headers, expected_name, actions in [
            ("✓ Connected", "", name, []),
            ("⚠ Needs authentication", "", name, [["claude", "mcp", "login", name]]),
            (
                "✓ Connected",
                "  Headers:\n    X-Example: value\n",
                "picklerick-account",
                [
                    [
                        "claude",
                        "mcp",
                        "add",
                        "--scope",
                        "user",
                        "--transport",
                        "http",
                        "picklerick-account",
                        ENDPOINT,
                    ],
                    ["claude", "mcp", "login", "picklerick-account"],
                ],
            ),
        ]:
            listing = (
                f"Checking MCP server health…\n\n{name}: {ENDPOINT} (HTTP) - {status}\n"
            )
            detail = f"{name}:\n  Type: http\n  URL: {ENDPOINT}\n{headers}"
            outputs = [
                (["claude", "mcp", "list"], listing),
                (["claude", "mcp", "get", name], detail),
            ]
            self.assertEqual(
                self.assert_flow("claude", outputs, actions), expected_name
            )

    def test_malformed_inventory_stops_before_writes(self):
        for host, data in [("claude", "Unexpected output"), ("codex", "{}")]:
            with self.assertRaises(ValueError):
                pair(
                    host,
                    lambda _: data,
                    lambda *args, **kwargs: self.fail("unexpected write"),
                )
