"""Exercise the same first-run entry points in a fresh workspace, without a model."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import package_demo
from test_workflows import ROOT, core

sys.path.insert(0, str(ROOT))
import install


class Practice(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.target = self.work / "Учебный проект"
        self.script = ROOT / "scripts" / "health.py"

    def run_cli(self, *args, answers=None, exit_code=0, command=None, env=None):
        job = subprocess.run(
            command or [sys.executable, "-I", "-B", self.script, *args],
            cwd=self.work,
            env=env,
            capture_output=True,
            input=answers or "",
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(job.returncode, exit_code, job.stderr + job.stdout[:180])
        if answers is None:
            return [json.loads(row) for row in job.stdout.splitlines()]
        return job.stdout

    def test_demo_without_optional_dependencies(self):
        result = self.run_cli(
            "demo", self.target, "--language", "ru", env={**os.environ, "PATH": str(self.work)}
        )[0]
        self.assertTrue(result["demo"])
        self.assertEqual(result["batch"]["copies"], 1)
        self.assertEqual(result["records"]["clinical"], 4)
        self.assertEqual(result["records"]["device"], 2)
        self.assertIn("вымышлены", (self.target / "DEMO.md").read_text(encoding="utf-8"))
        entries = self.run_cli("timeline", self.target, "Бета")
        self.assertEqual(entries[-1]["shown"], 2)
        self.assertEqual([r["data"]["day"] for r in entries[:-1]], ["2024-09-20", "2024-10-20"])
        self.assertEqual(
            entries[0]["data"]["date_sources"]["sample"][0]["locator"], "page:1/line:2"
        )
        self.assertEqual(entries[0]["locator"], "page:1/line:6")
        self.assertEqual(entries[1]["locator"], "row:2")
        items = self.run_cli("queue", self.target)[0]["items"]
        self.assertEqual([item["locator"] for item in items], ["row:3"])

    def test_no_writes_to_an_existing_project_or_occupied_folder(self):
        self.target.mkdir()
        private = self.target / "own.txt"
        private.write_text("invented", encoding="utf-8")
        self.run_cli("demo", self.target, exit_code=2)
        self.assertEqual(list(self.target.iterdir()), [private])
        project = self.work / "private"
        self.assertFalse(self.run_cli("init", project)[0]["demo"])
        before = core.digest(project / core.DB)
        for folder in (project, project / "incoming" / "demo"):
            self.run_cli("demo", folder, exit_code=2)
        self.assertEqual(core.digest(project / core.DB), before)
        self.assertFalse(list((project / "incoming").iterdir()))
        self.assertFalse((project / "DEMO.md").exists())

    def test_demo_rejects_mixed_inputs_and_substituted_files(self):
        self.run_cli("demo", self.target)
        before = core.digest(self.target / core.DB)
        for path in (
            self.work / "own.csv",
            self.target / "incoming" / "other.csv",
            self.target / "incoming" / "lab-october.csv",
        ):
            path.write_text("Test,Result\nBad,123\n", encoding="utf-8")
            self.run_cli("inventory", self.target, path, exit_code=2)
            self.run_cli(
                "import",
                self.target,
                path,
                "--single-person",
                "--batch",
                "x",
                "--source",
                "demo",
                exit_code=2,
            )
        self.assertEqual(core.digest(self.target / core.DB), before)
        self.assertEqual(len(list((self.target / "originals").iterdir())), 3)

    def test_opening_the_menu_or_declining_does_not_create_files(self):
        self.run_cli("wizard", answers="\n")
        out = self.run_cli("wizard", answers="2\n3\n\n")
        self.assertIn("get-your-data.md", out)
        self.run_cli("wizard", answers=f"1\n2\n{self.target}\n\n")
        self.assertFalse(list(self.work.iterdir()))

    def test_first_run_inspect_reopen_and_edit(self):
        out = self.run_cli("wizard", answers=f"1\n1\n{self.target}\n2\nБета\n1\n\n\n")
        self.assertIn("Все данные вымышлены", out)
        self.assertIn("page:1/line:2", out)
        self.assertIn("page:1/line:6", out)
        choices = f"2\n2\n{self.target}\n2\nБета\n2\n1\n2\n16\npractice\n\n"
        out = self.run_cli("wizard", answers=choices)
        self.assertIn("Decision saved", out)
        self.run_cli("demo", self.target, exit_code=2)
        row = self.run_cli("timeline", self.target, "Бета")[1]
        self.assertEqual(row["data"]["result"], "16")
        self.assertIn("15", self.run_cli("evidence", self.target, row["id"])[0]["raw"])
        self.assertTrue(self.run_cli("status", self.target, "--brief")[0]["demo"])
        self.run_cli("undo", self.target, row["id"], "--reason", "practice")
        self.assertEqual(self.run_cli("timeline", self.target, "Бета")[1]["data"]["result"], "15")

    def test_move_and_open_practice_zip_in_installed_skill(self):
        package = package_demo.pack(self.work / "practice.zip", "ru")
        with zipfile.ZipFile(package) as archive:
            for info in archive.infolist():
                self.assertEqual(info.extra, b"")
                self.assertNotIn(str(self.work).encode(), archive.read(info))
                self.assertNotIn(str(Path.home()).encode(), archive.read(info))
            archive.extractall(self.work)
        (self.work / "Health Demo").rename(self.target)
        self.script = install.install(self.work, "codex", False) / "scripts" / "health.py"
        self.assertTrue(self.run_cli("status", self.target, "--brief")[0]["demo"])
        self.assertEqual(self.run_cli("timeline", self.target, "Бета")[-1]["shown"], 2)
        preview = self.run_cli(
            "preview",
            self.target,
            "--target",
            "example",
            "--profile",
            "claude",
            "--include",
            "clinical",
        )[0]
        self.assertEqual(preview["instructions_language"], "ru")
        self.assertEqual(list((self.target / "releases").iterdir()), [])

    def test_installed_launchers_on_paths_with_spaces(self):
        self.target.mkdir()
        skill = install.install(self.target, "claude", False)
        with zipfile.ZipFile(install.pack(self.work / "portable.zip")) as archive:
            info = archive.getinfo(install.NAME + "/start.command")
            self.assertTrue((info.external_attr >> 16) & 0o100)
            self.assertIn(b"\r\n", archive.read(install.NAME + "/start.cmd"))
        if os.name == "nt":
            command = [os.environ["COMSPEC"], "/d", "/c", str(skill / "start.cmd")]
        else:
            command = [skill / "start.command"]
        out = self.run_cli(command=command, answers=f"2\n1\n{self.work / 'Synthetic'}\n\n")
        self.assertIn("Practice only", out)
        self.assertTrue((self.work / "Synthetic" / "DEMO.md").is_file())
        self.assertTrue((skill / "start.cmd").read_bytes().isascii())

    def test_demo_pdf_only_added_after_consent(self):
        self.run_cli("demo", self.target)
        out = self.run_cli("wizard", self.target, answers="1\n\n\n")
        self.assertIn("No files imported", out)
        self.assertEqual(len(list((self.target / "originals").iterdir())), 3)
        if shutil.which("pdftotext") and shutil.which("pdfinfo"):
            self.run_cli("wizard", self.target, answers="1\nyes\n\n\n")
            row = self.run_cli("find", self.target, "Example Alpha", "--kind", "clinical")[0]
            self.assertEqual(row["data"]["day"], "2024-09-20")
