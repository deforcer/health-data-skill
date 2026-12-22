"""Adapter dispatch, intake cache and comparison of full device exports."""

import csv
import hashlib
import json
import zipfile
from collections import Counter
from datetime import date
from xml.parsers.expat import ExpatError

from . import clinical, devices, documents
from .core import (
    METHOD,
    digest,
    encode,
    inputs,
    log,
    original,
    preserve,
    require,
    settings,
    uid,
)

TYPES = {
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".bmp": "image",
    ".txt": "text",
    ".tsv": "csv",
    ".csv": "csv",
    ".xml": "apple",
    ".zip": "zip",
}


def detect(path):
    if devices.FITBIT.fullmatch(path.name):
        return "fitbit"
    return TYPES.get(path.suffix.lower(), "unknown")


def inventory(root, db, selected, names=False):
    found = set()
    counts = Counter()
    for path, relative in inputs(root, selected):
        doc = digest(path)
        exact = (
            doc in found
            or db.execute("SELECT 1 FROM documents WHERE id=?", (doc,)).fetchone() is not None
        )
        changed = bool(
            db.execute(
                "SELECT 1 FROM origins WHERE path=? AND document<>?", (relative, doc)
            ).fetchone()
        )
        found.add(doc)
        kind = detect(path)
        counts[kind] += 1
        counts["bytes"] += path.stat().st_size
        counts["copies"] += int(exact)
        counts["changed_names"] += int(changed)
        if names:
            yield dict(
                path=relative, document=doc, format_candidate=kind, copy=exact, changed=changed
            )
    yield dict(totals=dict(counts))


class Context:
    def __init__(self, root, db, doc, adapter, options):
        self.root, self.db, self.doc, self.adapter, self.options = root, db, doc, adapter, options
        self.prefs = settings(db)
        self.counts = Counter()
        self.skips = Counter()
        self.warnings = Counter()
        self.periods = {}
        self.foreign_page = False
        self.content = hashlib.sha256()

    def skip(self, reason):
        self.skips[reason] += 1

    def belongs(self, person):
        return bool(person and person == self.prefs["subject"])

    def add(self, kind, loc, raw, data, issues, method):
        rid = uid(self.doc, loc, kind)
        if kind == "device":
            data["fingerprint"] = uid(
                *(
                    data.get(k)
                    for k in (
                        "metric",
                        "type",
                        "value",
                        "unit",
                        "instant",
                        "finish",
                        "date_only",
                        "source_id",
                        "identity",
                        "revision",
                    )
                )
            )
        day = data.get("instant") or data.get("day") or data.get("date_only")
        if day:
            key = data["source_id"] + "/" + data["metric"] if kind == "device" else data["basis"]
            span = self.periods.setdefault(key, dict(first=day, last=day, count=0))
            span["first"] = min(span["first"], day)
            span["last"] = max(span["last"], day)
            span["count"] += 1
        body = encode(data)
        flags = encode(issues)
        self.content.update(encode([rid, method, raw, body, flags]).encode())
        self.db.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?)",
            (rid, self.doc, loc, method + "@" + METHOD, raw, kind, body, flags),
        )
        self.counts[kind] += 1
        self.warnings.update(issues)

    def report(self):
        return dict(
            records=dict(self.counts),
            skipped=dict(self.skips),
            warnings=dict(self.warnings),
            periods=self.periods,
            content=self.content.hexdigest(),
        )


ADAPTERS = {
    "pdf": documents.document,
    "image": documents.document,
    "text": clinical.text_file,
    "csv": clinical.table,
    "apple": devices.parse,
    "fitbit": devices.parse,
    "zip": devices.parse,
}


def fallback(ctx, path):
    with path.open("rb") as f:
        data = f.read(4 * 1024**2 + 1)
    if len(data) <= 4 * 1024**2 and b"\x00" not in data:
        try:
            clinical.page(
                ctx, "file:1", data.decode("utf-8-sig"), "fallback", ["unknown format, text only"]
            )
            return
        except UnicodeError:
            pass
    ctx.skip("unrecognized or oversized file, original only")


def cache_key(adapter, options, prefs):
    relevant = {"subject"}
    if adapter in ("image", "pdf"):
        relevant.add("ocr")
    if adapter in ("zip", "fitbit"):
        relevant.add("fitbit_zone")
    return uid(METHOD, adapter, options, {k: prefs[k] for k in relevant})


def compare(db, doc, series):
    """Bound memory by comparing signatures and metric coverage inside SQLite."""
    if not series:
        return None
    ids = [
        r[0]
        for r in db.execute(
            "SELECT id FROM documents WHERE id<>? AND state='active' AND series=? ORDER BY id",
            (doc, series),
        )
    ]
    if not ids:
        return None
    db.execute("DROP TABLE IF EXISTS temp.comparison")
    db.execute(
        """CREATE TEMP TABLE comparison AS
        SELECT r.id rid,r.document=? AS fresh, json_extract(body,'$.metric') metric,
        coalesce(json_extract(body,'$.instant'),json_extract(body,'$.date_only')) t, json_extract(body,'$.fingerprint') fp,
        json_extract(body,'$.identity') ident, json_extract(body,'$.revision') rev
        FROM records r JOIN documents d ON r.document=d.id WHERE r.kind='device'
        AND (r.document=? OR (d.series=? AND d.state='active'))""",
        (doc, doc, series),
    )
    db.execute("CREATE INDEX comp ON comparison(fresh,fp)")
    db.execute("CREATE INDEX comp_identity ON comparison(fresh,ident)")
    coverage = [
        dict(r)
        for r in db.execute("""SELECT fresh,metric,min(t) first,max(t) last,count(*) n
            FROM comparison GROUP BY fresh,metric ORDER BY fresh,metric""")
    ]
    lost = db.execute("""SELECT count(*) FROM comparison a WHERE fresh=0 AND NOT EXISTS
                         (SELECT 1 FROM comparison b WHERE b.fresh=1 AND b.fp=a.fp)""").fetchone()[
        0
    ]
    revisions = db.execute("""SELECT count(*) FROM comparison a WHERE fresh=0 AND ident<>'' AND EXISTS
                  (SELECT 1 FROM comparison b WHERE b.fresh=1 AND b.ident=a.ident AND b.rev<>a.rev)""").fetchone()[
        0
    ]
    transfers = {}
    unresolved = []
    corrected = list(
        db.execute("""SELECT a.rid,a.fp,max(e.seq) last FROM comparison a
        JOIN edits e ON e.record=a.rid WHERE a.fresh=0 GROUP BY a.rid,a.fp ORDER BY a.rid""")
    )
    for old, fp, last in corrected:
        found = db.execute(
            """SELECT a.fresh,a.rid,r.raw FROM comparison a
            JOIN records r ON r.id=a.rid WHERE a.fp=? ORDER BY a.fresh LIMIT 3""",
            (fp,),
        ).fetchall()
        if (
            len(found) == 2
            and found[1]["fresh"]
            and found[0]["raw"] == found[1]["raw"]
            and not db.execute("SELECT 1 FROM edits WHERE record=?", (found[1]["rid"],)).fetchone()
        ):
            transfers[old] = {"to": found[1]["rid"], "last_edit": last}
        else:
            unresolved.append(old)
    return dict(
        previous=ids,
        metrics=coverage,
        absent_or_changed=lost,
        revised=revisions,
        exact_corrections=transfers,
        review_corrections=unresolved,
    )


def process(ctx, path, series, old_state=None):
    db = ctx.db
    doc = ctx.doc
    db.execute("SAVEPOINT parse")
    try:
        if ctx.adapter in ("csv", "text", "image"):
            require(path.stat().st_size <= 64 * 1024**2, "File exceeds 64 MiB adapter limit")
        ADAPTERS.get(ctx.adapter, fallback)(ctx, path)
        if not ctx.counts:
            ctx.skip("no indexed records")
        state = "active" if ctx.counts else "review"
        if ctx.counts["device"] and not series:
            method = db.execute(
                "SELECT method FROM records WHERE document=? AND kind='device' LIMIT 1", (doc,)
            ).fetchone()[0]
            series = (
                "apple"
                if method.startswith("apple")
                else ("fitbit" if ctx.adapter == "zip" else "")
            )
        if old_state == "archived":
            state = old_state
        report = ctx.report()
        if state == "active" and ctx.counts["device"]:
            diff = compare(db, doc, series)
            if diff and old_state != "active":
                state = "pending"
                report["comparison"] = diff
    except (
        csv.Error,
        UnicodeError,
        ValueError,
        ExpatError,
        zipfile.BadZipFile,
        RuntimeError,
        EOFError,
        OSError,
        OverflowError,
    ) as exc:
        db.execute("ROLLBACK TO parse")
        if old_state in ("active", "archived"):
            raise ValueError("Reprocessing failed. Previous version preserved.") from exc
        reason = str(exc)[:200] if type(exc) == ValueError else type(exc).__name__
        state = "review"
        report = dict(error=reason, records={}, skipped={"unreadable file": 1})
    db.execute("RELEASE parse")
    key = cache_key(ctx.adapter, ctx.options, ctx.prefs)
    db.execute(
        "UPDATE documents SET state=?,coverage=?,series=?,options=?,cache_key=? WHERE id=?",
        (state, encode(report), series, encode(ctx.options), key, doc),
    )
    return dict(document=doc, state=state, coverage=report, series=series)


def ingest(root, db, selected, source, batch, received, series="", mapping=None, ocr_pages=None):
    require(bool(source.strip()) and bool(batch.strip()), "Supply a source and batch ID")
    require(date.fromisoformat(received).isoformat() == received, "Use YYYY-MM-DD for intake")
    for path, relative in inputs(root, selected):
        doc = digest(path)
        result = {"document": doc, "path": relative}
        with db:
            if not db.in_transaction:
                db.execute("BEGIN IMMEDIATE")
            target = preserve(root, path, doc)
            old = db.execute("SELECT * FROM documents WHERE id=?", (doc,)).fetchone()
            if old:
                result.update(cached=True, state=old["state"], coverage=json.loads(old["coverage"]))
            else:
                adapter = detect(path)
                options = dict(map=mapping or {}, ocr_pages=ocr_pages or [])
                db.execute(
                    "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)",
                    (doc, target.stat().st_size, adapter, "{}", "", "new", series, "{}"),
                )
                result.update(process(Context(root, db, doc, adapter, options), target, series))
            prior = db.execute(
                "SELECT received FROM origins WHERE batch=? AND source=? AND path=? AND document=?",
                (batch, source, relative, doc),
            ).fetchone()
            require(not prior or prior[0] == received, "Batch already has a different receipt date")
            action = db.execute(
                "INSERT OR IGNORE INTO origins VALUES (?,?,?,?,?)",
                (batch, received, source, relative, doc),
            )
            result["new_origin"] = bool(action.rowcount)
            if action.rowcount:
                log(
                    db,
                    "import",
                    dict(document=doc, source=source, batch=batch, state=result["state"]),
                )
        yield result


def refresh(root, db, document=None, mapping=None, ocr_pages=None):
    prefs = settings(db)
    if document:
        require(
            db.execute("SELECT 1 FROM documents WHERE id=?", (document,)).fetchone(),
            "Unknown document",
        )
    for row in db.execute(
        "SELECT * FROM documents WHERE (? IS NULL OR id=?) ORDER BY id", (document, document)
    ).fetchall():
        doc, adapter = row["id"], row["adapter"]
        options = json.loads(row["options"])
        if document and mapping is not None:
            options["map"] = mapping
        if document and ocr_pages is not None:
            options["ocr_pages"] = ocr_pages
        if not document and cache_key(adapter, options, prefs) == row["cache_key"]:
            continue
        path = original(root, doc)
        require(digest(path) == doc, "Original changed")
        db.execute("DELETE FROM records WHERE document=?", (doc,))
        result = process(
            Context(root, db, doc, adapter, options), path, row["series"], row["state"]
        )
        require(
            row["state"] != "active" or result["state"] == "active",
            "Reprocessing would remove active document",
        )
        log(db, "refresh", result)
        yield result


def select_snapshot(db, doc, action):
    row = db.execute("SELECT * FROM documents WHERE id=?", (doc,)).fetchone()
    require(row and row["state"] == "pending", "Select a pending device export")
    comparison = compare(db, doc, row["series"])
    if comparison != json.loads(row["coverage"]).get("comparison"):
        raise ValueError("Snapshot changed. Refresh this document and review comparison again.")
    if action == "replace":
        for old, transfer in comparison["exact_corrections"].items():
            db.execute(
                """INSERT INTO edits(record,changed,reason,prior,changes,verified,raw_hash)
                       SELECT ?,changed,reason,prior,changes,verified,raw_hash FROM edits
                       WHERE record=? ORDER BY seq""",
                (transfer["to"], old),
            )
        db.execute(
            "UPDATE documents SET state='archived' WHERE series=? AND state='active'",
            (row["series"],),
        )
    state = "archived" if action == "skip" else "active"
    db.execute("UPDATE documents SET state=? WHERE id=?", (state, doc))
    log(db, "snapshot", dict(document=doc, choice=action, comparison=comparison))
    return dict(
        document=doc,
        state=state,
        review_corrections=comparison["review_corrections"] if action == "replace" else [],
    )
