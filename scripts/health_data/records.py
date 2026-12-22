"""Read models, repeat policies and append-only correction overlays."""

import json

from .clinical import FIELDS, normalize
from .core import (
    METHOD,
    digest,
    encode,
    log,
    original,
    origins,
    period,
    require,
    settings,
    stamp,
    uid,
)
from .devices import check_device


def effective(db, row, prefs, edited=True):
    data = json.loads(row["body"])
    problems = json.loads(row["issues"])
    state = "unverified"
    if row["kind"] != "device" or edited:
        for edit in db.execute("SELECT * FROM edits WHERE record=? ORDER BY seq", (row["id"],)):
            if edit["raw_hash"] != uid(row["raw"]):
                problems.append("source fragment changed, review earlier correction")
                continue
            data.update(json.loads(edit["changes"]))
            state = "visually_verified" if edit["verified"] else "corrected"
        if row["kind"] in ("clinical", "event"):
            extra = [i for i in problems if i.startswith("source fragment")]
            data, problems = normalize(row["kind"], data, prefs)
            problems += extra
        elif row["kind"] == "device" and state != "unverified":
            source_zone = prefs["fitbit_zone"] if row["method"].startswith("fitbit") else ""
            problems = check_device(data, source_zone) + [
                p for p in problems if p.startswith("source fragment")
            ]
        elif state != "unverified" and data.get("text"):
            problems = [p for p in problems if p.startswith("source fragment")]
    return dict(
        id=row["id"],
        document=row["document"],
        locator=row["locator"],
        method=row["method"],
        kind=row["kind"],
        review=state,
        issues=problems,
        data=data,
    )


def correct(db, rid, changes, reason, verified=False):
    row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    require(row, "Select an existing record")
    allowed = {"text": {"text", "translation"}, "device": {"value", "unit", "start", "end"}}.get(
        row["kind"], FIELDS
    )
    require(
        isinstance(changes, dict)
        and set(changes) <= allowed
        and all(isinstance(v, str) for v in changes.values()),
        "Use source fields with string values",
    )
    require(
        (changes or verified) and reason.strip(),
        "Specify a correction or verification and its reason",
    )
    before = effective(db, row, settings(db))["data"]
    db.execute(
        "INSERT INTO edits(record,changed,reason,prior,changes,verified,raw_hash) VALUES (?,?,?,?,?,?,?)",
        (rid, stamp(), reason, encode(before), encode(changes), int(verified), uid(row["raw"])),
    )
    log(db, "correct", rid)
    return effective(db, row, settings(db))


def evidence(root, db, rid):
    row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    require(row, "Unknown record ID")
    out = effective(db, row, settings(db))
    doc = row["document"]
    path = original(root, doc)
    require(digest(path) == doc, "Original failed integrity check")
    return dict(
        out,
        raw=row["raw"],
        original=path.relative_to(root).as_posix(),
        origins=origins(db, doc),
        edits=[
            dict(r) for r in db.execute("SELECT * FROM edits WHERE record=? ORDER BY seq", (rid,))
        ],
    )


def repeat_key(d):
    if (
        not d["day"]
        or not d.get("result")
        or not d.get("test")
        or (d.get("sample_time") and not d.get("sample"))
    ):
        return None
    # Keep explicit times and unknown contexts separate. Do not equate translations.
    return tuple(d.get(k, "") for k in ("day", "test", "result", "unit", "specimen", "method")) + (
        d["dates"].get("sample", "")[10:],
    )


def rows(db, kinds=("clinical", "event", "text", "device"), doc=None, group_scope=None):
    prefs = settings(db)
    edited = {r[0] for r in db.execute("SELECT DISTINCT record FROM edits")}
    repeats = {}
    if "clinical" in kinds:
        for row in db.execute("""SELECT r.* FROM records r JOIN documents d ON r.document=d.id
                                WHERE state='active' AND kind='clinical' ORDER BY r.id"""):
            if group_scope and row["document"] not in group_scope:
                continue
            key = repeat_key(effective(db, row, prefs)["data"])
            if key:
                repeats.setdefault(key, []).append(row["id"])
    sql = (
        """SELECT r.* FROM records r JOIN documents d ON r.document=d.id
        WHERE state='active' AND kind IN ("""
        + ",".join("?" for _ in kinds)
        + """) AND (? IS NULL OR document=?)
        ORDER BY kind,document,locator"""
    )
    for row in db.execute(sql, (*kinds, doc, doc)):
        entry = effective(db, row, prefs, row["id"] in edited)
        d = entry["data"]
        if row["kind"] == "clinical":
            group = repeats.get(repeat_key(d), [])
            primary = entry["id"]
            if len(group) > 1:
                entry["possible_repeats"] = len(group)
                if prefs["repeats"] == "group":
                    primary = group[0]
                else:
                    entry["issues"].append("possible repeat")
            entry.update(primary=primary, analysis_primary=int(primary == entry["id"]))
        elif row["kind"] == "text":
            d.setdefault("text", row["raw"])
        yield entry


def search(db, query="", kind=None, doc=None, all_rows=False, review=False, limit=30):
    n = 0
    for entry in rows(db, [kind] if kind else ("clinical", "event", "text", "device"), doc):
        if not all_rows and not review and not entry.get("analysis_primary", 1):
            continue
        if review and not entry["issues"]:
            continue
        if query.casefold() not in encode(entry["data"]).casefold():
            continue
        if n >= limit:
            yield {"more": True}
            break
        yield entry
        n += 1


def timeline(db, test, start=None, end=None):
    """Chronological results without combining different methods or units."""
    period(start, end)
    points = []
    counts = {"undated": 0, "secondary": 0, "outside_period": 0}
    for row in rows(db, ["clinical"]):
        data = row["data"]
        if test.casefold() != data["test"].casefold():
            continue
        if not row["analysis_primary"]:
            counts["secondary"] += 1
        elif not data["day"]:
            counts["undated"] += 1
        elif (start and data["day"] < start) or (end and data["day"] > end):
            counts["outside_period"] += 1
        else:
            points.append(row)
    yield from sorted(points, key=lambda r: (r["data"]["dates"][r["data"]["basis"]], r["id"]))
    yield dict(test=test, start=start, end=end, shown=len(points), excluded=counts)


def documents(db, review=False):
    for row in db.execute("SELECT * FROM documents ORDER BY id"):
        report = json.loads(row["coverage"])
        if (
            review
            and row["state"] not in ("pending", "review")
            and not report.get("skipped")
            and not report.get("warnings")
        ):
            continue
        yield dict(
            document=row["id"],
            bytes=row["bytes"],
            adapter=row["adapter"],
            version=METHOD,
            state=row["state"],
            series=row["series"],
            coverage=report,
            origins=origins(db, row["id"]),
        )
    if review:
        for r in db.execute(
            "SELECT DISTINCT record FROM edits LEFT JOIN records ON record=records.id WHERE records.id IS NULL"
        ):
            yield dict(orphaned_correction=r[0])
