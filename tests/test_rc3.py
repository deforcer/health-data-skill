"""Synthetic end-to-end cases for the guided RC3 workflow."""

import shutil
import subprocess
import sys
from unittest import skipUnless

from fixtures import TABLE, pdf, record, xml
from test_workflows import ROOT, Project, core, documents, release


class Terminal(Project):
    def wizard(self, answers, *args):
        run = subprocess.run(
            [sys.executable, "-I", ROOT / "scripts/health.py", "wizard", self.root, *args],
            input="\n".join(answers) + "\n",
            encoding="utf-8",
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_refusal_and_inventory_only(self):
        self.root = self.work / "New"
        path = self.file("hidden.csv", TABLE)
        self.wizard([""], path, "--language", "en")
        self.assertFalse(self.root.exists())
        out = self.wizard(["yes", "", "", ""], path, "--language", "en")
        self.assertIn("Found 1 files", out)
        self.assertIn("No files imported", out)
        self.assertNotIn("Example", out)
        self.assertFalse(self.cli("status")[0]["records"])
        self.assertEqual(list((self.root / "originals").iterdir()), [])

    def test_localized_first_run_review_correction_resume_and_undo(self):
        for language, yes, success, check in (
            ("ru", "да", "Решение по записи", "Точных копий"),
            ("en", "yes", "Decision saved", "exact copies"),
        ):
            self.root = self.work / ("First " + language)
            path = self.file("Проба.csv", "Test,Result\nExample,9")
            out = self.wizard(
                [yes, "", yes, "", "3", "1", "1", "4", "2024-01-01", "Source", ""],
                path,
                "--language",
                language,
            )
            self.assertIn(success, out)
            self.assertIn("row:2", out)
            self.assertEqual(self.cli("find", "Example")[0]["data"]["day"], "2024-01-01")
            again = self.wizard([yes, "", "2", "Example", "1", "2", "Wrong date", ""], path)
            self.assertIn(check.casefold(), again.casefold())
            self.assertEqual(self.cli("status")[0]["settings"]["language"], language)
            self.assertEqual(self.cli("find", "Example")[0]["data"]["day"], "")

    def test_untrusted_output_cannot_inject_terminal_escape(self):
        self.add(self.file("text.txt", "Example \x1b[31m RED"))
        output = self.wizard(["2", "Example", "1", "", ""], "--language", "en")
        self.assertIn("RED", output)
        self.assertNotIn("\x1b", output)


class Guided(Project):
    def test_owner_header_requires_opt_in_and_no_manual_json(self):
        self.cli("configure", "--subject", "Person-X")
        doc = self.add(
            self.file(
                "example.csv", "Patient external key,Test,Result\nPerson-X,Example,1\nB,OTHER,99"
            )
        )["document"]
        self.assertNotIn("Person-X", str(self.cli("status", "--brief")))
        self.assertNotIn("Patient external key", str(self.cli("queue")))
        item = self.cli("queue", "--snippets")[0]["items"][0]
        self.assertEqual(item["owner_header"], "Patient external key")
        self.assertNotIn("OTHER", str(item))
        self.cli("refresh", "--document", doc, "--column", "person", item["owner_header"])
        self.assertEqual([r["data"]["result"] for r in self.search()], ["1"])

    def test_stale_predecessor_must_be_compared_again(self):
        self.add(self.file("same.csv", TABLE))
        second = self.add(self.file("same.csv", TABLE.replace(",9,", ",11,")), "two")["document"]
        third = self.add(self.file("same.csv", TABLE.replace(",9,", ",12,")), "three")["document"]
        self.cli("version", second, "replace")
        self.assertIn("refresh", self.cli("queue")[0]["items"][0]["actions"])
        self.cli("version", third, "replace", ok=False)
        self.cli("refresh", "--document", third)
        self.cli("version", third, "replace")
        self.assertEqual(self.search()[0]["data"]["result"], "12")

    @skipUnless(all(shutil.which(t) for t in documents.TOOLS), "Requires Poppler and Tesseract")
    def test_russian_embedded_and_scanned_pdf(self):
        if not {"eng", "rus"} <= set(documents.languages()):
            self.skipTest("English and Russian OCR packs required")
        self.cli("configure", "--ocr", "rus+eng")
        source = "Синтетический пример\nРезультат анализа\nПример исследования"
        if sys.platform == "darwin" and shutil.which("cupsfilter"):
            generated = subprocess.check_output(
                [
                    "cupsfilter",
                    "-i",
                    "text/plain",
                    "-m",
                    "application/pdf",
                    "-o",
                    "cpi=6",
                    "-o",
                    "lpi=3",
                    "-",
                ],
                input=source.encode(),
                stderr=subprocess.DEVNULL,
            )
            path = self.file("example.pdf", generated)
        elif shutil.which("pango-view"):
            path = self.work / "example.pdf"
            subprocess.run(
                [
                    "pango-view",
                    "--no-display",
                    "--font=DejaVu Sans 24",
                    "--margin=32",
                    "--text=" + source,
                    "--output=" + str(path),
                ],
                check=True,
            )
        else:
            self.skipTest("Russian PDF generation needs macOS cupsfilter or pango-view")
        self.add(path)
        scan = documents.raster_pdf(path, 1, 1)
        self.add(self.file("scan.pdf", scan))
        hits = self.search("Результат анализа")
        self.assertEqual({r["method"].split("@")[0] for r in hits}, {"embedded", "ocr"})
        self.assertEqual({r["locator"] for r in hits}, {"page:1"})

    def test_summary_mapping_and_copies_without_json(self):
        path = self.file("hidden.csv", "Nom;Valeur;Collected\nExample;5;2024-01-01")
        another = self.file("second.csv", path.read_bytes())
        broken = self.file("bad.abc", b"\x00")
        opts = (
            "--source",
            "demo",
            "--batch",
            "first",
            "--single-person",
            "--summary",
            "--column",
            "test",
            "Nom",
            "--column",
            "result",
            "Valeur",
        )
        result = self.cli("import", path, another, broken, *opts)[0]
        self.assertEqual(result["added"], {"clinical": 1})
        self.assertEqual(result["periods"]["sample"]["first"], "2024-01-01")
        self.assertEqual((result["files"], result["copies"], result["review_documents"]), (3, 1, 1))
        self.assertNotIn("hidden", str(result))
        self.assertNotIn("Example", str(result))
        replay = self.cli("import", path, *opts)[0]
        self.assertFalse(replay["added"])
        self.assertEqual(replay["copies"], 1)
        self.assertEqual(self.cli("queue")[0]["items"][0]["state"], "review")
        self.cli("import", path, *opts, "--column", "test", "Other", ok=False)

    def test_page_review_and_undo_preserve_audit_and_release(self):
        self.add(self.file("example.csv", "Test,Result\nPrivate,9\nExample,7"))
        page = self.cli("queue", "--limit", "1")[0]
        self.assertEqual(page["next_offset"], 1)
        self.assertNotIn("Private", str(page))
        item = self.cli("queue", "--limit", "1", "--snippets")[0]["items"][0]
        rid = item["id"]
        self.assertEqual((item["fragment"], item["locator"]), ("Private,9", "row:2"))
        self.assertIn("correct", item["actions"])
        self.assertEqual(self.cli("queue", "--offset", "1")[0]["items"][0]["locator"], "row:3")
        self.cli(
            "correct",
            rid,
            "--field",
            "result",
            "11",
            "--field",
            "sample",
            "2024-09-20",
            "--reason",
            "Source",
        )
        built = self.build()
        self.assertEqual(len(self.cli("queue")[0]["items"]), 1)
        self.cli("undo", rid, "--reason", "Wrong row")
        self.assertEqual(len(self.cli("queue")[0]["items"]), 2)
        evidence = self.cli("evidence", rid)[0]
        self.assertEqual((len(evidence["edits"]), evidence["data"]["result"]), (2, "9"))
        past = self.cli("evidence", rid, "--release", built["release"])[0]
        self.assertEqual((len(past["edits"]), past["data"]["result"]), (1, "11"))
        self.cli("undo", rid, "--reason", "again", ok=False)
        self.cli("queue", "--limit", "0", ok=False)

    def test_acknowledgement_never_fills_missing_data(self):
        self.add(self.file("example.csv", "Test,Result\nExample,9"))
        rid = self.search()[0]["id"]
        self.cli("acknowledge", rid, "--reason", "Date absent from source")
        self.assertFalse(self.cli("queue")[0]["items"])
        self.assertIn("missing date", self.search()[0]["issues"])
        self.assertEqual(self.cli("timeline", "Example")[-1]["excluded"]["undated"], 1)
        self.cli("undo", rid, "--reason", "Review again")
        self.assertEqual(self.cli("queue")[0]["items"][0]["id"], rid)

    def test_document_differences_opt_in_and_undo(self):
        self.add(self.file("example.csv", TABLE))
        doc = self.add(self.file("example.csv", TABLE.replace(",9,", ",11,")), "two")["document"]
        part = self.cli("queue")[0]["items"][0]["compare"][0]
        self.assertEqual(part["counts"], {"changed": 1})
        self.assertNotIn("changes", part["examples"][0])
        row = self.cli("queue", "--snippets")[0]["items"][0]["compare"][0]["examples"][0]
        self.assertEqual(row["changes"]["result"], ["9", "11"])
        self.cli("version", doc, "replace")
        self.cli("undo", doc, "--reason", "Reconsider")
        self.assertEqual(self.cli("timeline", "Example")[0]["data"]["result"], "9")
        self.cli("version", doc, "separate")
        self.assertEqual(self.cli("timeline", "Example")[-1]["shown"], 2)
        self.cli("correct", row["candidate"], "--field", "unit", "units", "--reason", "reviewed")
        self.cli("undo", doc, "--reason", "unsafe", ok=False)

    def test_snapshot_undo_with_transferred_edit_and_replay(self):
        same = record(10, uuid="a")
        self.add(self.file("old.xml", xml(same)))
        self.cli("correct", self.search()[0]["id"], "--field", "value", "11", "--reason", "source")
        doc = self.add(self.file("new.xml", xml(same, record(2, "2024-01-01 10:00:00 +0000"))))[
            "document"
        ]
        self.assertIn("combine", self.cli("queue")[0]["items"][0]["actions"])
        self.cli("snapshot", doc, "replace")
        self.assertEqual(self.cli("summary")[0]["value"], "13")
        self.cli("undo", doc, "--reason", "restore previous")
        self.assertEqual(self.cli("summary")[0]["value"], "11")
        self.cli("snapshot", doc, "replace")
        self.assertEqual(self.cli("summary")[0]["value"], "13")

    def test_queue_surfaces_intersections_and_no_raw_on_identity_error(self):
        self.add(self.file("bad.csv", "Patient external key,Test,Result\nB,OTHER,99"))
        self.add(
            self.file(
                "mix.xml",
                xml(
                    record(1, end="2024-01-01 08:10:00 +0000"),
                    record(2, "2024-01-01 08:05:00 +0000"),
                ),
            )
        )
        items = self.cli("queue", "--snippets")[0]["items"]
        self.assertNotIn("OTHER", str(items))
        self.assertIn("overlapping intervals", items[-1]["issues"])
        self.assertIn("summary --source-id", items[-1]["actions"])


class Preview(Project):
    opts = (
        "--profile",
        "chatgpt",
        "--target",
        "demo",
        "--plan",
        "plus",
        "--occupied",
        "4",
        "--reserve",
        "3",
        "--include",
        "clinical",
    )

    def test_no_persistent_effects_and_guarded_build(self):
        doc = self.add(self.file("private.csv", TABLE))["document"]
        self.cli("configure", "--report", "ru")
        status = core.status(self.db)
        hist = self.cli("history")
        preview = self.cli("preview", *self.opts)[0]
        self.assertEqual((preview["capacity"], preview["files"]), (18, 2))
        self.assertEqual(preview["usage"]["clinical"][doc]["first"], "2024-01-01")
        self.assertNotIn("private.csv", str(preview))
        self.assertEqual(core.status(self.db), status)
        self.assertEqual(self.cli("history"), hist)
        self.assertEqual(list((self.root / "releases").iterdir()), [])
        built = self.cli("export", *self.opts, "--expect-preview", preview["preview"])[0]
        self.assertEqual(built["release"], preview["preview"])
        self.assertEqual(built["instructions_language"], "ru")
        self.assertEqual(self.cli("preview", *self.opts)[0], preview)
        self.assertEqual(release.load(self.root, built["release"])[1]["files"], preview["contents"])
        self.cli(
            "correct", self.search()[0]["id"], "--field", "result", "12", "--reason", "Checked"
        )
        self.cli("export", *self.opts, "--expect-preview", preview["preview"], ok=False)
        self.cli("preview", *self.opts, "--occupied", "21", ok=False)
        self.assertEqual([p.name for p in (self.root / "releases").iterdir()], [built["release"]])
        self.assertEqual(core.status(self.db)["targets"][0]["current"], built["release"])

    def test_preview_rolls_back_wording_and_legacy_migration(self):
        self.add(self.file("example.csv", TABLE))
        self.confirm(self.build())
        with self.db:
            self.db.execute("UPDATE targets SET name='demo'")
        before = self.cli("history")
        preview = release.preview(
            self.root, self.db, "demo", "chatgpt", "plus", ["clinical"], wording=release.ENGLISH
        )
        self.assertEqual(len(preview["changes"]["unchanged"]), 2)
        self.assertEqual(self.cli("history"), before)
        self.assertEqual(core.status(self.db)["targets"][0]["provider"], "legacy")

    def test_device_summary_uses_actual_contributors(self):
        first = self.add(self.file("old.xml", xml(record(1))))["document"]
        later = self.add(self.file("new.xml", xml(record(2, "2024-02-01 08:00:00 +0000"))))[
            "document"
        ]
        self.cli("snapshot", later, "combine")
        args = (
            "--profile",
            "claude",
            "--target",
            "demo",
            "--include",
            "summary",
            "device",
            "--from",
            "2024-02-01",
        )
        preview = self.cli("preview", *args)[0]
        self.assertNotIn(first, str(preview["usage"]))
        self.assertEqual(preview["usage"]["summary"][later]["rows"], 1)
        self.assertEqual(preview["usage"]["device"][later]["first"], "2024-02-01")
        self.cli("export", *args, "--expect-preview", preview["preview"])
        self.assertEqual(self.cli("preview", *args)[0], preview)

    @skipUnless(all(shutil.which(x) for x in documents.TOOLS[:3]), "Requires Poppler")
    def test_preview_shows_only_actual_pages(self):
        src = self.add(self.file("a.pdf", pdf("Example")))["document"]
        self.add(self.file("other.txt", "Separate document"))
        preview = self.cli(
            "preview",
            "--profile",
            "claude",
            "--target",
            "demo",
            "--include",
            "text",
            "--attach",
            src,
        )[0]
        self.assertEqual(list(preview["usage"]["text"]), [src])
        self.assertEqual(preview["usage"]["text"][src]["pages"], [1])
        self.assertEqual(preview["usage"]["pdf"][src], {"first_page": 1, "last_page": 1})
        self.assertGreaterEqual(len(preview["warnings"]), 3)
