"""Opt-in streaming, replay and summary check over 100,000 generated records."""

import sys
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from health_data import core, intake, summary

COUNT = 100_000


def exercise():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        src = base / "activity.zip"
        start = datetime(2024, 1, 1)
        with (
            zipfile.ZipFile(src, "w", compression=zipfile.ZIP_DEFLATED) as z,
            z.open("apple_health_export/export.xml", "w") as stream,
        ):
            stream.write(b"<HealthData>")
            for i in range(COUNT):
                when = (start + timedelta(minutes=i)).isoformat() + "+00:00"
                stream.write(
                    f'<Record type="HKQuantityTypeIdentifierStepCount" value="2" unit="count" sourceName="Synthetic" startDate="{when}" endDate="{when}"/>'.encode()
                )
            stream.write(b"</HealthData>")
        root, db = core.connect(base / "private", {})
        with closing(db):

            def ingest():
                return next(intake.ingest(root, db, [src], "sample", "one", "2025-01-01"))

            result = ingest()
            core.require(result["coverage"]["records"]["device"] == COUNT, "Unexpected count")
            core.require(ingest()["cached"], "Reimport did not use cache")
            totals = list(summary.aggregate(db, metric="steps"))
            core.require(totals[-1]["coverage"]["used"] == COUNT, "Coverage mismatch")
            core.require(sum(int(r["value"]) for r in totals[:-1]) == 2 * COUNT, "Unexpected sum")
            print(COUNT, "records,", len(totals) - 1, "days,", 2 * COUNT, "steps, replay stable")


if __name__ == "__main__":
    exercise()
