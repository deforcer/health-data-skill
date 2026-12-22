"""Reproductions of the RC1 review findings. All inputs are generated locally."""

import shutil
from unittest import skipUnless
from unittest.mock import patch

from fixtures import TABLE, pdf, record, xml
from test_workflows import Project, core, documents, intake, records, release


class Boundaries(Project):
    def test_patient_aliases_in_tables_and_exports(self):
        self.cli("configure", "--subject", "A")
        for n, label in enumerate(
            ("ФИО пациента", "Ф.И.О. пациента", "Patient identifier", "patientId", "Owner ID")
        ):
            data = f"{label};Test;Result;Date\nA;Marker;10;2024-09-20\nB;Marker;99;2024-09-20\n;Marker;77;2024-09-20"
            res = self.add(self.file(f"{n}.csv", data))
            self.assertEqual(
                [r["data"]["result"] for r in self.search(doc=res["document"])], ["10"], label
            )
            self.assertEqual(sum(res["coverage"]["skipped"].values()), 2)
        result = self.build()
        out = (self.root / result["path"] / "upload" / "clinical-001.csv").read_text(
            encoding="utf-8"
        )
        self.assertNotIn(",99,", out)
        self.assertNotIn(",77,", out)

    def test_uncertain_owner_quarantined_until_mapped(self):
        self.cli("configure", "--subject", "A")
        raw = "Patient account reference,Test,Result\nA,Marker,1\nB,Other,2"
        doc = self.add(self.file("mixed.csv", raw))
        self.assertEqual(doc["state"], "review")
        self.assertFalse(self.search())
        self.add(self.file("another.csv", TABLE))
        self.assertEqual(len(self.search()), 1)
        self.cli(
            "refresh",
            "--document",
            doc["document"],
            "--map",
            '{"person":"Patient account reference"}',
        )
        self.assertEqual(len(self.search("Marker")), 1)
        self.assertFalse(self.search("Other"))

    def test_pages_and_raw_table_text_do_not_cross_people(self):
        self.cli("configure", "--subject", "A")
        self.add(
            self.file(
                "pages.txt",
                "Ф.И.О. пациента: B\nOTHER-A\fContinuation OTHER-B\fPatient identifier: A\nSelected",
            )
        )
        self.add(self.file("multi.txt", "ФИО пациента;Test;Result\nA;Marker;10\nB;OTHER-C;99"))
        self.assertFalse(self.search("OTHER-"))
        self.assertTrue(self.search("Selected"))
        self.assertTrue(self.search("Marker"))
        result = self.build(include=["text", "clinical"])
        for path in (self.root / result["path"] / "upload").iterdir():
            self.assertNotIn("OTHER-", path.read_text(encoding="utf-8"))

    def test_device_identifiers(self):
        self.cli("configure", "--subject", "A")
        self.add(
            self.file(
                "family.xml",
                xml(record(10, patientIdentifier="A"), record(99, patientIdentifier="B")),
            )
        )
        self.assertEqual(self.sums("steps")[0]["value"], "10")


class Reprocessing(Project):
    def test_old_project_blocked_until_screening_including_uncertain_header(self):
        path = self.file("old.csv", "Patient external code,Test,Result\nA,Example,11\nB,Example,88")
        with patch("health_data.clinical.owner_label", return_value=None):
            doc = self.add(path)["document"]
        with self.db:
            self.db.execute(
                "UPDATE documents SET cache_key='old',coverage=json_remove(coverage,'$.parser')"
            )
        self.assertEqual(core.status(self.db)["needs_refresh"], 1)
        with self.assertRaises(ValueError):
            self.search()
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(self.cli("refresh")[0]["state"], "review")
        self.assertEqual(core.status(self.db)["needs_refresh"], 0)
        self.assertEqual(self.search(), [])
        self.assertTrue(core.original(self.root, doc).exists())

    def test_release_evidence_uses_old_extraction_and_edit_boundary(self):
        with patch.object(documents, "recognize", return_value=("First", [])):
            doc = self.add(self.file("example.png", b"fixture"))["document"]
        rid = self.search()[0]["id"]
        release_id = self.build(include=["text"])["release"]
        with patch.object(documents, "recognize", return_value=("Second", [])):
            list(intake.refresh(self.root, self.db, doc))
        self.cli("correct", rid, "--set", '{"text":"Third"}', "--reason", "checked")
        before = self.cli("evidence", rid, "--release", release_id)[0]
        self.assertEqual((before["raw"], before["edits"]), ("First", []))
        self.assertEqual(self.cli("evidence", rid)[0]["raw"], "Second")
        self.assertEqual(self.search()[0]["data"]["text"], "Third")

    @skipUnless(all(shutil.which(x) for x in documents.TOOLS), "Requires Poppler and Tesseract")
    def test_missing_pack_does_not_erase_correction(self):
        src = self.file("report.pdf", pdf("Example REPORT"))
        documents.run("pdftoppm", "-singlefile", "-png", src, self.work / "scan")
        self.add(self.work / "scan.png")
        rid = self.search("REPORT")[0]["id"]
        self.cli("correct", rid, "--set", '{"text":"Example CORRECTION"}', "--reason", "checked")
        before = self.build(include=["text"])
        self.cli("configure", "--ocr", "eng+zzz", ok=False)
        self.assertEqual(core.settings(self.db)["ocr"], "eng")
        self.assertEqual(self.search("CORRECTION")[0]["id"], rid)
        self.assertEqual(self.build(include=["text"]), before)

    def test_empty_retry_retains_good_read_and_edits(self):
        with patch.object(documents, "recognize", return_value=("Readable", [])):
            doc = self.add(self.file("image.png", b"fixture"))["document"]
        with self.db:
            records.correct(self.db, self.search()[0]["id"], {"text": "Verified"}, "checked")
        with patch.object(documents, "recognize", return_value=("", [])):
            with self.assertRaises(ValueError):
                list(intake.refresh(self.root, self.db, doc))
        self.assertEqual(self.search()[0]["data"]["text"], "Verified")

    def test_losing_mapped_columns_preserves_active_rows(self):
        p = self.file("data.csv", "Nom;Valeur\nMarker;12")
        doc = self.add(p, mapping={"test": "Nom", "result": "Valeur"})["document"]
        with self.assertRaises(ValueError):
            list(intake.refresh(self.root, self.db, doc, mapping={}))
        self.assertEqual(self.search(kind="clinical")[0]["data"]["result"], "12")

    def test_changed_lab_report_needs_a_decision(self):
        self.add(self.file("lab.csv", TABLE))
        other = self.add(self.file("lab.csv", TABLE.replace(",9,", ",10,")), "second")
        self.assertEqual(other["state"], "version")
        self.assertEqual(self.cli("timeline", "Example")[-1]["shown"], 1)
        self.assertNotIn(
            ",10,", (self.root / self.build()["path"] / "upload" / "clinical-001.csv").read_text()
        )
        self.assertTrue(self.search(review=True))
        self.cli("version", other["document"], "replace")
        self.assertEqual([r["data"]["result"] for r in self.search()], ["10"])


class Series(Project):
    def test_independent_equal_quantities_in_distinct_intervals(self):
        self.add(
            self.file(
                "samples.xml",
                xml(record(10, uuid="a"), record(10, "2024-01-01 09:00:00 +0000", uuid="b")),
            )
        )
        self.assertEqual(self.sums("steps")[0]["value"], "20")

    def test_version_before_bucket_or_period(self):
        self.add(self.file("old.xml", xml(record(100, uuid="same", revision=1))))
        doc = self.add(
            self.file(
                "new.xml", xml(record(120, "2024-01-01 08:05:00 +0000", uuid="same", revision=2))
            )
        )
        with self.db:
            intake.select_snapshot(self.db, doc["document"], "combine")
        summary = self.sums("steps", trace=True)
        self.assertEqual(summary[0]["value"], "120")
        self.assertEqual(len(summary[0]["input_ids"]), 1)
        self.assertEqual(summary[-1]["coverage"]["superseded"], 1)

    def test_conflicting_revisions_not_summed(self):
        self.add(
            self.file(
                "same.xml",
                xml(record(10, uuid="id"), record(12, "2024-01-01 10:00:00 +0000", uuid="id")),
            )
        )
        r = self.sums("steps")[0]
        self.assertIsNone(r["value"])
        self.assertIn("ambiguous revision", r["issues"])

    def test_midnight_overlap_marked_on_both_sides_and_with_filter(self):
        self.add(
            self.file(
                "overlap.xml",
                xml(
                    record(
                        100, "2024-05-01 23:55:00 +0000", "2024-05-02 00:05:00 +0000", source="A"
                    ),
                    record(
                        40, "2024-05-02 00:00:00 +0000", "2024-05-02 00:05:00 +0000", source="B"
                    ),
                ),
            )
        )
        both = self.sums("steps")
        self.assertEqual([r["value"] for r in both[:-1]], [None, None])
        self.assertIsNone(self.sums("steps", start="2024-05-02", hourly=True)[0]["value"])
        self.assertEqual(self.sums("steps", source=both[0]["sources"][0])[0]["value"], "100")


class Destinations(Project):
    def test_migrate_rc1_destination_by_manifest(self):
        self.add(self.file("example.csv", TABLE))
        self.confirm(self.build())
        with self.db:
            self.db.execute("UPDATE targets SET name='demo'")
        self.assertEqual(len(self.build(provider="claude", plan="pro")["changes"]["add"]), 2)
        self.assertEqual(len(self.build()["changes"]["unchanged"]), 2)
        self.assertEqual(
            {t["provider"] for t in core.status(self.db)["targets"]}, {"chatgpt", "claude"}
        )

    def test_same_alias_is_independent_per_provider(self):
        self.add(self.file("report.csv", TABLE))
        self.confirm(self.build())
        claude = self.build(provider="claude", plan="pro")
        self.assertEqual(len(claude["changes"]["add"]), 2)
        self.confirm(claude)
        self.assertEqual(len(self.build()["changes"]["unchanged"]), 2)
        self.assertEqual(len(core.status(self.db)["targets"]), 2)

    @skipUnless(all(shutil.which(x) for x in documents.TOOLS[:3]), "Requires Poppler")
    def test_attachment_scopes_extracted_text(self):
        selected = self.add(self.file("chosen.pdf", pdf("Selected")))["document"]
        self.add(self.file("other.txt", "EXCLUDED TEXT"))
        build = self.build(include=["text"], attachments=[selected])
        folder, manifest = release.load(self.root, build["release"])
        self.assertNotIn("EXCLUDED TEXT", (folder / "upload" / "text-001.txt").read_text())
        self.assertEqual(manifest["selection"]["document_filter"], [core.uid(selected)])
