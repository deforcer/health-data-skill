"""Concise intake reports and opt-in, paged access to review evidence."""

import csv
import json
import re
from collections import Counter
from itertools import islice

from . import records, summary
from .core import digest, original, require, require_screened, settings
from .identity import owner_label


def report(results, source, batch):
    """Count new material once even when a batch includes exact copies."""
    files = copies = origins = skipped = warnings = 0
    active, held, states = Counter(), Counter(), Counter()
    periods = {}
    for item in results:
        files += 1
        origins += item["new_origin"]
        if item.get("cached"):
            copies += 1
            continue
        states[item["state"]] += 1
        data = item["coverage"]
        (active if item["state"] == "active" else held).update(data["records"])
        warnings += sum(data.get("warnings", {}).values())
        skipped += sum(data.get("skipped", {}).values())
        if item["state"] != "active":
            continue
        for key, span in data.get("periods", {}).items():
            total = periods.setdefault(key, dict(first=span["first"], last=span["last"], count=0))
            total["first"] = min(total["first"], span["first"])
            total["last"] = max(total["last"], span["last"])
            total["count"] += span["count"]
    return dict(
        source=source,
        batch=batch,
        files=files,
        new_documents=files - copies,
        copies=copies,
        new_origins=origins,
        states=dict(states),
        added=dict(active),
        held=dict(held),
        periods=periods,
        skipped=skipped,
        warnings=warnings,
        review_documents=sum(states.values()) - states["active"],
        next="queue",
        local="RESUME.md",
    )


def snippet(value):
    """Keep terminal control characters and long untrusted input out of prompts."""
    text = "".join(c if c.isprintable() else " " for c in value[:240])
    return text.strip() + ("…" if len(value) > 240 else "")


def changes(db, doc, previous, snippets):
    # A changed row number does not prove the two measurements are equivalent.
    pairs = db.execute(
        """SELECT a.kind,a.locator,b.id prior,a.id candidate
          FROM records a LEFT JOIN records b ON b.document=? AND b.locator=a.locator AND b.kind=a.kind
          WHERE a.document=? AND (b.id IS NULL OR a.body<>b.body OR a.raw<>b.raw
            OR EXISTS(SELECT 1 FROM edits WHERE record IN (a.id,b.id)))
          UNION ALL
          SELECT b.kind,b.locator,b.id,NULL FROM records b WHERE b.document=? AND NOT EXISTS
              (SELECT 1 FROM records a WHERE a.document=? AND a.kind=b.kind AND a.locator=b.locator)
          ORDER BY 1,2""",
        (previous, doc, previous, doc),
    )
    samples = []
    counts = Counter()
    prefs = settings(db)
    for kind, locator, old, new in pairs:
        sample = dict(kind=kind, locator=locator, prior=old, candidate=new)
        if not (old and new):
            counts["added" if new else "removed"] += 1
        else:
            pair = db.execute("SELECT * FROM records WHERE id IN (?,?)", (old, new))
            data = {
                r["id"]: records.effective(db, r, prefs)["data"] or {"text": r["raw"]} for r in pair
            }
            left, right = data[old], data[new]
            fields = [k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k)]
            if not fields:
                continue
            counts["changed"] += 1
            sample["fields"] = fields
            if snippets and len(samples) < 3:
                sample["changes"] = {
                    k: [snippet(str(left.get(k, ""))), snippet(str(right.get(k, "")))]
                    for k in fields
                    if k not in ("dates", "numeric", "operator", "day", "basis")
                }
        if len(samples) < 3:
            samples.append(sample)
    return dict(document=previous, counts=dict(counts), examples=samples)


def owner_header(root, key, message):
    match = re.match(r"Review owner column (\d+)\.", message)
    if not match:
        return None
    path = original(root, key)
    require(digest(path) == key, "Original failed integrity check")
    with path.open(encoding="utf-8-sig", newline="") as f:
        first = f.readline(100000)
        delimiter = max(("\t", ";", ",", "|"), key=first.count)
        f.seek(0)
        columns = next(csv.reader(f, delimiter=delimiter, strict=True), [])
    index = int(match[1]) - 1
    if 0 <= index < len(columns) and owner_label(columns[index]) == "uncertain":
        return snippet(columns[index])


def items(db, doc, snippets, root):
    require_screened(db)
    for row in db.execute(
        """SELECT * FROM documents WHERE state IN ('pending','review','version','active')
            AND (? IS NULL OR id=?) ORDER BY state='active',id""",
        (doc, doc),
    ):
        key, state = row["id"], row["state"]
        coverage = json.loads(row["coverage"])
        item = dict(document=key, state=state, kind="document", adapter=row["adapter"])
        if state == "version":
            from .intake import predecessors

            previous = predecessors(db, key)
            actions = ["replace", "separate", "skip"] if previous else ["separate", "skip"]
            if previous != coverage["previous"]:
                actions = ["refresh", "separate", "skip"]
            item.update(
                issues=["same name and source, changed content"],
                actions=actions,
                compare=[changes(db, key, old, snippets) for old in previous],
            )
        elif state == "pending":
            c = coverage["comparison"]
            item.update(
                issues=["compare full exports"],
                actions=["replace", "combine", "skip"],
                previous=c["previous"],
                absent_or_changed=c["absent_or_changed"],
                revised=c["revised"],
                metrics=c["metrics"],
                review_corrections=c["review_corrections"],
            )
        elif state == "review" or coverage.get("skipped"):
            item.update(
                issues=[coverage["error"]] if coverage.get("error") else list(coverage["skipped"]),
                skipped=sum(coverage["skipped"].values()),
                actions=["inspect original", "refresh"],
            )
            if root and snippets and row["adapter"] == "csv" and coverage.get("error"):
                label = owner_header(root, key, coverage["error"])
                if label:
                    item.update(
                        owner_header=label, locator="row:1", actions=["refresh --column person"]
                    )
        else:
            continue
        yield item
    for entry in records.rows(db, doc=doc):
        if not entry["issues"] or entry.get("acknowledged") or entry["issues"] == ["superseded"]:
            continue
        item = {
            k: entry[k] for k in ("document", "locator", "kind", "id", "method", "issues", "review")
        }
        item["actions"] = ["evidence", "correct", "acknowledge"]
        if "possible repeat" in entry["issues"]:
            item["actions"].append("configure repeats")
        if entry["kind"] == "text":
            item["actions"].append("refresh")
        if entry["review"] != "unverified":
            item["actions"].append("undo")
        if snippets:
            raw = db.execute(
                "SELECT substr(raw,1,241) FROM records WHERE id=?", (entry["id"],)
            ).fetchone()[0]
            item["fragment"] = snippet(raw)
            if entry["data"].get("date_sources"):
                item["date_sources"] = entry["data"]["date_sources"]
        yield item
    if not doc and db.execute("SELECT 1 FROM records WHERE kind='device' LIMIT 1").fetchone():
        for result in summary.aggregate(db):
            if result.get("issues"):
                yield {
                    k: result[k]
                    for k in ("metric", "bucket", "sources", "issues", "selection", "n")
                } | dict(kind="summary", actions=["summary --trace", "summary --source-id"])


def queue(db, doc=None, snippets=False, limit=10, offset=0, root=None):
    require(
        0 < limit <= 100 and 0 <= offset <= 1_000_000_000,
        "Use a page size from 1 to 100 and a nonnegative offset",
    )
    page = list(islice(items(db, doc, snippets, root), offset, offset + limit + 1))
    return dict(items=page[:limit], next_offset=offset + limit if len(page) > limit else None)
