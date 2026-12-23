"""Device adapters. No archive member is extracted to a filesystem path."""

import json
import re
import stat
import zipfile
from datetime import UTC, datetime, timezone
from functools import lru_cache
from pathlib import PurePosixPath
from xml.parsers import expat

from .core import encode, require, uid, zone
from .identity import OwnershipError, owner_label
from .identity import belongs_to_project as owner

APPLE = {
    "HKQuantityTypeIdentifierStepCount": "steps",
    "HKQuantityTypeIdentifierHeartRate": "heart_rate",
    "HKQuantityTypeIdentifierDistanceWalkingRunning": "walking_distance",
    "HKQuantityTypeIdentifierActiveEnergyBurned": "active_energy",
}
FITBIT = re.compile(r"steps-\d{4}-\d\d-\d\d\.json$", re.IGNORECASE)


def timestamp(value, default_zone=""):
    if not value:
        raise ValueError("Missing timestamp")
    try:
        dt = datetime.fromisoformat(value.replace(" +", "+").replace(" -", "-"))
    except ValueError:
        dt = datetime.strptime(value, "%m/%d/%y %H:%M:%S")
    if dt.tzinfo is None:
        require(default_zone, "Missing source offset")
        tz = zone(default_zone)
        dt = dt.replace(tzinfo=tz)
        require(
            dt.utcoffset() == dt.replace(fold=1).utcoffset(), "Ambiguous or nonexistent local time"
        )
    return dt


@lru_cache(maxsize=128)
def format_offset(offset):
    """Format each distinct UTC offset once while retaining second-level offsets."""
    return datetime(2000, 1, 1, tzinfo=timezone(offset)).strftime("%z")


def check_device(data, default_zone):
    if data["type"] == "HKCategoryTypeIdentifierSleepAnalysis":
        stage = data["value"].removeprefix("HKCategoryValueSleepAnalysis")
        if stage in ("Asleep", "AsleepCore", "AsleepDeep", "AsleepREM", "AsleepUnspecified"):
            data["metric"] = "sleep"
        else:
            data["metric"] = {"InBed": "in_bed", "Awake": "awake"}.get(stage, "unknown")
    start, end = data["start"], data["end"]
    for key in ("offset", "end_offset", "instant", "finish", "date_only"):
        data.pop(key, None)
    issues = []
    try:
        if start == end and re.fullmatch(r"\d{4}-\d\d-\d\d", start):
            data["date_only"] = datetime.fromisoformat(start).date().isoformat()
        else:
            dt = timestamp(start, default_zone)
            stop = timestamp(end, default_zone)
            require(stop.timestamp() >= dt.timestamp(), "Reversed interval")
            data.update(
                offset=format_offset(dt.utcoffset()),
                end_offset=format_offset(stop.utcoffset()),
                instant=dt.astimezone(UTC).isoformat(),
                finish=stop.astimezone(UTC).isoformat(),
            )
    except (ValueError, OverflowError):
        issues.append("invalid or ambiguous timestamp or missing source zone")
    if data["metric"] == "unknown":
        issues.append("unsupported metric retained")
    if not data["source"]:
        issues.append("missing source")
    if not data["value"] and data["metric"] != "workout":
        issues.append("missing value")
    return issues


def device(
    ctx,
    locator,
    method,
    raw,
    metric,
    value,
    unit,
    start,
    end,
    source,
    model,
    identity,
    revision,
    typ,
    default_zone="",
    extra=None,
):
    data = dict(
        metric=metric,
        value=value,
        unit=unit,
        start=start,
        end=end,
        source=source,
        device=model,
        source_id=uid(source, model),
        identity=identity,
        revision=revision,
        type=typ,
        **(extra or {}),
    )
    issues = check_device(data, default_zone)
    ctx.add("device", locator, raw, data, issues, method)


def apple(ctx, stream, prefix):
    parser = expat.ParserCreate()
    # XML attribute names recur across millions of records. Keep this cache local
    # to one stream. Values and ownership decisions must be checked on every row.
    classify = lru_cache(maxsize=256)(owner_label)
    depth = 0
    current = None
    meta = {}
    i = 0
    people = 0

    def reject(*args):
        raise ValueError("Unsafe XML declaration")

    parser.EntityDeclHandler = parser.ExternalEntityRefHandler = reject

    def doctype(name, system, public, internal):
        require(not system and not public and name == "HealthData", "External XML DTD refused")

    parser.StartDoctypeDeclHandler = doctype

    def begin(tag, attrs):
        nonlocal depth, current, i, meta, people
        depth += 1
        require(depth <= 64, "Excessive XML nesting")
        if depth == 1:
            require(tag == "HealthData", "Expected a single-person Apple Health export")
            if not owner(ctx, attrs, classify):
                raise OwnershipError("Unrelated profile")
        if depth == 2:
            i += 1
            if tag in ("Record", "Workout"):
                current = attrs
                meta = {}
            elif tag == "Me":
                people += 1
                if people != 1 or not owner(ctx, attrs, classify):
                    raise OwnershipError("Multiple or unrelated profiles")
            elif tag != "ExportDate":
                ctx.skip("unparsed Apple element " + tag[:48])
        if depth == 3 and current is not None and tag == "MetadataEntry":
            require(len(meta) < 1024, "Excessive record metadata")
            meta[attrs.get("key", "")] = attrs.get("value", "")

    def finish(tag):
        nonlocal current, depth
        depth -= 1
        if depth != 1 or current is None:
            return
        a = current
        current = None
        if not owner(ctx, a, classify) or not owner(ctx, meta, classify):
            ctx.skip("different or unidentified person")
            return
        typ = a.get("type", "")
        metric = APPLE.get(typ, "unknown")
        value = a.get("value", "")
        unit = a.get("unit", "")
        if tag == "Workout":
            metric = "workout"
            typ = a.get("workoutActivityType", "")
            value = a.get("duration", "")
            unit = a.get("durationUnit", "")
        device(
            ctx,
            prefix + f"{tag}:{i}",
            "apple-xml",
            encode({tag: a, "metadata": meta}),
            metric,
            value,
            unit,
            a.get("startDate", ""),
            a.get("endDate", ""),
            a.get("sourceName", ""),
            a.get("device", ""),
            a.get("uuid")
            or meta.get("HKMetadataKeySyncIdentifier", meta.get("HKSyncIdentifier", "")),
            meta.get("HKMetadataKeySyncVersion", meta.get("HKSyncVersion", "")),
            typ,
            extra={"source_version": a.get("sourceVersion", "")},
        )

    parser.StartElementHandler = begin
    parser.EndElementHandler = finish
    parser.ParseFile(stream)


def fitbit(ctx, stream, prefix):
    raw = stream.read(8 * 1024**2 + 1)
    require(len(raw) <= 8 * 1024**2, "Fitbit daily file exceeds 8 MiB")
    entries = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(entries, list), "Expected a Fitbit daily steps array")
    for n, item in enumerate(entries, 1):
        if (
            not isinstance(item, dict)
            or not {"dateTime", "value"} <= item.keys()
            or not isinstance(item["dateTime"], str)
            or not isinstance(item["value"], (str, int))
        ):
            ctx.skip("unrecognized Fitbit row")
            continue
        if not owner(ctx, item):
            ctx.skip("different or unidentified person")
            continue
        device(
            ctx,
            prefix + f"item:{n}",
            "fitbit-json",
            encode(item),
            "steps",
            str(item["value"]),
            "count",
            item["dateTime"],
            item["dateTime"],
            "Fitbit",
            str(item.get("device", "")),
            str(item.get("logId", "")),
            str(item.get("version", "")),
            "steps",
            ctx.prefs["fitbit_zone"],
        )


def apple_export(member):
    """Some localized exports use UTF-8 bytes without setting the ZIP UTF-8 flag."""
    name = PurePosixPath(member.filename).name
    if not member.flag_bits & 0x800 and not name.isascii():
        try:
            name = name.encode("cp437").decode("utf-8")
        except UnicodeError:
            return False
    return name.casefold() in {"export.xml", "экспорт.xml"}


def archive(ctx, path):
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        require(
            len(members) <= 50000 and sum(m.file_size for m in members) <= 8 * 1024**3,
            "Archive exceeds intake budget",
        )
        seen = set()
        found = []
        profiles = set()
        for idx, m in enumerate(members, 1):
            name = m.filename
            p = PurePosixPath(name)
            require(
                name == m.orig_filename
                and not re.search(r"[:\\\x00-\x1f]", name)
                and not p.is_absolute()
                and ".." not in p.parts
                and not stat.S_ISLNK(m.external_attr >> 16)
                and not m.flag_bits & 1,
                "Unsafe ZIP entry",
            )
            require(
                m.file_size <= max(1024**2, m.compress_size * 300), "Suspicious ZIP compression"
            )
            require(str(p).casefold() not in seen, "Duplicate archive member")
            seen.add(str(p).casefold())
            if m.is_dir():
                continue
            if apple_export(m):
                require(not found, "Separate multiple activity exports before import")
                found.append((idx, m, apple))
                profiles.add(("apple", p.parent))
            elif FITBIT.fullmatch(p.name):
                found.append((idx, m, fitbit))
                profiles.add(("fitbit", p.parent))
            else:
                ctx.skip("unrecognized ZIP member")
        require(len(profiles) <= 1, "Separate user or app folders before import")
        if not found:
            ctx.skip("unknown ZIP format, no supported records")
        for idx, m, parse in found:
            with z.open(m) as stream:
                parse(ctx, stream, f"member:{idx}/")


def parse(ctx, path):
    if ctx.adapter == "zip":
        archive(ctx, path)
    else:
        with path.open("rb") as stream:
            (apple if ctx.adapter == "apple" else fitbit)(ctx, stream, "")
