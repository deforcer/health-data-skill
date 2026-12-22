"""Local releases with per-target budgets and an explicit, independent upload baseline."""

import csv
import hashlib
import io
import json
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import VERSION
from .core import (
    METHOD,
    ROOT,
    digest,
    encode,
    local,
    log,
    original,
    period,
    require,
    require_screened,
    settings,
    uid,
    zone,
)
from .documents import pages, raster_pdf
from .identity import owner_label
from .records import rows
from .summary import aggregate, within

PROFILES = json.loads((ROOT / "references" / "profiles.json").read_text(encoding="utf-8"))
ENGLISH = json.loads((ROOT / "references" / "wording.json").read_text(encoding="utf-8"))
KEYS = {"files", "batch", "file_bytes", "csv_bytes", "total_bytes", "tokens", "pages", "formats"}
COMMON = ["id", "document", "locator", "method", "review", "issues"]
COLUMNS = {
    "clinical": COMMON
    + [
        "day",
        "basis",
        "test",
        "result",
        "unit",
        "operator",
        "numeric",
        "range",
        "specimen",
        "test_method",
        "flag",
        "comment",
        "sample",
        "sample_time",
        "study",
        "visit",
        "report",
        "date",
        "dates",
        "translation",
        "primary",
        "analysis_primary",
        "possible_repeats",
    ],
    "event": COMMON
    + [
        "day",
        "basis",
        "event",
        "scope",
        "assertion",
        "comment",
        "sample",
        "study",
        "visit",
        "report",
        "date",
        "dates",
        "translation",
    ],
    "device": COMMON
    + [
        "metric",
        "type",
        "value",
        "unit",
        "start",
        "end",
        "offset",
        "end_offset",
        "source_id",
        "revision",
    ],
    "text": COMMON + ["text", "translation"],
    "summary": [
        "bucket",
        "metric",
        "value",
        "unit",
        "rule",
        "min",
        "max",
        "sources",
        "n",
        "duplicates",
        "issues",
        "timezone",
        "version",
        "selection",
    ],
}


def profile(provider, plan, overrides, occupied, reserve):
    base = PROFILES["profiles"][provider]
    limits = dict(base["limits"])
    if provider == "chatgpt":
        require(plan in base["plans"], "Choose a supported ChatGPT plan starting at Go")
        limits["files"] = base["plans"][plan]
    require(isinstance(overrides, dict) and set(overrides) <= KEYS, "Unknown limit")
    for k, v in overrides.items():
        if k == "formats":
            require(
                isinstance(v, list)
                and v
                and all(isinstance(item, str) for item in v)
                and set(v) <= set(limits.get(k, ["txt", "csv", "pdf", "md"])),
                "Unsupported formats",
            )
            require(set(v) & {"txt", "csv", "md"}, "Include TXT, Markdown or CSV for the index")
        else:
            require(
                type(v) == int and 0 < v <= limits.get(k, v),
                "Limits must be positive and can only tighten published limits",
            )
        limits[k] = v
    require(occupied >= 0 and reserve >= 0, "Occupied and reserved slots cannot be negative")
    free = limits["files"] - occupied - reserve if "files" in limits else None
    if free is not None:
        require(free > 0, "No capacity for index. Change selection, project or reserve.")
    return dict(
        provider=provider,
        plan=plan,
        version=PROFILES["version"],
        checked=PROFILES["checked"],
        limits=limits,
        unknown=sorted(KEYS - limits.keys()),
        sources=base["sources"],
        notes=base["notes"],
        occupied=occupied,
        reserve=reserve,
        available=free,
    )


def csv_line(values):
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\r\n").writerow(values)
    return out.getvalue().encode()


PRIVATE = re.compile(
    r"(?i)(?:[\w.+-]+@[\w.-]+\.[a-z]+|(?:[a-z]:[\\/]|/(?:users|home|var|private|tmp|mnt|volumes)/)[^\n\t]*|"
    r"[\w.-]+\.(?:pdf|csv|tsv|jpe?g|png|txt|xml|zip|json|docx?)\b|"
    r"(?:patient(?:[ _-]?id| name)?|person|subject|фио|пациент)\s*[:=]\s*[^\r\n]+)"
)


def value(v):
    if not isinstance(v, str):
        return encode(v)
    if ":" in v or "=" in v:
        for match in re.finditer(r"(?m)^([^:=;\r\n|]{1,128})[:=][^\r\n]*", v):
            if owner_label(match.group(1)):
                v = v.replace(match.group(0), "[redacted]")
    return PRIVATE.sub("[redacted]", v).replace("\x00", "")


def spreadsheet(v):
    if v.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(
        r"[+-]?\d+([.,]\d+)?([Ee][+-]?\d+)?", v
    ):
        return "'" + v
    return v


def flatten(entry):
    data = dict(entry["data"])
    if "method" in data:
        data["test_method"] = data.pop("method")
    return {**data, **{k: v for k, v in entry.items() if k != "data"}}


def count_input(usage, doc, day, issues, n=1, locator=""):
    info = usage.setdefault(doc, dict(rows=0, flagged=0, pages={}, first=None, last=None))
    info["rows"] += n
    if issues:
        info["flagged"] += n
    page = re.match(r"page:(\d+)", locator)
    if page:
        info["pages"][int(page[1])] = True
    if day:
        info["first"] = min(info["first"] or day, day)
        info["last"] = max(info["last"] or day, day)


def selected(db, kind, start, end, excluded, documents, report, source, traces, usage):
    if kind == "summary":
        for rec in aggregate(db, start, end, source=source, trace=True):
            if "coverage" in rec:
                report.update(rec)
            else:
                ids = rec.pop("input_ids")
                for doc, n in db.execute(
                    """SELECT document,count(*) FROM records
                          WHERE id IN (SELECT value FROM json_each(?)) GROUP BY document""",
                    (encode(ids),),
                ):
                    count_input(usage, doc, rec["bucket"], rec["issues"], n)
                traces.write(encode(dict(selection=rec["selection"], input_ids=ids)) + "\n")
                yield rec
        return
    tz = zone(settings(db)["timezone"])
    for row in rows(db, [kind], group_scope=documents):
        d = row["data"]
        if kind == "text" and not d.get("text", "").strip():
            excluded["text_unreadable"] += 1
            continue
        if kind == "device" and not row.get("analysis_primary", 1):
            excluded[
                "device_superseded"
                if "superseded" in row["issues"]
                else "device_conflicting_revision"
            ] += 1
            continue
        if documents and row["document"] not in documents:
            excluded[kind + "_other_documents"] += 1
            continue
        if source and kind == "device" and d["source_id"] != source:
            excluded["device_other_sources"] += 1
            continue
        day = d.get("day") or d.get("date_only")
        if kind == "device" and d.get("instant"):
            day = datetime.fromisoformat(d["instant"]).astimezone(tz).date().isoformat()
        if (start or end) and not within(day, start, end):
            excluded[kind + ("_outside_period" if day else "_undated")] += 1
            continue
        count_input(usage, row["document"], day, row["issues"], locator=row["locator"])
        yield flatten(row)


def size_limit(limits, fmt):
    caps = [limits.get("file_bytes", 512000000)]
    if fmt == "csv":
        caps.append(limits.get("csv_bytes", caps[0]))
    if fmt in ("txt", "md") or (
        fmt == "csv" and limits.get("tokens") and not limits.get("spreadsheet_exempt")
    ):
        caps.append(limits.get("tokens", caps[0]))
    return min(caps)


def wording_for(db, language, wording):
    if wording is None:
        result = db.execute(
            "SELECT detail FROM history WHERE operation='wording' AND json_extract(detail,'$.language')=? ORDER BY seq DESC LIMIT 1",
            (language,),
        ).fetchone()
        if result:
            return json.loads(result[0])
        if language.lower().split("-")[0] == "ru":
            return json.loads((ROOT / "references" / "wording.ru.json").read_text(encoding="utf-8"))
        return ENGLISH
    require(
        set(wording) == set(ENGLISH) and wording["language"] == language,
        "Use a complete wording template in the report language",
    )
    require(
        isinstance(wording["index"], list) and len(wording["index"]) == len(ENGLISH["index"]),
        "Translate each index line",
    )
    items = [*wording["index"], *(v for k, v in wording.items() if k != "index")]
    require(
        all(
            isinstance(x, str)
            and x.strip()
            and len(x) <= 3000
            and not re.search(r"[\n\r]", x)
            and value(x) == x
            and spreadsheet(x) == x
            for x in items
        ),
        "Use plain single-line translations without identifiers",
    )
    log(db, "wording", wording)
    return wording


class Package:
    def __init__(self, path, profile, wording):
        self.path = path
        self.limits = dict(profile["limits"], spreadsheet_exempt=profile["provider"] == "chatgpt")
        self.formats = self.limits.get("formats", ["txt", "csv", "pdf"])
        self.index_format = next(f for f in ("txt", "md", "csv") if f in self.formats)
        self.files = {}
        self.wording = wording

    def put(self, name, data, count, kind):
        fmt = name.rsplit(".", 1)[-1]
        cap = size_limit(self.limits, fmt)
        require(
            len(data) <= cap,
            f"{name} requires {len(data)} bytes or conservative text tokens, capacity {cap}. Choose another profile or narrower selection.",
        )
        destination = self.path / name
        expected = hashlib.sha256(data).hexdigest()
        destination.write_bytes(data)
        require(digest(destination) == expected, "Output verification failed")
        if fmt == "pdf":
            require(pages(destination) == count, "Invalid PDF page count")
        elif fmt == "csv":
            with destination.open(encoding="utf-8", newline="") as src:
                reader = csv.reader(src, strict=True)
                header = next(reader)
                seen = 0
                for row in reader:
                    require(len(row) == len(header), "Inconsistent CSV width")
                    seen += 1
                require(seen == count, "CSV record count mismatch")
        else:
            lines = destination.read_text(encoding="utf-8").split("\n")
            require(len(lines) - 1 == count and not lines[-1], "Text count mismatch")
            if kind != "index":
                for line in lines[:-1]:
                    json.loads(line)
        self.files[name] = dict(
            bytes=len(data),
            sha256=expected,
            rows_or_pages=count,
            kind=kind,
            token_estimate_upper_bytes=None if fmt == "pdf" else len(data),
        )

    def reuse(self, category, signature, previous):
        if not previous or previous[1].get("keys", {}).get(category) != signature:
            return False
        folder, manifest = previous
        for name, info in manifest["files"].items():
            if info["kind"] == category:
                shutil.copyfile(local(folder, "upload", name), self.path / name)
                require(
                    digest(self.path / name) == info["sha256"], "Cached file verification failed"
                )
                self.files[name] = info
        return True

    def table(self, kind, records):
        fmt = "csv" if kind != "text" and "csv" in self.formats else self.index_format
        cap = size_limit(self.limits, fmt)
        # Bound working memory even if a destination has no stated limit.
        target = min(cap, 8 * 1024**2)
        cols = COLUMNS[kind]
        header = csv_line(cols) if fmt == "csv" else b""
        buffer = bytearray(header)
        n = 0
        part = 1
        for record in records:
            clean = {k: value(record[k]) for k in cols if k in record}
            masked = [k for k, v in clean.items() if isinstance(record[k], str) and v != record[k]]
            require(
                not set(masked)
                & {"test", "result", "unit", "range", "numeric", "value", "start", "end"},
                "A measurement contains private patterns. Review before sharing.",
            )
            if masked:
                clean["issues"] = encode(
                    [*record.get("issues", []), "redactions in " + ", ".join(masked)]
                )
            if fmt == "csv":
                line = csv_line([spreadsheet(clean.get(k, "")) for k in cols])
            else:
                line = (encode(clean) + "\n").encode()
            if n and len(buffer) + len(line) > target:
                self.put(f"{kind}-{part:03d}.{fmt}", buffer, n, kind)
                part += 1
                n = 0
                buffer = bytearray(header)
            require(
                len(line) + len(header) <= cap,
                f"One {kind} record exceeds {cap} bytes or text budget. Increase capacity or exclude that category explicitly.",
            )
            buffer.extend(line)
            n += 1
        if n:
            self.put(f"{kind}-{part:03d}.{fmt}", buffer, n, kind)

    def attach(self, path, doc):
        require("pdf" in self.formats, "PDF not enabled for this destination")
        total = pages(path)
        step = min(10, self.limits.get("pages", 10))
        first = 1
        while first <= total:
            last = min(total, first + step - 1)
            while True:
                data = raster_pdf(path, first, last)
                if len(data) <= size_limit(self.limits, "pdf") or first == last:
                    break
                last = (last + first) // 2
            self.put(f"pages-{uid(doc)}-{first:05d}-{last:05d}.pdf", data, last - first + 1, "pdf")
            first = last + 1

    def index(self, params):
        require(
            self.files, "No matching records. Check dates, selection, time zone and review queue."
        )
        labels = self.wording
        lines = [*labels["index"], labels["selection"] + " " + encode(params)]
        for name, f in sorted(self.files.items()):
            lines.append(f"{name} | {f['rows_or_pages']} {labels['count']}")
        fmt = self.index_format
        if fmt == "csv":
            data = csv_line(["instructions"]) + b"".join(csv_line([line]) for line in lines)
        else:
            data = ("\n".join(lines) + "\n").encode()
        self.put("00-index." + fmt, data, len(lines), "index")


def scope_target(root, db, provider, target):
    """Separate RC1 pointers by the service stored in each local manifest."""
    old = db.execute("SELECT * FROM targets WHERE name=?", (target,)).fetchone()
    if old:
        for field in ("current", "confirmed"):
            if old[field]:
                _, manifest = load(root, old[field])
                key = manifest["profile"]["provider"] + ":" + target
                db.execute(
                    f"""INSERT INTO targets(name,{field}) VALUES (?,?)
                     ON CONFLICT(name) DO UPDATE SET {field}=coalesce(targets.{field},excluded.{field})""",
                    (key, old[field]),
                )
        db.execute("DELETE FROM targets WHERE name=?", (target,))
    return provider + ":" + target


def previous(root, db, target, field="confirmed"):
    row = db.execute("SELECT * FROM targets WHERE name=?", (target,)).fetchone()
    if not row or not row[field]:
        return None
    return load(root, row[field])


def load(root, release):
    folder = local(root, "releases", release, directory=True)
    data = json.loads(local(folder, "manifest.json").read_text(encoding="utf-8"))
    require(uid(data) == release, "Release manifest changed")
    if data.get("trace_hash"):
        require(digest(local(folder, "trace.jsonl")) == data["trace_hash"], "Trace file changed")
    upload = local(folder, "upload", directory=True)
    require(
        set(data["files"]) == {p.name for p in upload.iterdir()},
        "Unexpected or missing upload file",
    )
    for name, info in data["files"].items():
        require(digest(local(upload, name)) == info["sha256"], "Release content changed")
    return folder, data


def trace(root, release, selection):
    folder, manifest = load(root, release)
    require(manifest.get("trace_hash"), "Release has no summary trace")
    with local(folder, "trace.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if record["selection"] == selection:
                require(uid(sorted(record["input_ids"])) == selection, "Trace verification failed")
                return record
    raise ValueError("Selection not in this release")


def category_key(db, kind, prefs, config, selection, documents):
    raw_kind = "device" if kind == "summary" else kind
    inputs = []
    for row in db.execute(
        "SELECT id,cache_key,coverage FROM documents WHERE state='active' ORDER BY id"
    ):
        cov = json.loads(row["coverage"])
        if cov["records"].get(raw_kind):
            inputs.append((row["id"], row["cache_key"], cov["content"]))
    last_edit = db.execute(
        """SELECT max(seq) FROM edits JOIN records ON record=records.id WHERE kind=?""", (raw_kind,)
    ).fetchone()[0]
    relevant = {
        "clinical": ["order", "decimal", "repeats"],
        "event": ["order"],
        "text": [],
        "device": ["timezone"],
        "summary": ["timezone"],
    }
    limits = {
        k: v
        for k, v in config["limits"].items()
        if k in ("formats", "tokens", "file_bytes", "csv_bytes")
    }
    return uid(
        VERSION,
        kind,
        inputs,
        last_edit,
        config["provider"],
        limits,
        selection["start"],
        selection["end"],
        documents,
        selection["source"] if raw_kind == "device" else None,
        {k: prefs[k] for k in relevant[kind]},
    )


def diff(new, base):
    files = new["files"]
    profile = new["profile"]
    old = base[1]["files"] if base else {}
    added = sorted(files.keys() - old.keys())
    removed = sorted(old.keys() - files.keys())
    common = files.keys() & old.keys()
    replaced = sorted(k for k in common if files[k]["sha256"] != old[k]["sha256"])
    unchanged = sorted(common - set(replaced))
    change = added + replaced
    batch = profile["limits"].get("batch", len(change) or 1)
    peak = len(old) + len(change)
    peak_bytes = (
        sum(info["bytes"] for info in old.values())
        + sum(files[k]["bytes"] for k in change)
        + new["occupied_bytes"]
    )
    over = peak > (
        profile["available"] if profile["available"] is not None else peak
    ) or peak_bytes > profile["limits"].get("total_bytes", peak_bytes)
    return dict(
        add=added,
        replace=replaced,
        obsolete=removed,
        unchanged=unchanged,
        batches=[change[i : i + batch] for i in range(0, len(change), batch)],
        peak_files=peak,
        peak_bytes=peak_bytes,
        remove_before_upload=over,
    )


def confirm(root, db, target, release):
    _, manifest = load(root, release)
    require(manifest["destination"] == target, "Wrong destination")
    key = scope_target(root, db, manifest["profile"]["provider"], target)
    require(
        db.execute("SELECT 1 FROM targets WHERE name=?", (key,)).fetchone(),
        "Unknown destination",
    )
    db.execute("UPDATE targets SET confirmed=? WHERE name=?", (release, key))
    log(db, "user-confirmed", dict(destination=key, release=release))
    return dict(destination=target, confirmed=release)


def preview(root, db, *args, **kwargs):
    """Validate the actual bytes but discard translated wording and legacy pointer migration too."""
    db.execute("SAVEPOINT preview")
    try:
        return build(root, db, *args, **kwargs, propose=True)
    finally:
        db.execute("ROLLBACK TO preview")
        db.execute("RELEASE preview")


def build(
    root,
    db,
    target,
    provider,
    plan,
    include,
    limits=None,
    occupied=0,
    reserve=0,
    occupied_bytes=0,
    start=None,
    end=None,
    documents=None,
    attachments=None,
    source=None,
    wording=None,
    *,
    propose=False,
    expected=None,
):
    period(start, end)
    require_screened(db)
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", target), "Use a short lowercase destination alias"
    )
    require(occupied_bytes >= 0, "Occupied bytes must be nonnegative")
    config = profile(provider, plan, limits or {}, occupied, reserve)
    cats = sorted(set(include))
    documents = sorted(set(documents or []))
    attachments = sorted(set(attachments or []))
    if attachments and not documents:
        documents = list(attachments)
    require(
        not source or re.fullmatch("[a-f0-9]{24}", source),
        "Choose a source ID from a device record",
    )
    require(
        not documents or "summary" not in cats,
        "Summaries use all active device documents. Filter by source instead.",
    )
    require(
        not attachments or (not start and not end and "text" in cats),
        "Attachments include all pages. Export separately with text and no date filter.",
    )
    require(
        not documents or set(attachments) <= set(documents),
        "Attachments must belong to selected documents",
    )
    for doc in set(documents + attachments):
        row = db.execute("SELECT * FROM documents WHERE id=? AND state='active'", (doc,)).fetchone()
        require(row, "Select active documents")
        if doc in attachments:
            require(
                row["adapter"] == "pdf" and not json.loads(row["coverage"])["skipped"],
                "Choose an in-scope single-person PDF without skipped pages",
            )
    target_key = scope_target(root, db, provider, target)
    base = previous(root, db, target_key)
    current = previous(root, db, target_key, "current")
    prefs = settings(db)
    review = Counter()
    extractions = {}
    for row in db.execute("SELECT id,state,coverage FROM documents"):
        if documents and row["id"] not in documents:
            continue
        if row["state"] != "active":
            review[row["state"] + "_documents"] += 1
            continue
        report = json.loads(row["coverage"])
        if any(report["records"].get("device" if kind == "summary" else kind) for kind in cats):
            extractions[row["id"]] = report["content"]
            require(
                digest(original(root, row["id"])) == row["id"],
                "Source integrity check failed. Earlier release preserved.",
            )
            review["source_skips"] += sum(report.get("skipped", {}).values())
            review["extraction_warnings"] += sum(report.get("warnings", {}).values())
    selection = dict(
        categories=cats,
        start=start,
        end=end,
        timezone=prefs["timezone"],
        source=source,
        report_language=prefs["report"],
        repeats=prefs["repeats"],
        document_filter=[uid(d) for d in documents],
        attachments={uid(d): d for d in attachments},
    )
    releases = local(root, "releases", directory=True)
    with tempfile.TemporaryDirectory(dir=releases) as tmp:
        stage = Path(tmp) / "candidate"
        upload = stage / "upload"
        upload.mkdir(parents=True)
        package = Package(upload, config, wording_for(db, prefs["report"], wording))
        excluded = Counter()
        coverage = {}
        keys = {}
        usage = {kind: {} for kind in cats}
        for kind in cats:
            keys[kind] = category_key(db, kind, prefs, config, selection, documents)
            if package.reuse(kind, keys[kind], current):
                usage[kind] = current[1]["usage"][kind]
                excluded.update(
                    {k: v for k, v in current[1]["excluded"].items() if k.startswith(kind + "_")}
                )
                if kind == "summary":
                    coverage = current[1]["coverage"]
                    shutil.copyfile(local(current[0], "trace.jsonl"), stage / "trace.jsonl")
                continue
            if kind == "summary":
                with (stage / "trace.jsonl").open("w", encoding="utf-8", newline="\n") as traces:
                    package.table(
                        kind,
                        selected(
                            db,
                            kind,
                            start,
                            end,
                            excluded,
                            documents,
                            coverage,
                            source,
                            traces,
                            usage[kind],
                        ),
                    )
            else:
                package.table(
                    kind,
                    selected(
                        db,
                        kind,
                        start,
                        end,
                        excluded,
                        documents,
                        coverage,
                        source,
                        None,
                        usage[kind],
                    ),
                )
            for info in usage[kind].values():
                info["pages"] = sorted(info["pages"])
        trace_hash = digest(stage / "trace.jsonl") if "summary" in cats else None
        if attachments:
            keys["pdf"] = uid(METHOD, attachments, config["limits"])
        reuse_pdf = bool(attachments and package.reuse("pdf", keys["pdf"], current))
        for doc in attachments:
            path = original(root, doc)
            require(digest(path) == doc, "PDF integrity check failed")
            if not reuse_pdf:
                package.attach(path, doc)
            usage.setdefault("pdf", {})[doc] = dict(first_page=1, last_page=pages(path))
        package.index(selection)
        n = len(package.files)
        total = sum(v["bytes"] for v in package.files.values())
        capacity = config["available"]
        require(
            capacity is None or n <= capacity,
            f"Needs {n} files, capacity {capacity} including index. Narrow period, select fewer categories or change destination.",
        )
        require(
            total + occupied_bytes <= config["limits"].get("total_bytes", total + occupied_bytes),
            f"Needs {total + occupied_bytes} bytes including occupied space. Narrow selection or increase total capacity.",
        )
        manifest = dict(
            version=VERSION,
            usage=usage,
            destination=target,
            profile=config,
            selection=selection,
            files=package.files,
            excluded=dict(excluded),
            keys=keys,
            trace_hash=trace_hash,
            review=dict(review),
            coverage=coverage,
            extractions=extractions,
            parse_settings={k: prefs[k] for k in ("order", "decimal", "fitbit_zone")},
            last_edit=db.execute("SELECT coalesce(max(seq),0) FROM edits").fetchone()[0],
            total_bytes=total,
            occupied_bytes=occupied_bytes,
            method=METHOD,
            baseline=base[0].name if base else None,
        )
        changes = diff(manifest, base)
        manifest["changes"] = changes
        manifest["wording"] = uid(package.wording)
        manifest["instructions_language"] = package.wording["language"]
        release = uid(manifest)
        if propose:
            warnings = ["Dates, health facts and document fingerprints can identify a person."]
            if "text" in cats:
                warnings.append("Free text may contain names or contact details.")
            if attachments:
                warnings.append(
                    "Attachments include every visible page, including printed identifiers."
                )
            if (
                any(review.values())
                or excluded
                or any(v.get("flagged") for c in usage.values() for v in c.values())
            ):
                warnings.append("Check exclusions, flagged rows and document coverage.")
            if changes["remove_before_upload"]:
                warnings.append("Replacement temporarily exceeds capacity.")
            return dict(
                preview=release,
                destination=target,
                profile=config,
                selection=selection,
                usage=usage,
                files=n,
                bytes=total,
                contents=package.files,
                excluded=dict(excluded),
                review=dict(review),
                coverage=coverage,
                capacity=capacity,
                changes=changes,
                baseline=manifest["baseline"],
                warnings=warnings,
                instructions_language=manifest["instructions_language"],
                uploaded=False,
                sensitive=True,
            )
        require(
            expected is None or expected == release,
            "Selection, evidence or destination changed. Preview again before exporting.",
        )
        (stage / "manifest.json").write_text(encode(manifest) + "\n", encoding="utf-8")
        (stage / "INSTRUCTIONS.txt").write_text(
            package.wording["instructions"] + "\n" + json.dumps(changes, indent=2) + "\n",
            encoding="utf-8",
        )
        final = local(root, "releases", release, directory=True)
        if not final.exists():
            stage.rename(final)
        load(root, release)
        db.execute(
            """INSERT INTO targets(name,current) VALUES (?,?) ON CONFLICT(name)
                      DO UPDATE SET current=excluded.current""",
            (target_key, release),
        )
        log(db, "build", dict(destination=target_key, release=release))
        return dict(
            release=release,
            path="releases/" + release,
            changes=changes,
            excluded=dict(excluded),
            coverage=coverage,
            review=dict(review),
            capacity=capacity,
            files=n,
            bytes=total,
            unknown=config["unknown"],
            sensitive=True,
            uploaded=False,
            instructions_language=package.wording["language"],
        )
