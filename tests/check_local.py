"""Run verification locally using the selected interpreter, with no hosted workflow."""

import argparse
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Require both PDF and OCR support")
    parser.add_argument("--ocr", default="eng+rus")
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--large", action="store_true", help="Also run the 100,000 record replay")
    options = parser.parse_args()
    interpreter = [sys.executable, "-I", "-B"]
    command = [
        *interpreter,
        ROOT / "scripts/health.py",
        "doctor",
        "--check",
        "--ocr",
        options.ocr,
        "--timezone",
        options.timezone,
    ]
    if options.full:
        command += ["--require", "pdf", "ocr"]
    probe = subprocess.run(command, cwd=ROOT)
    tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=1).run(tests)
    for case, why in result.skipped:
        print("SKIPPED", case.id(), why)
    print(
        json.dumps(
            {
                "tests": result.testsRun,
                "passed": result.testsRun
                - len(result.skipped)
                - len(result.errors)
                - len(result.failures),
                "skipped": len(result.skipped),
                "diagnostic_exit": probe.returncode,
            }
        ),
        flush=True,
    )
    if not result.wasSuccessful() or not result.testsRun or probe.returncode:
        return 1
    if options.large:
        return subprocess.call([*interpreter, ROOT / "tests/large_export.py"], cwd=ROOT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
