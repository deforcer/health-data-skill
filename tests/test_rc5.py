"""Cross-platform checks use disposable workspaces and the shipped archive."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_workflows import ROOT, documents


class Diagnostics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()

    def probe(self, *args, env=None, exit_code=0, helper=None):
        job = subprocess.run(
            [sys.executable, "-I", "-B", helper or ROOT / "scripts/health.py", "doctor", *args],
            cwd=self.work,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(job.returncode, exit_code, job.stderr + job.stdout[:220])
        return json.loads(job.stdout)

    def test_missing_optional_tools_do_not_block_text(self):
        env = {**os.environ, "PATH": str(self.work)}
        result = self.probe("--check", "--ocr", "eng+rus", env=env)
        self.assertTrue(result["ready"])
        self.assertEqual(result["checks"], dict(core="pass", pdf="unavailable", ocr="unavailable"))
        self.assertEqual(result["missing_languages"], ["eng", "rus"])
        self.assertEqual(list(self.work.iterdir()), [])
        result = self.probe("--require", "pdf", "ocr", env=env, exit_code=2)
        self.assertFalse(result["ready"])

    def test_unknown_zone_is_actionable(self):
        result = self.probe("--timezone", "Unknown/City", exit_code=2)
        self.assertFalse(result["capabilities"]["timezone"])
        self.assertIn("tzdata", str(result["actions"]))

    def test_broken_binary_and_language_pack(self):
        from health_data import diagnostics

        with (
            patch("shutil.which", return_value="fixture"),
            patch.object(documents, "languages", return_value=["eng"]),
            patch.object(documents, "pages", side_effect=ValueError("broken")),
            patch.object(diagnostics, "version", return_value=None),
        ):
            result = diagnostics.check("eng+rus", "UTC", True, ["pdf", "ocr"])
        self.assertFalse(result["ready"])
        self.assertEqual(result["missing_languages"], ["rus"])
        self.assertEqual(result["checks"]["pdf"], "failed")
        self.assertEqual(result["checks"]["ocr"], "unavailable")

    def test_clean_install_from_actual_zip_on_unicode_path(self):
        dest = self.work / "Клиент example"
        dest.mkdir()
        package = self.work / "skill.zip"

        def run(*args):
            return subprocess.check_output(
                [sys.executable, "-I", "-B", *args], cwd=self.work, encoding="utf-8"
            ).strip()

        run(ROOT / "install.py", "--archive", package)
        with zipfile.ZipFile(package) as z:
            seen = set()
            for item in z.namelist():
                self.assertNotIn(item.casefold(), seen)
                self.assertNotIn("\\", item)
                seen.add(item.casefold())
            z.extractall(self.work)
        installer = self.work / "health-data-skill/install.py"
        for client in ("codex", "claude"):
            installed = Path(run(installer, client, "--workspace", dest))
            self.assertTrue(installed.is_relative_to(dest))
            helper = installed / "scripts/health.py"
            env = {**os.environ, "PATH": str(self.work)}
            self.assertEqual(
                self.probe("--check", env=env, helper=helper)["checks"]["core"], "pass"
            )
            self.assertEqual(
                Path(run(installer, client, "--workspace", dest, "--upgrade")), installed
            )

    @unittest.skipUnless(
        all(shutil.which(t) for t in documents.TOOLS), "Needs native PDF and OCR tools"
    )
    def test_native_probes(self):
        probe = self.probe("--check", "--require", "pdf", "ocr")
        self.assertTrue(all(v == "pass" for v in probe["checks"].values()))
        self.assertTrue(all(probe["versions"].values()))
