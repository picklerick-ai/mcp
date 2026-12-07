from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from picklerick_mcp.skill_manifest import DISCOVERY, RECEIPT
from picklerick_mcp.skill_policy import manage, STATE_DIR
from picklerick_mcp.skills import Conflict


class TaskSkills(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / ".claude" / "skills"

    def run_local(self, action, task=None):
        return manage(action, self.root, "claude",
                      None if action in {"enable-auto", "disable-auto", "policy"} else DISCOVERY,
                      task)

    def test_explicit_local_enable_and_two_sessions(self):
        self.assertFalse(self.run_local("policy")["enabled"])
        self.assertEqual(self.run_local("use", "first")["status"], "auto_disabled")
        self.assertFalse(self.root.exists())
        self.assertTrue(self.run_local("enable-auto")["enabled"])
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda t: self.run_local("use", t), ["first", "second", "first"]))
        self.assertEqual([r["status"] for r in results], ["leased"] * 3)
        self.assertFalse(self.run_local("disable-auto")["enabled"])
        self.assertEqual(self.run_local("use", "third")["status"], "auto_disabled")
        self.assertEqual(self.run_local("finish", "first")["status"], "still_in_use")
        self.assertEqual(self.run_local("finish", "first")["status"], "not_leased")
        self.assertTrue((self.root / DISCOVERY / "SKILL.md").exists())
        self.assertEqual(self.run_local("finish", "second")["status"], "uninstalled")
        self.assertFalse((self.root / DISCOVERY).exists())

    def test_existing_and_permanently_adopted_skills_survive(self):
        self.run_local("enable-auto")
        self.run_local("install")
        self.assertEqual(self.run_local("use", "first")["status"], "reused_permanent")
        self.assertEqual(self.run_local("finish", "first")["status"], "not_leased")
        self.run_local("uninstall")
        self.run_local("use", "first")
        self.assertEqual(self.run_local("install")["status"], "kept_permanently")
        self.assertEqual(self.run_local("finish", "first")["status"], "not_leased")
        self.assertEqual(self.run_local("status")["status"], "installed")
        self.assertNotIn("temporary_install_id", json.loads((self.root / DISCOVERY / RECEIPT).read_text()))

    def test_user_edits_preserved_and_retries_do_not_adopt(self):
        self.run_local("enable-auto")
        self.run_local("use", "first")
        doc = self.root / DISCOVERY / "SKILL.md"
        doc.write_text("my own edits")
        self.assertEqual(self.run_local("finish", "first")["status"], "preserved_modified")
        self.assertEqual(self.run_local("use", "again")["status"], "preserved_modified")
        self.assertEqual(doc.read_text(), "my own edits")

    def test_unknown_policy_is_preserved(self):
        self.run_local("enable-auto")
        target = self.root / STATE_DIR / "policy.json"
        target.write_text('{"other":"user choice"}')
        with self.assertRaises(Conflict):
            self.run_local("enable-auto")
        self.assertEqual(json.loads(target.read_text()), {"other": "user choice"})

    def test_task_id_bounds_and_foreign_dirs(self):
        self.run_local("enable-auto")
        with self.assertRaises(ValueError):
            self.run_local("use", "../../other")
        with self.assertRaises(ValueError):
            self.run_local("use")
        user = self.root / DISCOVERY
        user.mkdir()
        (user / "SKILL.md").write_text("independently installed")
        with self.assertRaises(Conflict):
            self.run_local("use", "new")
        self.assertEqual(self.run_local("finish", "new")["status"], "not_leased")
        self.assertTrue((user / "SKILL.md").exists())
