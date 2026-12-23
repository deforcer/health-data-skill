"""Exercise the explicit updater against an isolated local Git remote, without networking."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install
import update


@unittest.skipUnless(shutil.which("git"), "Optional updater needs Git")
class Update(unittest.TestCase):
    def git(self, path, *args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                path,
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "core.autocrlf=false",
                *args,
            ],
            stderr=subprocess.PIPE,
            encoding="utf-8",
        ).strip()

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name).resolve()
        self.source = self.folder / "source"
        self.space = self.folder / "Клиент example"
        self.destination = self.space / ".agents" / "skills" / install.NAME
        self.remote = self.folder / "upstream.git"
        self.space.mkdir()
        self.source.mkdir()
        self.git(self.folder, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.git(self.source, "init", "--initial-branch=main")
        self.git(self.source, "remote", "add", "origin", str(self.remote))
        self.enterContext(patch.object(install, "BASE", self.source))
        self.enterContext(patch.object(install, "FILES", ("SKILL.md",)))
        self.enterContext(patch.object(update, "ORIGINS", {str(self.remote)}))
        self.first = self.publish("first")
        self.git(self.folder, "clone", str(self.remote), str(self.destination))
        self.second = self.publish("second")

    def publish(self, text, local_only=False):
        (self.source / "SKILL.md").write_text(text, encoding="utf-8")
        self.git(self.source, "add", "SKILL.md")
        self.git(self.source, "commit", "-m", "fixture")
        if not local_only:
            self.git(self.source, "push", "origin", "main")
        return self.git(self.source, "rev-parse", "HEAD")

    def test_opt_in_fast_forward_and_idempotence(self):
        self.assertEqual(update.sync(self.space, "codex"), ("available", self.second))
        self.assertEqual(self.git(self.destination, "rev-parse", "HEAD"), self.first)
        self.assertEqual(update.sync(self.space, "codex", True), ("updated", self.second))
        self.assertEqual((self.destination / "SKILL.md").read_text(), "second")
        self.assertEqual(update.sync(self.space, "codex", True), ("current", self.second))

    def test_local_edits_in_either_folder_stop_update(self):
        marker = self.source / "extra.txt"
        marker.write_text("local")
        with self.assertRaisesRegex(ValueError, "Local changes"):
            update.sync(self.space, "codex", True)
        marker.unlink()
        modified = self.destination / "SKILL.md"
        modified.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "Local changes"):
            update.sync(self.space, "codex", True)
        self.assertEqual(modified.read_text(), "preserve")

    def test_unpublished_source_stops_update(self):
        self.publish("private draft", local_only=True)
        with self.assertRaisesRegex(ValueError, "published main"):
            update.sync(self.space, "codex", True)
        self.assertEqual(self.git(self.destination, "rev-parse", "HEAD"), self.first)

    def test_wrong_provider_and_wrong_branch(self):
        self.git(self.destination, "switch", "-c", "custom")
        with self.assertRaisesRegex(ValueError, "main branch"):
            update.sync(self.space, "codex", True)
        self.git(self.source, "remote", "set-url", "origin", str(self.folder))
        with self.assertRaisesRegex(ValueError, "Unexpected origin"):
            update.sync(self.space, "codex", True)

    def test_managed_copy_and_local_override(self):
        path = install.install(self.space, "claude", False)
        head = self.publish("next")
        self.assertEqual(update.sync(self.space, "claude", True), ("updated", head))
        self.assertEqual((path / "SKILL.md").read_text(), "next")
        (path / "keep").write_text("edited")
        with self.assertRaisesRegex(ValueError, "Local files"):
            update.sync(self.space, "claude", True)
        self.assertTrue((path / "keep").exists())
