"""Read models, repeat policies and append-only correction overlays."""

import json
from itertools import groupby

from .clinical import FIELDS, normalize
from .core import (
    digest,
    encode,
    log,
    original,
    origins,
    period,
    require,
    require_screened,
    settings,
    stamp,
    uid,
)
from .devices import check_device


def live_edits(db, rid, limit=None):
    """Replay undo entries without changing evidence visible to previous releases."""
    active = []
    for edit in db.execute("SELECT * FROM edits WHERE record=? ORDER BY seq", (rid,)):
        if limit is not None and edit["seq"] > limit:
            break
        if json.loads(edit["changes"]).get("_undo"):
            require(active, "Invalid edit history")
            active.pop()
        else:
            active.append(edit)
    return active


def effective(db, row, prefs, edited=True, edit_limit=None):
    data = json.loads(row["body"])
    problems = json.loads(row["issues"])
    state = "unverified"
    if row["kind"] != "device" or edited:
        for edit in live_edits(db, row["id"], edit_limit):
            if edit["raw_hash"] != uid(row["raw"]):
                problems.append("source fragment changed, review earlier correction")
                continue
            changes = json.loads(edit["changes"])
            if "_review" in changes:
                continue
            for key in changes:
                data.get("date_sources", {}).pop(key, None)
            if "sample" in changes and "sample_time" in data.get("date_sources", {}):
                data["date_sources"].pop("sample_time")
                data.pop("sample_time", None)
            data.update(changes)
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
    require_screened(db)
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
    return append_edit(db, row, changes, reason, "correct", verified)


def append_edit(db, row, changes, reason, action, verified=False):
    require(reason.strip(), "Provide a reason for the decision")
    rid = row["id"]
    before = effective(db, row, settings(db))["data"]
    db.execute(
        "INSERT INTO edits(record,changed,reason,prior,changes,verified,raw_hash) VALUES (?,?,?,?,?,?,?)",
        (rid, stamp(), reason, encode(before), encode(changes), int(verified), uid(row["raw"])),
    )
    log(db, action, rid)
    return effective(db, row, settings(db))


def undo_edit(db, rid, reason):
    require_screened(db)
    row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    edits = live_edits(db, rid)
    require(row and edits, "No current edit to undo")
    return append_edit(db, row, {"_undo": edits[-1]["seq"]}, reason, "undo")


def issue_key(entry):
    return uid(entry["issues"], entry["data"], entry.get("possible_repeats"))


def acknowledge(db, rid, reason):
    require_screened(db)
    row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    require(row, "Choose an existing record")
    item = next((r for r in rows(db, [row["kind"]], row["document"]) if r["id"] == rid), None)
    require(
        item and item["issues"] and not item.get("acknowledged"), "Select an outstanding warning"
    )
    append_edit(db, row, {"_review": issue_key(item)}, reason, "acknowledge")
    return dict(id=rid, acknowledged=True, issues=item["issues"])


def evidence(root, db, rid, release_id=None):
    require_screened(db)
    row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    prefs = settings(db)
    limit = None
    if release_id:
        from .release import load

        _, manifest = load(root, release_id)
        versions = manifest.get("extractions", {})
        prefs.update(manifest.get("parse_settings", {}))
        limit = manifest.get("last_edit")
        if row:
            current = json.loads(
                db.execute(
                    "SELECT coverage FROM documents WHERE id=?", (row["document"],)
                ).fetchone()[0]
            )
            if versions.get(row["document"]) != current.get("content"):
                row = None
        if (
            not row
            and db.execute("SELECT 1 FROM sqlite_master WHERE name='past_records'").fetchone()
        ):
            row = next(
                (
                    r
                    for r in db.execute("SELECT * FROM past_records WHERE id=?", (rid,))
                    if versions.get(r["document"]) == r["extraction"]
                ),
                None,
            )
        require(row, "Evidence version unavailable for this release")
    require(row, "Unknown record ID")
    out = effective(db, row, prefs, edit_limit=limit)
    doc = row["document"]
    path = original(root, doc)
    require(digest(path) == doc, "Original failed integrity check")
    return dict(
        out,
        raw=row["raw"],
        original=path.relative_to(root).as_posix(),
        origins=origins(db, doc),
        edits=[
            dict(r)
            for r in db.execute("SELECT * FROM edits WHERE record=? ORDER BY seq", (rid,))
            if limit is None or r["seq"] <= limit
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


def rank_devices(db, prefs, edited):
    """Resolve revisions across the whole active source before filtering time or files."""
    db.execute("DROP TABLE IF EXISTS temp.device_decisions")
    db.execute("CREATE TEMP TABLE device_decisions(rid TEXT PRIMARY KEY, decision TEXT)")
    items = db.execute("""SELECT r.*,json_extract(body,'$.source_id') src,
                    json_extract(body,'$.identity') ident
                    FROM records r JOIN documents d ON d.id=r.document
                    WHERE state='active' AND kind='device' AND json_extract(body,'$.identity')<>''
                    ORDER BY src,ident,r.id""")
    for _, group in groupby(items, lambda row: (row["src"], row["ident"])):
        members = []
        for row in group:
            d = effective(db, row, prefs, row["id"] in edited)["data"]
            revision = d["revision"]
            order = (
                int(revision)
                if revision.isascii() and revision.isdecimal() and len(revision) <= 18
                else None
            )
            sign = tuple(
                d.get(k)
                for k in ("metric", "type", "value", "unit", "instant", "finish", "date_only")
            )
            members.append((row["id"], order, sign))
        if len(members) < 2:
            continue
        comparable = all(item[1] is not None for item in members)
        latest = max(item[1] for item in members) if comparable else None
        current = {sign for _, order, sign in members if not comparable or order == latest}
        for rid, order, sign in members:
            if comparable and order < latest:
                decision = "superseded"
            elif len(current) > 1:
                decision = "ambiguous revision"
            else:
                continue
            db.execute("INSERT INTO device_decisions VALUES (?,?)", (rid, decision))


def rows(db, kinds=("clinical", "event", "text", "device"), doc=None, group_scope=None):
    require_screened(db)
    prefs = settings(db)
    edited = {r[0] for r in db.execute("SELECT DISTINCT record FROM edits")}
    repeats = {}
    if "device" in kinds:
        rank_devices(db, prefs, edited)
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
        elif row["kind"] == "device" and d.get("identity"):
            decision = db.execute(
                "SELECT decision FROM device_decisions WHERE rid=?", (entry["id"],)
            ).fetchone()
            if decision:
                entry["issues"].append(decision[0])
                entry["analysis_primary"] = 0
        if entry["issues"] and row["id"] in edited:
            edits = live_edits(db, row["id"])
            if edits and json.loads(edits[-1]["changes"]).get("_review") == issue_key(entry):
                entry["acknowledged"] = True
        yield entry


def search(db, query="", kind=None, doc=None, all_rows=False, review=False, limit=30):
    n = 0

    def matches():
        yield from rows(db, [kind] if kind else ("clinical", "event", "text", "device"), doc)
        prefs = settings(db)
        for row in db.execute(
            """SELECT r.* FROM records r JOIN documents d ON d.id=r.document
                    WHERE d.state='version' AND (? IS NULL OR r.document=?)
                    AND (? IS NULL OR r.kind=?) ORDER BY document,locator""",
            (doc, doc, kind, kind),
        ):
            entry = effective(db, row, prefs)
            if row["kind"] == "text":
                entry["data"].setdefault("text", row["raw"])
            entry["issues"].append("changed document awaiting version decision")
            entry.update(state="version", analysis_primary=0)
            yield entry

    for entry in matches():
        if (
            entry.get("state") != "version"
            and not all_rows
            and not review
            and not entry.get("analysis_primary", 1)
        ):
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
            and row["state"] not in ("pending", "review", "version")
            and not report.get("skipped")
            and not report.get("warnings")
        ):
            continue
        yield dict(
            document=row["id"],
            bytes=row["bytes"],
            adapter=row["adapter"],
            version=report.get("parser", "legacy"),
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
