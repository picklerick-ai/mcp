"""Host lifecycle tests use only isolated personal skills directories."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from picklerick_mcp.skill_manifest import DISCOVERY, HOST_PATHS, RECEIPT, local_plan, skill_pins
from picklerick_mcp.skills import Conflict, apply_local, inspect_install


class LocalSkillsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.root = self.home / ".agents" / "skills"
        self.plan = local_plan(DISCOVERY, "codex")
        self.remove = local_plan(DISCOVERY, "codex", "uninstall")
        self.path = self.root / DISCOVERY

    def test_all_hosts_and_install_remove_idempotency(self):
        for host, personal in HOST_PATHS.items():
            root = self.home / personal
            add, remove = local_plan(DISCOVERY, host), local_plan(DISCOVERY, host, "uninstall")
            self.assertEqual(apply_local(remove, root), "already_absent")
            self.assertFalse(root.exists())
            self.assertEqual(apply_local(add, root), "installed")
            self.assertEqual(apply_local(add, root), "already_installed")
            self.assertIn("Search PickleRick", (root / DISCOVERY / "SKILL.md").read_text())
            other = root / "another-skill"
            other.mkdir()
            self.assertEqual(apply_local(remove, root), "uninstalled")
            self.assertEqual(apply_local(remove, root), "already_absent")
            self.assertTrue(other.is_dir())

    def test_unowned_and_locally_edited_directories_survive(self):
        self.path.mkdir(parents=True)
        for action in (self.plan, self.remove):
            with self.assertRaises(Conflict):
                apply_local(action, self.root)
        self.assertTrue(self.path.is_dir())
        self.path.rmdir()
        apply_local(self.plan, self.root)
        (self.path / "personal.txt").write_text("retain me")
        with self.assertRaises(Conflict):
            apply_local(self.remove, self.root)
        self.assertEqual((self.path / "personal.txt").read_text(), "retain me")
        (self.path / "personal.txt").unlink()
        (self.path / "SKILL.md").write_text("my edits")
        with self.assertRaises(Conflict):
            apply_local(self.remove, self.root)
        self.assertEqual((self.path / "SKILL.md").read_text(), "my edits")

    def test_receipt_and_symlink_conflicts(self):
        apply_local(self.plan, self.root)
        (self.path / RECEIPT).write_text("{}")
        with self.assertRaises(Conflict):
            apply_local(self.remove, self.root)
        (self.path / RECEIPT).write_text(json.dumps(self.plan["receipt"]))
        external = self.home / "original"
        external.write_text("unchanged")
        (self.path / "SKILL.md").unlink()
        (self.path / "SKILL.md").symlink_to(external)
        with self.assertRaises(Conflict):
            apply_local(self.remove, self.root)
        alias = self.home / "redirected"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(Conflict):
            apply_local(self.plan, alias)
        self.assertEqual(external.read_text(), "unchanged")

    def test_failed_fetch_leaves_no_partial_install(self):
        plan = local_plan("code-review", "codex")
        with self.assertRaisesRegex(ValueError, "reviewed revision"):
            apply_local(plan, self.root, fetch=lambda spec: b"different")
        self.assertFalse((self.root / "code-review").exists())
        self.assertFalse(list(self.root.parent.glob(".picklerick-stage-*")))

    def test_hashes_are_pinned_and_paths_stay_below_target(self):
        for name, pin in skill_pins().items():
            plan = local_plan(name, "claude")
            self.assertRegex(pin["commit"], "^[a-f0-9]{40}$")
            self.assertIn("SKILL.md", plan["receipt"]["sha256"])
            self.assertTrue(any("license" in f["path"].lower() for f in plan["files"]))
            for f in plan["files"]:
                self.assertEqual(f["url"].split("/")[5], pin["commit"])
                self.assertTrue(f["url"].startswith("https://raw.githubusercontent.com/"))
                self.assertFalse(set(Path(f["path"]).parts) & {"..", "."})
                self.assertFalse(Path(f["path"]).is_absolute())
                self.assertNotIn("\\", f["path"])
                self.assertRegex(f["sha256"], "^[a-f0-9]{64}$")
        with self.assertRaises(ValueError):
            local_plan("../arbitrary", "claude")
        with self.assertRaises(ValueError):
            local_plan(DISCOVERY, "unknown")

    def test_concurrent_repeat_has_one_complete_copy(self):
        with ThreadPoolExecutor(4) as threads:
            results = list(threads.map(lambda _: apply_local(self.plan, self.root), range(4)))
        self.assertEqual(sorted(results), ["already_installed"] * 3 + ["installed"])
        self.assertEqual(inspect_install(self.path, self.plan), "installed")
