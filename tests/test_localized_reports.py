"""Synthetic documents only. Cover UTF-8 ZIP flags and table alignment without vendor data."""

import struct

from fixtures import record, xml, zip_files
from test_workflows import Project, core, intake


class AppleNames(Project):
    def test_offsets_keep_their_sign_minutes_and_transition(self):
        self.add(
            self.file(
                "zones.xml",
                xml(
                    record(3, "2024-03-10 01:00:00 -0500", "2024-03-10 04:00:00 -0400"),
                    record(4, "2024-03-11 08:15:00 +0545"),
                    record(5, "2024-03-12 08:15:00 +0000"),
                ),
            )
        )
        offsets = {
            (r["data"]["offset"], r["data"]["end_offset"]) for r in self.search(kind="device")
        }
        self.assertEqual(offsets, {("-0500", "-0400"), ("+0545", "+0545"), ("+0000", "+0000")})

    def test_repeated_identity_keys_are_checked_for_each_record(self):
        self.cli("configure", "--subject", "A")
        data = xml(record(1, userId="A"), record(2, userId="B"), record(3, userId="A"))
        result = self.add(self.file("export.xml", data))
        self.assertEqual(result["coverage"]["skipped"]["different or unidentified person"], 1)
        self.assertEqual(sorted(r["data"]["value"] for r in self.search(kind="device")), ["1", "3"])

    def test_localized_name_in_standard_zip_and_cda_excluded(self):
        z = zip_files(
            self.work / "standard.zip",
            {
                "one/экспорт.xml": xml(record(9)),
                "one/export_cda.xml": "<ClinicalDocument/>",
                "one/extra.xml": xml(record(50)),
            },
        )
        result = self.add(z)
        self.assertEqual(result["coverage"]["records"]["device"], 1)
        self.assertEqual(result["coverage"]["skipped"]["unrecognized ZIP member"], 2)
        self.assertEqual(self.sums("steps")[0]["value"], "9")

    def test_unmarked_utf8_member_replay_and_upgrade(self):
        archive = zip_files(self.work / "example.zip", {"example/экспорт.xml": xml(record(7))})
        raw = bytearray(archive.read_bytes())
        # Retain the UTF-8 bytes and clear the language flag in both ZIP headers.
        for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            pos = raw.index(signature) + offset
            flags = struct.unpack_from("<H", raw, pos)[0]
            struct.pack_into("<H", raw, pos, flags & ~0x800)
        archive.write_bytes(raw)
        result = self.add(archive)
        self.assertEqual(result["state"], "active")
        self.assertEqual(self.sums("steps")[0]["value"], "7")
        self.assertTrue(self.add(archive)["cached"])
        rid = self.search(kind="device")[0]["id"]
        with self.db:
            self.db.execute(
                "UPDATE documents SET cache_key='old',coverage=json_set(coverage,'$.parser','1.0.0-rc.2')"
            )
        self.assertEqual(core.status(self.db)["needs_reindex"], 1)
        list(intake.refresh(self.root, self.db))
        self.assertEqual(self.search(kind="device")[0]["id"], rid)
        self.assertEqual(core.status(self.db)["needs_reindex"], 0)

    def test_aliases_cannot_merge_profiles(self):
        z = zip_files(
            self.work / "multiple.zip",
            {"one/ЭКСПОРТ.XML": xml(record(5)), "one/export.xml": xml(record(11))},
        )
        self.assertEqual(self.add(z)["state"], "review")
        self.assertFalse(self.search(kind="device"))


class PortalTables(Project):
    def test_centered_wrapped_label_preserves_whole_fragment(self):
        def line(*values):
            return "".join(f"{v:<25}" for v in values).rstrip()

        header = line(
            "Тест", "Результат", "Норма", "Отклонение", "Критичность отклонения", "Ед. изм."
        )
        block = ["Условное название", line("", "5", "2-9", "-", "-", "ед"), "вторая строка"]
        self.add(self.file("block.txt", "\n".join(["Дата: 24.06.2024", header, "", *block, ""])))
        row = self.search(kind="clinical")[0]
        self.assertEqual(row["data"]["test"], "Условное название вторая строка")
        self.assertEqual(row["data"]["unit"], "ед")
        self.assertEqual(row["locator"], "page:1/line:5")
        self.assertEqual(self.cli("evidence", row["id"])[0]["raw"], "\n".join(block))

    def test_unaligned_continuations_and_missing_values_are_not_joined(self):
        def line(*values):
            return "".join(f"{v:<25}" for v in values).rstrip()

        header = line(
            "Тест", "Результат", "Норма", "Отклонение", "Критичность отклонения", "Ед. изм."
        )
        data = [
            header,
            "",
            "Раздел",
            line("", "", "2-9", "-", "-", "ед"),
            "подпись",
            "",
            "Отдельное поле:",
            line("", "5", "", "-", "-", "ед"),
            "слово",
            "",
        ]
        self.add(self.file("ambiguous.txt", "\n".join(data)))
        self.assertFalse(self.search(kind="clinical"))
        self.assertTrue(self.search("Раздел", kind="text"))

    def test_study_heading_and_single_character_cells(self):
        self.add(
            self.file(
                "portal.txt",
                "Дата проведения исследования: 24.07.2024.\n"
                "Тест                Результат        Норма\n"
                "Индекс А            0                1-9\n"
                "Индекс Б                             9\n"
                "Индекс В            <0,5             0-1\n",
            )
        )
        rows = {r["data"]["test"]: r["data"] for r in self.search(kind="clinical")}
        self.assertEqual(set(rows), {"Индекс А", "Индекс В"})
        self.assertEqual(rows["Индекс А"]["result"], "0")
        self.assertEqual(rows["Индекс В"]["operator"], "<")
        self.assertEqual(rows["Индекс В"]["day"], "2024-07-24")
        self.assertEqual(rows["Индекс В"]["basis"], "study")
        self.assertEqual(rows["Индекс В"]["date_sources"]["study"][0]["locator"], "page:1/line:1")

    def test_split_severity_header_preserves_the_unit_and_unlabelled_date(self):
        def cells(*values):
            return "".join(f"{v:<20}" for v in values).rstrip()

        data = "\n".join(
            [
                "Дата: 24.07.2024",
                cells("", "", "", "", "Критичность"),
                cells("Тест", "Результат", "Норма", "Отклонение", "", "Ед. изм."),
                cells("", "", "", "", "отклонения"),
                "",
                cells("Проба 1", "3", "1-5", "-", "-", "ед"),
                cells("Проба 2", "нет", "", "-", "-", "ед"),
                cells("Проба 3", "", "1-2", "", "", "ед"),
                cells("", "4", "1-2", "", "", "ед"),
            ]
        )
        self.add(self.file("wide.txt", data))
        rows = {r["data"]["test"]: r["data"] for r in self.search(kind="clinical")}
        self.assertEqual(set(rows), {"Проба 1", "Проба 2"})
        self.assertEqual(rows["Проба 2"]["result"], "нет")
        self.assertEqual(rows["Проба 2"]["unit"], "ед")
        self.assertEqual(rows["Проба 1"]["range"], "1-5")
        self.assertEqual(rows["Проба 1"]["basis"], "date")
        self.assertNotIn("sample", rows["Проба 1"])

    def test_new_aliases_still_require_matching_owner_and_unambiguous_date(self):
        self.add(
            self.file("guard.txt", "ФИО: A\nДата: 24.07.2024\nТест;Результат;Норма\nСкрыт;9;1-2")
        )
        self.assertFalse(self.search("Скрыт"))
        self.add(self.file("ambiguous.txt", "Дата: 03.04.2024\nТест;Результат;Норма\nПример;9;1-2"))
        item = self.search(kind="clinical")[0]
        self.assertIn("ambiguous or invalid date", item["issues"])
        self.assertFalse(item["data"]["day"])
