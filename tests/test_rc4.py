"""Document dates, table scope and repeatable extraction using synthetic examples."""

import csv
import shutil
from unittest import skipUnless
from unittest.mock import patch

from fixtures import pdf
from test_workflows import Project, core, documents, intake

RU = "Дата забора: 20.09.2024\nДата выдачи: 2024-10-01\nПоказатель    Результат    Ед. изм.\nМаркерА       12           ед\nМаркерБ       <0,5         ед"
HEADER = "Test;Result;Unit\n"


class ReportDates(Project):
    def test_row_date_has_priority_over_report_heading_and_new_table_resets_context(self):
        self.add(
            self.file(
                "observations.txt",
                "Report date: 2024-11-19\nTest;Result;Date\nAlpha;12;2024-10-15\n"
                "Sample date;2024-12-15\nTest;Result\nBeta;7\nTest;Result\nGamma;10",
            )
        )
        self.assertEqual(self.search("Alpha", kind="clinical")[0]["data"]["day"], "2024-10-15")
        self.assertEqual(self.search("Beta", kind="clinical")[0]["data"]["day"], "2024-12-15")
        self.assertFalse(self.search("Gamma", kind="clinical")[0]["data"]["day"])

    def test_repeated_heading_and_same_person(self):
        self.cli("configure", "--subject", "A")
        self.add(
            self.file(
                "owner.txt",
                "Patient ID: A\nCollected: 2024-01-22\nCollected: 2024-01-22\n"
                + HEADER
                + "Example;1;u",
            )
        )
        row = self.search(kind="clinical")[0]
        self.assertEqual(row["data"]["day"], "2024-01-22")
        self.assertFalse(row["issues"])

    def test_bad_custom_map_quarantined(self):
        result = self.add(self.file("map.csv", HEADER + "X;9;u"), mapping={"test": ["bad"]})
        self.assertEqual(result["state"], "review")
        self.assertFalse(self.search())

    def test_heading_dates_survive_search_timeline_and_export(self):
        self.add(self.file("report.txt", RU))
        rows = self.search(kind="clinical")
        self.assertEqual([r["data"]["day"] for r in rows], ["2024-09-20"] * 2)
        self.assertEqual(self.cli("timeline", "МаркерА", "--to", "2024-09-30")[-1]["shown"], 1)
        ev = self.cli("evidence", rows[0]["id"])[0]
        self.assertEqual(ev["locator"], "page:1/line:4")
        self.assertEqual(ev["data"]["dates"]["report"], "2024-10-01")
        self.assertEqual(ev["data"]["date_sources"]["sample"][0]["locator"], "page:1/line:1")
        self.assertEqual(ev["data"]["date_sources"]["sample"][0]["label"], "Дата забора")
        result = self.build(start="2024-09-01", end="2024-09-30")
        with (self.root / result["path"] / "upload" / "clinical-001.csv").open(
            encoding="utf-8"
        ) as f:
            out = list(csv.DictReader(f))
        self.assertEqual([r["result"] for r in out], ["12", "<0,5"])
        self.assertTrue(all(r["basis"] == "sample" for r in out))

    @skipUnless(all(shutil.which(tool) for tool in documents.TOOLS[:3]), "Requires Poppler")
    def test_multi_page_pdf_independent_headers(self):
        self.add(
            self.file(
                "pages.pdf",
                pdf(
                    "Collected: 2024-01-21\nTest;Result\nAlpha;17",
                    "Report date: 2024-03-01\nTest;Result\nBeta;negative",
                    "Test;Result\nGamma;7",
                ),
            )
        )
        found = {r["data"]["test"]: r for r in self.search(kind="clinical")}
        self.assertEqual(found["Alpha"]["data"]["day"], "2024-01-21")
        self.assertEqual(found["Beta"]["data"]["basis"], "report")
        self.assertNotIn("sample", found["Beta"]["data"])
        self.assertEqual(found["Gamma"]["data"]["day"], "")
        self.assertEqual(found["Gamma"]["locator"], "page:3/line:2")

    def test_labels_time_and_multiple_tables(self):
        self.add(
            self.file(
                "tables.txt",
                "Дата взятия биоматериала: 21.09.2024   Время взятия: 08:45\n"
                "Дата исследования: 22.09.2024\nДата выдачи: 23.09.2024\n"
                + HEADER
                + "Alpha;9;u\n\nCollected: 2024-10-03\nUnit|Result|Test\nu|15|Beta\n"
                "Visit date: 2024-12-01\nEvent;Scope\nCheck;Synthetic",
            )
        )
        first = self.search("Alpha", kind="clinical")[0]["data"]
        self.assertEqual(
            first["dates"],
            {"sample": "2024-09-21T08:45:00", "study": "2024-09-22", "report": "2024-09-23"},
        )
        self.assertEqual(
            self.search("Beta", kind="clinical")[0]["data"]["dates"], {"sample": "2024-10-03"}
        )
        self.assertEqual(self.search(kind="event")[0]["data"]["dates"], {"visit": "2024-12-01"})

    def test_explicit_row_and_manual_dates_take_precedence(self):
        doc = self.add(
            self.file(
                "rows.txt",
                "Collected: 2024-01-31\nTest;Result;Collected\nAlpha;7;2024-02-12\nBeta;9;",
            )
        )["document"]
        self.assertEqual(self.search("Alpha", kind="clinical")[0]["data"]["day"], "2024-02-12")
        row = self.search("Beta", kind="clinical")[0]
        self.assertEqual(row["data"]["day"], "2024-01-31")
        self.cli(
            "correct",
            row["id"],
            "--field",
            "sample",
            "2024-03-25",
            "--reason",
            "checked against source",
        )
        self.cli("refresh", "--document", doc)
        updated = self.search("Beta", kind="clinical")[0]
        self.assertEqual(updated["data"]["day"], "2024-03-25")
        self.assertNotIn("sample", updated["data"].get("date_sources", {}))
        self.cli("undo", row["id"], "--reason", "source date")
        self.assertEqual(self.search("Beta", kind="clinical")[0]["data"]["day"], "2024-01-31")

    def test_conflict_never_uses_report_as_collection(self):
        self.add(
            self.file(
                "conflict.txt",
                "Collected: 2024-01-21\nSample date: 2024-01-22\nReport date: 2024-02-21\n"
                + HEADER
                + "Alpha;7;u",
            )
        )
        item = self.search(kind="clinical")[0]
        self.assertFalse(item["data"]["day"])
        self.assertIn("conflicting header dates for sample", item["issues"])
        self.assertNotIn("2024-01-21", str(self.cli("queue")))
        self.assertIn("2024-01-21", str(self.cli("queue", "--snippets")))
        self.cli("correct", item["id"], "--field", "sample", "2024-01-22", "--reason", "confirmed")
        self.assertFalse(self.cli("queue")[0]["items"])
        self.assertEqual(self.search(kind="clinical")[0]["data"]["day"], "2024-01-22")

    def test_unknown_and_ambiguous_dates(self):
        self.add(
            self.file(
                "undated.txt",
                "2024-01-01\nBorn: 2010-01-01\n" + HEADER + "Alpha;0;u\f"
                "Collected: 03/04/2024\nReported: 2024-05-08\n" + HEADER + "Beta;9;u",
            )
        )
        self.assertFalse(self.search("Alpha", kind="clinical")[0]["data"]["day"])
        self.assertIn(
            "ambiguous or invalid sample", self.search("Beta", kind="clinical")[0]["issues"]
        )
        self.cli("configure", "--order", "DMY")
        self.assertEqual(self.search("Beta", kind="clinical")[0]["data"]["day"], "2024-04-03")

    def test_low_confidence_ocr_date_requires_confirmation(self):
        with patch.object(
            documents, "recognize", return_value=(RU, ["uncertain word at line 1, word 3"])
        ):
            self.add(self.file("scan.png", b"fixture"))
        row = self.search(kind="clinical")[0]
        self.assertIn("uncertain OCR date for sample", row["issues"])
        self.assertFalse(row["data"]["day"])
        self.cli("correct", row["id"], "--field", "sample", "20.09.2024", "--reason", "Checked")
        self.assertEqual(self.search("МаркерА", kind="clinical")[0]["data"]["day"], "2024-09-20")

    def test_csv_preamble_and_custom_text_mapping(self):
        self.add(self.file("sample.csv", "Collected: 2024-09-23\n" + HEADER + "Alpha;7;u"))
        self.add(
            self.file(
                "mapped.txt",
                "Fecha de entrega: 2024-08-01\nSample date: 2024-07-28\nNom|Valeur\nBeta|5",
            ),
            mapping={"test": "Nom", "result": "Valeur"},
        )
        self.assertEqual(
            sorted(r["data"]["day"] for r in self.search(kind="clinical")),
            ["2024-07-28", "2024-09-23"],
        )

    def test_spaced_table_preserves_empty_middle_column(self):
        self.add(
            self.file(
                "spaced.txt",
                "Collection date: 2024-10-23\nTest        Result      Unit      Range\n"
                "Example     positive              3-7\nAnother     32          u         0-50",
            )
        )
        row = self.search("Example", kind="clinical")[0]["data"]
        self.assertEqual((row["result"], row["unit"], row["range"]), ("positive", "", "3-7"))

    def test_wide_dates_are_not_assumed_to_be_samples(self):
        self.add(
            self.file("wide.csv", "Test;2024-01-01;2024-02-01;Unit\nExample;0;<5;u\nOther;;7;u")
        )
        rows = self.cli("timeline", "Example")
        self.assertEqual([r["data"]["result"] for r in rows[:-1]], ["0", "<5"])
        self.assertEqual([r["locator"] for r in rows[:-1]], ["row:2/column:2", "row:2/column:3"])
        self.assertTrue(all(r["data"]["basis"] == "date" for r in rows[:-1]))
        self.assertEqual(self.cli("timeline", "Other")[-1]["shown"], 1)

    def test_mixed_owner_block_does_not_reappear_in_text(self):
        self.cli("configure", "--subject", "A")
        path = self.file(
            "scope.txt",
            "Collected: 2024-01-01\nPatient ID;Test;Result\nA;Example;9\nB;UNRELATED;88",
        )
        self.add(path)
        self.assertFalse(self.search("UNRELATED"))
        self.assertEqual(len(self.search(kind="clinical")), 1)
        self.assertFalse(self.search(kind="text"))

    def test_old_record_can_be_refreshed_without_changing_release_or_user_edit(self):
        self.add(self.file("old.txt", RU))
        row = self.search("МаркерА", kind="clinical")[0]
        with self.db:
            self.db.execute(
                "UPDATE documents SET cache_key='old',coverage=json_set(coverage,'$.parser','1.0.0-rc.2','$.content','old')"
            )
            self.db.execute(
                "UPDATE records SET body=json_remove(body,'$.sample','$.report','$.date_sources','$.dates','$.day','$.basis') WHERE kind='clinical'"
            )
        self.cli("correct", row["id"], "--field", "result", "18", "--reason", "fixture")
        previous = self.build()
        self.assertEqual(core.status(self.db)["needs_reindex"], 1)
        list(intake.refresh(self.root, self.db))
        self.assertEqual(core.status(self.db)["needs_reindex"], 0)
        now = self.search("МаркерА", kind="clinical")[0]["data"]
        self.assertEqual((now["result"], now["day"]), ("18", "2024-09-20"))
        self.assertEqual(
            self.cli("evidence", row["id"], "--release", previous["release"])[0]["data"]["day"], ""
        )
