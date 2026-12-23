#!/usr/bin/env python3
"""Health Data Skill command line. UTF-8 JSON Lines output."""

import argparse
import csv
import json
import os
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Python 3.11 or later is required. See references/setup.md.")
try:
    import sqlite3
    from importlib import import_module

    for component in ("xml.parsers.expat", "zlib"):
        import_module(component)
except ImportError as missing:
    sys.exit(
        f"Missing Python component {missing.name}. Install a full Python build with SQLite, XML and zlib. See references/setup.md."
    )
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from health_data import documents, intake, records, release, review, summary
from health_data.core import (
    DEFAULT,
    connect,
    encode,
    log,
    require,
    require_screened,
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


def pairs(initial, values):
    if not values:
        return initial
    result = dict(initial or {})
    for key, value in values:
        require(key not in result, "Specify each field only once")
        result[key] = value
    return result


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)

    def command(name, help):
        p = sub.add_parser(name, help=help, description=help)
        if name == "wizard":
            p.add_argument("project", nargs="?", help="Project folder or omit for the start menu")
        elif name != "doctor":
            p.add_argument("project", help="Private project folder")
        return p

    p = command("doctor", "Check Python, local PDF and OCR tools and zone data")
    p.add_argument("--ocr", default="eng")
    p.add_argument("--timezone", default="UTC")
    p.add_argument(
        "--check",
        action="store_true",
        help="Exercise supported features on temporary synthetic data",
    )
    p.add_argument(
        "--require",
        nargs="+",
        choices=("pdf", "ocr"),
        default=[],
        help="Also test and require these optional capabilities",
    )
    p = command("wizard", "Start or resume a local terminal walkthrough")
    p.add_argument("input", nargs="?")
    p.add_argument("--language", choices=["ru", "en"])
    p = command("demo", "Create a separate project with invented examples in an empty folder")
    p.add_argument("--language", choices=["ru", "en"], default="en")
    for action in ("init", "configure"):
        p = command(
            action,
            "Create or resume without resetting"
            if action == "init"
            else "Update only supplied preferences",
        )
        for key in DEFAULT:
            p.add_argument("--" + key.replace("_", "-"))
    p = command("status", "Read preferences, counts and release pointers")
    p.add_argument(
        "--brief", action="store_true", help="Hide the subject and private destination names"
    )
    command("history", "Read processing history")
    command("documents", "Show sources, coverage, errors and snapshot comparisons")
    p = command(
        "queue", "Page through pending decisions and warnings without source text by default"
    )
    p.add_argument("--document")
    p.add_argument("--snippets", action="store_true")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--offset", type=int, default=0)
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
            p.add_argument(
                "--summary", action="store_true", help="One batch report without filenames"
            )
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
        p.add_argument("--column", nargs=2, action="append", metavar=("FIELD", "HEADER"))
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
    p.add_argument("--field", nargs=2, action="append", metavar=("FIELD", "VALUE"))
    p.add_argument("--reason", required=True)
    p.add_argument("--visually-verified", action="store_true")
    for action in ("acknowledge", "undo"):
        p = command(
            action,
            "Acknowledge a warning"
            if action == "acknowledge"
            else "Undo a record edit or document decision",
        )
        p.add_argument("id")
        p.add_argument("--reason", required=True)
    for action in ("summary", "trend", "export", "preview"):
        p = command(
            action,
            {
                "summary": "Daily or hourly source-aware device summaries",
                "trend": "Monthly gaps and changes for a metric",
                "export": "Stage and verify a local upload set",
                "preview": "Validate an exact local selection without keeping a release",
            }[action],
        )
        p.add_argument("--from", dest="start", required=action == "trend")
        p.add_argument("--to", dest="end", required=action == "trend")
        p.add_argument("--source-id")
        if action in ("export", "preview"):
            if action == "export":
                p.add_argument("--expect-preview", help="Stop if the proposed release changed")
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
        overview = status(db)
        if cmd == "status" and a.brief:
            overview["subject_set"] = bool(overview["settings"].pop("subject"))
            overview["destination_count"] = len(overview.pop("targets"))
        yield overview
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
        require_screened(db)
        results = intake.ingest(
            root,
            db,
            a.inputs,
            a.source,
            a.batch,
            a.received,
            a.series,
            pairs(a.map, a.column),
            a.ocr_pages,
        )
        if a.summary:
            yield review.report(results, a.source, a.batch)
        else:
            yield from results
    elif cmd == "refresh":
        mapping = pairs(a.map, a.column)
        require(
            a.document or not (mapping is not None or a.ocr_pages),
            "Specify a document for mapping or OCR",
        )
        yield from intake.refresh(root, db, a.document, mapping, a.ocr_pages)
    elif cmd == "queue":
        yield review.queue(db, a.document, a.snippets, a.limit, a.offset, root)
    elif cmd == "snapshot":
        require_screened(db)
        yield intake.select_snapshot(db, a.document, a.action)
    elif cmd == "version":
        require_screened(db)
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
        yield records.correct(db, a.record, pairs(a.set, a.field), a.reason, a.visually_verified)
    elif cmd == "acknowledge":
        yield records.acknowledge(db, a.id, a.reason)
    elif cmd == "undo":
        require_screened(db)
        if len(a.id) == 64:
            yield intake.undo_decision(db, a.id, a.reason)
        else:
            yield records.undo_edit(db, a.id, a.reason)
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
    elif cmd in ("preview", "export"):
        build = release.preview if cmd == "preview" else release.build
        yield build(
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
            expected=getattr(a, "expect_preview", None),
        )
    elif cmd == "confirm":
        yield release.confirm(root, db, a.target, a.release)


def main():
    os.umask(0o077)
    csv.field_size_limit(64 * 1024**2)
    sys.stdout.reconfigure(encoding="utf-8")
    a = parser().parse_args()
    if a.command == "demo":
        from health_data.demo import create

        print(encode(create(a.project, a.language)))
        return
    if a.command == "wizard":
        from health_data.wizard import start

        if not sys.stdin.isatty():
            sys.stdin.reconfigure(encoding="utf-8")
        try:
            start(a.project, a.input, a.language)
        except (EOFError, KeyboardInterrupt):
            print()
        return
    if a.command == "doctor":
        from health_data.diagnostics import check

        report = check(a.ocr, a.timezone, a.check, a.require)
        print(encode(report))
        if not report["ready"]:
            sys.exit(2)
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
            "acknowledge",
            "undo",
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
