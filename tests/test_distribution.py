import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from fixtures import TABLE

import install


class Distribution(unittest.TestCase):
    def setUp(self):
        isolated = tempfile.TemporaryDirectory()
        self.addCleanup(isolated.cleanup)
        self.home = Path(isolated.name).resolve()

    def test_reproducible_archive(self):
        one = install.pack(self.home / "one.zip")
        two = install.pack(self.home / "two.zip")
        self.assertEqual(one.read_bytes(), two.read_bytes())
        with zipfile.ZipFile(one) as archive:
            self.assertEqual(
                sorted(archive.namelist()), sorted(install.NAME + "/" + f for f in install.FILES)
            )
            for member in archive.infolist():
                self.assertEqual(member.extra, b"")
                self.assertNotIn(str(Path.home()).encode(), archive.read(member))
                self.assertNotIn(str(ROOT).encode(), archive.read(member))

    def test_managed_install_and_resume(self):
        for client in install.CLIENTS:
            path = install.install(self.home, client, False)
            self.assertEqual((path / "SKILL.md").read_bytes(), (ROOT / "SKILL.md").read_bytes())
            with self.assertRaises(ValueError):
                install.install(self.home, client, False)
            project = self.home / ("Private " + client)

            def run(command, *args):
                return json.loads(
                    subprocess.check_output(
                        [sys.executable, "-I", path / "scripts/health.py", command, project, *args],
                        cwd=self.home,
                        encoding="utf-8",
                    )
                )

            run("init", "--language", "fr")
            source = self.home / "source.csv"
            source.write_text(TABLE, encoding="utf-8")
            run("import", source, "--batch", "first", "--source", "sample", "--single-person")
            rid = run("find", "Example")["id"]
            install.install(self.home, client, True)
            self.assertEqual(run("find", "Example")["id"], rid)
            self.assertEqual(run("evidence", rid)["locator"], "row:2")
            self.assertEqual(run("status")["settings"]["language"], "fr")
            (path / "keep.txt").write_text("local")
            with self.assertRaises(ValueError):
                install.install(self.home, client, True)
            self.assertTrue((path / "keep.txt").exists())
