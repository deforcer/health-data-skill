#!/usr/bin/env python3
"""Health Data Skill command line. UTF-8 JSON Lines output."""

import argparse
import csv
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Python 3.11 or later is required. See references/setup.md.")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from health_data import documents, intake, records, release, summary
from health_data.core import (
    DEFAULT,
    connect,
    encode,
    log,
    require,
    resume,
    settings,
    status,
    validate,
)


def obj(arg):
    if arg.startswith("@"):
        arg = Path(arg[1:]).read_text(encoding="utf-8-sig")
    value = json.loads(arg)
    require(isinstance(value, dict), "Expected a JSON object or @file.json")
    return value


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)

    def command(name, help):
        p = sub.add_parser(name, help=help, description=help)
        if name != "doctor":
            p.add_argument("project", help="Private project folder")
        return p

    p = command("doctor", "Check Python, local PDF and OCR tools and zone data")
    p.add_argument("--ocr", default="eng")
    p.add_argument("--timezone", default="UTC")
    for action in ("init", "configure"):
        p = command(
            action,
            "Create or resume without resetting"
            if action == "init"
            else "Update only supplied preferences",
        )
        for key in DEFAULT:
            p.add_argument("--" + key.replace("_", "-"))
    command("status", "Read preferences, counts and release pointers")
    command("history", "Read processing history")
    command("documents", "Show sources, coverage, errors and snapshot comparisons")
    for action in ("inventory", "import", "refresh"):
        p = command(
            action,
            {
                "inventory": "Preview hashes, copies and candidate formats without indexing",
                "import": "Store immutable originals and index records",
                "refresh": "Refresh stale adapters or explicitly retry a document",
            }[action],
        )
        if action != "refresh":
            p.add_argument("inputs", nargs="+", help="Explicit file or folder")
        if action == "inventory":
            p.add_argument("--names", action="store_true", help="Include private names and hashes")
            continue
        if action == "import":
            p.add_argument("--batch", required=True)
            p.add_argument("--source", required=True)
            p.add_argument("--received", default=date.today().isoformat())
            p.add_argument(
                "--series", default="", help="Shared alias for successive full snapshots"
            )
            p.add_argument(
                "--single-person",
                required=True,
                action="store_true",
                help="Confirm unlabelled content belongs to this project",
            )
        else:
            p.add_argument("--document")
        p.add_argument("--map", type=obj, help="Map source fields with a JSON object or @file")
        p.add_argument("--ocr-pages", nargs="+", help="PDF page numbers or all")
    p = command("snapshot", "Resolve a pending full export comparison")
    p.add_argument("document")
    p.add_argument("action", choices=("replace", "combine", "skip"))
    p = command("version", "Resolve a changed file with the same source and relative name")
    p.add_argument("document")
    p.add_argument("action", choices=("replace", "separate", "skip"))
    p.add_argument("--previous")
    for action in ("find", "review"):
        p = command(
            action, "Search active results" if action == "find" else "Inspect unresolved issues"
        )
        p.add_argument("query", nargs="?", default="")
        p.add_argument("--kind", choices=("clinical", "text", "event", "device"))
        p.add_argument("--document")
        p.add_argument("--all-rows", action="store_true")
        p.add_argument("--limit", type=int, default=30)
    p = command("evidence", "Locate original, raw fragment, origins and corrections")
    p.add_argument("record")
    p.add_argument("--release", help="Read the extraction and corrections used at release time")
    p = command("trace", "Recover the input IDs for a released summary")
    p.add_argument("release")
    p.add_argument("selection")
    p = command("timeline", "Show primary rows for an exact original test label, in date order")
    p.add_argument("test")
    p.add_argument("--from", dest="start")
    p.add_argument("--to", dest="end")
    p = command("correct", "Append a correction without modifying the original record")
    p.add_argument("record")
    p.add_argument("--set", type=obj, default={})
    p.add_argument("--reason", required=True)
    p.add_argument("--visually-verified", action="store_true")
    for action in ("summary", "trend", "export"):
        p = command(
            action,
            {
                "summary": "Daily or hourly source-aware device summaries",
                "trend": "Monthly gaps and changes for a metric",
                "export": "Stage and verify a local upload set",
            }[action],
        )
        p.add_argument("--from", dest="start", required=action == "trend")
        p.add_argument("--to", dest="end", required=action == "trend")
        p.add_argument("--source-id")
        if action == "export":
            p.add_argument("--target", required=True, help="Destination alias")
            p.add_argument("--profile", choices=release.PROFILES["profiles"], required=True)
            p.add_argument("--plan", default="")
            p.add_argument("--limits", type=obj)
            p.add_argument(
                "--wording", type=obj, help="Local translation of references/wording.json"
            )
            p.add_argument("--occupied", type=int, default=0)
            p.add_argument("--occupied-bytes", type=int, default=0)
            p.add_argument("--reserve", type=int, default=0)
            p.add_argument("--include", nargs="+", choices=release.COLUMNS.keys(), required=True)
            p.add_argument("--documents", nargs="+")
            p.add_argument("--attach", nargs="+", help="Approved full PDF document IDs")
        else:
            p.add_argument("--metric", choices=summary.RULES.keys(), required=action == "trend")
            if action == "summary":
                p.add_argument("--hourly", action="store_true")
                p.add_argument("--trace", action="store_true")
    p = command("confirm", "Record a user-confirmed remote file set without network access")
    p.add_argument("target")
    p.add_argument("release")
    p.add_argument("--uploaded", action="store_true", required=True)
    return cli


def perform(a, root, db):
    cmd = a.command
    if cmd == "init" or cmd == "status":
        yield status(db)
    elif cmd == "configure":
        old = settings(db)
        updates = {k: v for k, v in vars(a).items() if k in DEFAULT and v is not None}
        require(
            "subject" not in updates
            or updates["subject"] == old["subject"]
            or not db.execute("SELECT 1 FROM documents").fetchone(),
            "Create a separate project for another person",
        )
        updated = validate({**old, **updates})
        if updated["ocr"] != old["ocr"]:
            require(
                set(updated["ocr"].split("+")) <= set(documents.languages()),
                "OCR languages unavailable. Run doctor before changing the setting.",
            )
        db.execute("UPDATE settings SET body=?", (encode(updated),))
        log(db, cmd, updates)
        changed = list(intake.refresh(root, db))
        yield dict(settings=updated, refreshed=len(changed))
    elif cmd == "history":
        for row in db.execute("SELECT * FROM history ORDER BY seq"):
            yield dict(row)
    elif cmd == "inventory":
        yield from intake.inventory(root, db, a.inputs, a.names)
    elif cmd == "import":
        yield from intake.ingest(
            root, db, a.inputs, a.source, a.batch, a.received, a.series, a.map, a.ocr_pages
        )
    elif cmd == "refresh":
        require(a.document or not (a.map or a.ocr_pages), "Specify a document for mapping or OCR")
        yield from intake.refresh(root, db, a.document, a.map, a.ocr_pages)
    elif cmd == "snapshot":
        yield intake.select_snapshot(db, a.document, a.action)
    elif cmd == "version":
        yield intake.decide_version(db, a.document, a.action, a.previous)
    elif cmd == "documents":
        yield from records.documents(db)
    elif cmd in ("find", "review"):
        if cmd == "review":
            yield from records.documents(db, True)
        yield from records.search(
            db, a.query, a.kind, a.document, a.all_rows, cmd == "review", a.limit
        )
    elif cmd == "correct":
        yield records.correct(db, a.record, a.set, a.reason, a.visually_verified)
    elif cmd == "evidence":
        yield records.evidence(root, db, a.record, a.release)
    elif cmd == "trace":
        yield release.trace(root, a.release, a.selection)
    elif cmd == "timeline":
        yield from records.timeline(db, a.test, a.start, a.end)
    elif cmd == "summary":
        yield from summary.aggregate(db, a.start, a.end, a.metric, a.source_id, a.hourly, a.trace)
    elif cmd == "trend":
        yield from summary.trend(db, a.start, a.end, a.metric, a.source_id)
    elif cmd == "export":
        yield release.build(
            root,
            db,
            a.target,
            a.profile,
            a.plan,
            a.include,
            a.limits,
            a.occupied,
            a.reserve,
            a.occupied_bytes,
            a.start,
            a.end,
            a.documents,
            a.attach,
            a.source_id,
            a.wording,
        )
    elif cmd == "confirm":
        yield release.confirm(root, db, a.target, a.release)


def main():
    os.umask(0o077)
    csv.field_size_limit(64 * 1024**2)
    sys.stdout.reconfigure(encoding="utf-8")
    a = parser().parse_args()
    if a.command == "doctor":
        print(encode(documents.doctor(a.ocr, a.timezone)))
        return
    init = (
        {k: v for k, v in vars(a).items() if k in DEFAULT and v is not None}
        if a.command == "init"
        else None
    )
    root, db = connect(a.project, init)
    with closing(db), db:
        modify = a.command in (
            "init",
            "configure",
            "import",
            "refresh",
            "snapshot",
            "version",
            "correct",
            "export",
            "confirm",
        )
        if modify and a.command != "import":
            db.execute("BEGIN IMMEDIATE")
        for record in perform(a, root, db):
            print(encode(record))
        if modify:
            db.commit()
            resume(root, db)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, csv.Error, OverflowError) as error:
        print(encode({"error": str(error)}), file=sys.stderr)
        sys.exit(2)
