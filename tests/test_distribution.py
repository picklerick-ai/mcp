"""Check every directory entry against the endpoint and the shipped skill."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from picklerick_mcp import __version__
from picklerick_mcp.setup import ENDPOINT
from picklerick_mcp.skill_manifest import DISCOVERY, local_plan
from scripts.package_marketplace import build


ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(unittest.TestCase):
    def test_claude_marketplace_installs_only_the_connected_bundle(self):
        entry, = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())["plugins"]
        self.assertEqual(entry["source"], "./plugins/claude-code")
        self.assertEqual(entry["name"], "picklerick")
        directory = ROOT / entry["source"]
        manifest = ".claude-plugin/plugin.json"
        icon = ".claude-plugin/icon.png"
        shared = {".mcp.json", "skills/picklerick/SKILL.md"}
        files = {path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()}
        self.assertEqual(files, {manifest, icon, "README.md", "LICENSE", *shared})
        for name in shared:
            self.assertEqual((directory / name).read_bytes(), (ROOT / name).read_bytes())
        expected = json.loads((ROOT / manifest).read_bytes())
        expected["privacyPolicyUrl"] = "https://www.picklerick.ai/privacy.html"
        self.assertEqual(json.loads((directory / manifest).read_bytes()), expected)
        png = (directory / icon).read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(png[12:16], b"IHDR")
        self.assertEqual(int.from_bytes(png[16:20], "big"), 512)
        self.assertEqual(int.from_bytes(png[20:24], "big"), 512)
        self.assertLess(len(png), 2_000_000)

    def test_claude_directory_contains_only_bundled_guides(self):
        root = ROOT / "plugins/claude"
        guides = {"webhook-replay", "cursor-pagination", "stale-search"}
        expected = {"README.md", "LICENSE", ".claude-plugin/plugin.json", ".claude-plugin/icon.png"}
        expected.update(f"skills/{guide}/SKILL.md" for guide in guides)
        paths = list(root.rglob("*"))
        self.assertFalse(any(path.is_symlink() for path in paths))
        self.assertEqual({path.relative_to(root).as_posix() for path in paths if path.is_file()}, expected)
        manifest = json.loads((root / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(manifest["version"], "0.6.2")
        self.assertEqual(set(manifest), {"name", "version", "description", "author", "license"})
        self.assertEqual(manifest["author"], {"name": "PickleRick"})
        self.assertNotRegex(json.dumps(manifest), r"(?i)https?://|[a-z0-9]+\.[a-z]{2,}\b")
        self.assertEqual((root / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertGreaterEqual(len((root / "README.md").read_text().split()), 40)
        for guide in guides:
            body = (root / "skills" / guide / "SKILL.md").read_text()
            header, text = body.removeprefix("---\n").split("\n---\n", 1)
            self.assertEqual(header.splitlines()[0], f"name: {guide}")
            self.assertEqual(len(header.splitlines()), 2)
            self.assertTrue(header.splitlines()[1].startswith("description: "))
            self.assertGreater(len(text.split()), 100)
            self.assertNotRegex(body, r"(?i)https?://|!`|mcp__|get_skill_installation|\$ARGUMENTS")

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
