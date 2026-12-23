"""Local optional end-to-end checks with explicit coverage and no project argument."""

import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from . import documents, intake, records
from .core import connect, require
from .samples import REPORT, example_pdf


def version(program):
    exe = shutil.which(program)
    if not exe:
        return None
    try:
        job = subprocess.run(
            [exe, "--version" if program == "tesseract" else "-v"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
        lines = (job.stdout + job.stderr).decode("utf-8", "replace").splitlines()
        return lines[0][:100] if job.returncode == 0 and lines else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def archive_test(folder):
    root, db = connect(folder / "project", {})
    with closing(db):
        source = folder / "sample.txt"
        source.write_text(REPORT, encoding="utf-8")
        next(intake.ingest(root, db, [source], "demo", "check", "2024-10-01"))
        hits = list(records.search(db, kind="clinical"))
        require(
            len(hits) == 2 and all(r["data"]["day"] == "2024-09-20" for r in hits),
            "Check the installation and SQLite build.",
        )


def exercise(report, folder):
    def pdf():
        path = folder / "sample.pdf"
        path.write_bytes(example_pdf())
        require(documents.pages(path) == 1, "Check pdfinfo.")
        require(
            b"Example Alpha" in documents.run("pdftotext", "-layout", path, "-"), "Check pdftotext."
        )
        return documents.render(path, 1, folder / "page", pixels=1500)

    def ocr():
        image = folder / "page.ppm"
        if not image.exists() or report["checks"]["pdf"] != "pass":
            # A blank test page exercises engine and data loading without Poppler.
            image = folder / "blank.pgm"
            image.write_bytes(b"P5\n320 100\n255\n" + b"\xff" * 32000)
        words, _ = documents.recognize(image, report)
        if image.suffix == ".ppm":
            require(words, "Tesseract returned no text for the sample PDF. Check language packs.")

    results = report["checks"] = {}
    for feature, run in (("core", lambda: archive_test(folder)), ("pdf", pdf), ("ocr", ocr)):
        if not report["capabilities"][feature]:
            results[feature] = "unavailable"
            continue
        try:
            run()
            results[feature] = "pass"
        except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
            results[feature] = "failed"
            report["capabilities"][feature] = False
            message = str(exc) if type(exc) == ValueError else type(exc).__name__
            report["actions"].append(f"Check {feature} setup. {message}")


def check(ocr, timezone, run_tests=False, required=()):
    report = documents.doctor(ocr, timezone)
    if run_tests or required:
        report["versions"] = {program: version(program) for program in documents.TOOLS}
        with tempfile.TemporaryDirectory() as tmp:
            exercise(report, Path(tmp))
    report["required"] = sorted({"core", "timezone", *required})
    report["ready"] = all(report["capabilities"][name] for name in report["required"])
    return report
