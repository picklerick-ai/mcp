"""Check every directory entry against the endpoint and the shipped skill."""

from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from picklerick_mcp import __version__
from picklerick_mcp.setup import ENDPOINT
from picklerick_mcp.skill_manifest import DISCOVERY, local_plan
from scripts.package_marketplace import build
from scripts.package_claude import build as claude_archive


ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(unittest.TestCase):
    def test_claude_both_channels_use_the_same_live_catalog_and_workflows(self):
        entry, = json.loads((ROOT / ".claude-plugin/marketplace.json").read_bytes())["plugins"]
        self.assertEqual((entry["name"], entry["source"]), ("picklerick", "./plugins/claude-code"))
        website = ROOT / "plugins/claude"
        direct = ROOT / entry["source"]
        common = {"connect", "find-fix", "workflows", "find-skill", "community"}
        for base, local in [(website, set()), (direct, {"manage-skills"})]:
            self.assertEqual({p.name for p in (base / "skills").iterdir()}, common | local)
            self.assertEqual((ROOT / "LICENSE").read_bytes(), (base / "LICENSE").read_bytes())
            self.assertEqual(json.loads((base / ".mcp.json").read_bytes()),
                             {"mcpServers": {"picklerick": {"type": "http", "url": ENDPOINT}}})
            plugin = json.loads((base / ".claude-plugin/plugin.json").read_bytes())
            self.assertEqual(plugin["name"], entry["name"])
            self.assertEqual(plugin["description"], entry["description"])
            self.assertEqual(plugin["author"], {"name": "PickleRick"})
            self.assertEqual(plugin["privacyPolicyUrl"], "https://www.picklerick.ai/privacy.html#hosted")
            self.assertGreater(tuple(map(int, plugin["version"].split("."))), (0, 6, 2))
            readme = (base / "README.md").read_text()
            self.assertIn(ENDPOINT, readme)
            self.assertIn(plugin["privacyPolicyUrl"], readme)
            png = (base / ".claude-plugin/icon.png").read_bytes()
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(png[12:16], b"IHDR")
            self.assertEqual([int.from_bytes(png[i:i + 4], "big") for i in (16, 20)], [512, 512])
            self.assertLess(len(png), 2_000_000)
            for name in common | local:
                path = Path("skills") / name / "SKILL.md"
                body = (base / path).read_text()
                header, text = body.removeprefix("---\n").split("\n---\n", 1)
                self.assertEqual(header.splitlines()[0], f"name: {name}")
                self.assertEqual(len(header.splitlines()), 2)
                self.assertTrue(header.splitlines()[1].startswith("description: "))
                self.assertNotIn("!`", text)
                if name in common:
                    self.assertEqual(body, (website / path).read_text())
        self.assertEqual((website / ".claude-plugin/plugin.json").read_bytes(),
                         (direct / ".claude-plugin/plugin.json").read_bytes())

    def test_claude_archives_reproduce_and_reject_unexpected_capabilities(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for edition in ("claude", "claude-code"):
                directory = Path("plugins") / edition
                copytree(ROOT / directory, root / directory)
                folder = root / directory
                def package():
                    return claude_archive(root / "dist", edition, root=root)
                path = package()
                first = path.read_bytes()
                self.assertEqual(first, package().read_bytes())
                with ZipFile(path) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(len(archive.namelist()), 10 + (edition == "claude-code"))
                    for member in archive.namelist():
                        self.assertEqual(archive.read(member), (folder / member).read_bytes())
                    self.assertEqual("skills/manage-skills/SKILL.md" in archive.namelist(),
                                     edition == "claude-code")
                extra = folder / "unlisted.md"
                extra.write_text("unlisted")
                with self.assertRaises(ValueError):
                    package()
                extra.unlink()
                link = folder / "linked"
                link.symlink_to(root / "dist", target_is_directory=True)
                with self.assertRaises(ValueError):
                    package()
                link.unlink()
                server = folder / ".mcp.json"
                config = json.loads(server.read_bytes())
                config["mcpServers"]["picklerick"]["headers"] = {"X-Example": "extra"}
                server.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    package()
                self.assertEqual(first, path.read_bytes())

    def test_registry_describes_only_the_hosted_account_endpoint(self):
        entry = json.loads((ROOT / "server.json").read_bytes())
        self.assertEqual(entry["name"], "io.github.picklerick-ai/mcp")
        self.assertEqual(entry["version"], __version__)
        self.assertLessEqual(len(entry["description"]), 100)
        self.assertEqual(entry["remotes"], [{"type": "streamable-http", "url": ENDPOINT}])
        self.assertNotIn("packages", entry)
        self.assertEqual(entry["repository"]["url"], "https://github.com/picklerick-ai/mcp")

    def test_personal_and_plugin_discovery_instructions_match(self):
        personal = local_plan(DISCOVERY, "codex")["files"][0]["text"]
        plugin = (ROOT / "skills/picklerick/SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(plugin, personal.replace("name: picklerick-discovery\n", "name: picklerick\n", 1))
        setup = plugin.split("## Connect once", 1)[1].split("##", 1)[0]
        self.assertIn("get_agent_connection", setup)
        self.assertNotIn("search_answers", setup)

    def test_portable_skill_routes_prompt_requests_without_a_memory_grant(self):
        with TemporaryDirectory() as tmp, ZipFile(build(Path(tmp))) as archive:
            skill = archive.read("skills/picklerick/SKILL.md").decode()
            header, body = skill.removeprefix("---\n").split("\n---\n", 1)
            self.assertIn("prompts, templates or industry workflows", header)
            self.assertIn("does not name PickleRick", header)
            routing = body.split("## Choose a relevant starting point")[1].split("##")[0]
            for tool in ("browse_workflows", "get_prompt_template"):
                self.assertIn(tool, routing)
            self.assertNotIn("recall", routing)
            self.assertIn("A catalog miss is not a request to access personal preferences", routing)
            self.assertEqual(body.count("`recall`"), 1)
            self.assertIn("`recall` only when the user explicitly asks", body)
            self.assertIn("memory is already enabled", body)
            self.assertIn("`rate_answer` for a checked thread answer only with both "
                          "`assessment:write` and `community:post`", body)
            config = json.loads(archive.read("mcp.json"))["mcpServers"]["picklerick"]
            self.assertEqual(config, {"type": "streamable-http", "url": ENDPOINT})
            self.assertEqual(json.loads(archive.read("plugin.json"))["version"], __version__)

    def test_portable_and_directory_packages_are_independent_and_reproducible(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            portable = build(directory)
            digest = sha256(portable.read_bytes()).digest()
            self.assertEqual(sha256(build(directory).read_bytes()).digest(), digest)
            with ZipFile(portable) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "plugin.json", "mcp.json", "LICENSE", "assets/picklerick.svg", "skills/picklerick/SKILL.md",
                })
                for name in archive.namelist():
                    self.assertEqual(archive.read(name), (ROOT / name).read_bytes())
                plugin = json.loads(archive.read("plugin.json"))
                host = plugin["extensions"]["com.openai"]
                interface = host["interface"]
                for key in ("displayName", "shortDescription"):
                    self.assertLessEqual(len(interface[key]), 30)
                for relative in (host["onboardingSkill"], interface["logo"], interface["composerIcon"]):
                    self.assertIn(relative.removeprefix("./"), archive.namelist())
                self.assertNotIn("extensions", json.loads(archive.read("mcp.json"))["mcpServers"]["picklerick"])

            for url in ("http://www.picklerick.ai/example", "https://other.example/terms",
                        "https://www.picklerick.ai/terms?private=value"):
                with self.assertRaises(ValueError):
                    build(directory, url)
            sample = "https://www.picklerick.ai/example-terms-for-local-tests"
            with ZipFile(build(directory, sample)) as archive:
                self.assertEqual(set(archive.namelist()), {
                    ".codex-plugin/plugin.json", ".mcp.json", "LICENSE", "assets/picklerick.svg",
                    "skills/picklerick/SKILL.md",
                })
                codex = json.loads(archive.read(".codex-plugin/plugin.json"))
                self.assertEqual(codex["interface"], {**interface, "termsOfServiceURL": sample})
                server = json.loads(archive.read(".mcp.json"))["mcpServers"]["picklerick"]
                self.assertEqual(server["url"], ENDPOINT)
                self.assertNotIn("headers", server)
                auth = server["extensions"]["com.openai"]["auth"]
                self.assertEqual(auth["type"], "oauth")
                self.assertEqual(auth["client"], {"mode": "dcr"})
                for key, endpoint in (("registrationUrl", "register"), ("authorizationUrl", "authorize"),
                                      ("tokenUrl", "token")):
                    self.assertEqual(auth[key], f"https://www.picklerick.ai/agent/oauth/{endpoint}")
