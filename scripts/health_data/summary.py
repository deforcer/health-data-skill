"""Time-zone aware summaries with reproducible selection and source conflicts."""

import itertools
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from .core import METHOD, period, require, settings, uid, zone
from .records import rows

RULES = {
    "steps": ("sum", {"count"}),
    "heart_rate": ("mean", {"count/min", "bpm"}),
    "active_energy": ("sum", {"kcal", "kJ", "Cal"}),
    "walking_distance": ("sum", {"km", "mi", "m"}),
    "sleep": ("duration", None),
    "in_bed": ("duration", None),
    "awake": ("duration", None),
    "workout": ("count", None),
}


def pieces(a, b, tz, hourly):
    cursor = a
    while cursor < b:
        local = cursor.astimezone(tz)
        if hourly:
            following = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            boundary = min(
                following.astimezone(UTC),
                cursor
                + timedelta(hours=1)
                - timedelta(
                    minutes=local.minute, seconds=local.second, microseconds=local.microsecond
                ),
            )
        else:
            boundary = datetime.combine(
                local.date() + timedelta(days=1), datetime.min.time(), tz
            ).astimezone(UTC)
        stop = min(b, boundary)
        require(stop > cursor, "Cannot split local time interval")
        yield cursor, stop
        cursor = stop


def bucket(t, tz, hourly):
    local = t.astimezone(tz)
    return (
        local.replace(minute=0, second=0, microsecond=0).isoformat()
        if hourly
        else local.date().isoformat()
    )


def within(day, start, end):
    return bool(day) and (not start or day >= start) and (not end or day <= end)


def prepare(db, tz, start, end, metric, source, hourly):
    db.execute("DROP TABLE IF EXISTS temp.intervals")
    db.execute(
        """CREATE TEMP TABLE intervals (bucket,metric,unit,source,begin,finish,amount,signature,rid,ambiguous)"""
    )
    excluded = Counter()
    for entry in rows(db, ["device"]):
        d = entry["data"]
        m = d["metric"]
        if metric and m != metric:
            continue
        if "superseded" in entry["issues"]:
            excluded["superseded"] += 1
            continue
        ambiguous = "ambiguous revision" in entry["issues"]
        if set(entry["issues"]) - {"ambiguous revision"} or m not in RULES:
            excluded["needs_review"] += 1
            continue
        rule, units = RULES[m]
        if d.get("date_only"):
            if hourly or rule == "duration":
                excluded["insufficient_time_precision"] += 1
                continue
            a = datetime.fromisoformat(d["date_only"]).replace(tzinfo=tz).astimezone(UTC)
            b = datetime.combine(
                date.fromisoformat(d["date_only"]) + timedelta(days=1), datetime.min.time(), tz
            ).astimezone(UTC)
        else:
            a = datetime.fromisoformat(d["instant"])
            b = datetime.fromisoformat(d["finish"])
        if source and source != d["source_id"]:
            excluded["other_source"] += 1
            continue
        if units and d["unit"] not in units:
            excluded["unknown_unit"] += 1
            continue
        if rule == "duration":
            unit = "s"
            if b <= a or b - a > timedelta(days=31):
                excluded["invalid_interval"] += 1
                continue
            spans = pieces(a, b, tz, hourly)
            value = ""
        else:
            unit = "count" if m == "workout" else d["unit"]
            try:
                value = Decimal(1 if m == "workout" else d["value"])
                if not value.is_finite() or value < 0 or abs(value.adjusted()) > 30:
                    raise InvalidOperation
            except InvalidOperation:
                excluded["invalid_quantity"] += 1
                continue
            spans = [(a, b)]
        for left, right in spans:
            label = d.get("date_only") or bucket(left, tz, hourly)
            amount = str((right - left).total_seconds()) if rule == "duration" else str(value)
            signature = uid(
                m, d["type"], d["identity"], left.isoformat(), right.isoformat(), amount, unit
            )
            db.execute(
                "INSERT INTO intervals VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    label,
                    m,
                    unit,
                    d["source_id"],
                    left.isoformat(),
                    right.isoformat(),
                    amount,
                    signature,
                    entry["id"],
                    ambiguous,
                ),
            )
    db.execute(
        "CREATE INDEX intervals_key ON intervals(bucket,metric,unit,source,begin,finish,signature,rid)"
    )
    # Detect intersections on the UTC timeline. Include the preceding and following
    # buckets even if only one of them will be shown. Identical copies count once.
    db.execute("DROP TABLE IF EXISTS temp.overlaps")
    db.execute("""CREATE TEMP TABLE overlaps AS
        WITH unique_spans AS (
            SELECT DISTINCT metric,unit,begin,finish,signature FROM intervals
            WHERE metric<>'heart_rate'
        ), neighbors AS (
            SELECT signature,begin,finish,
              max(finish) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_end,
              lag(begin) OVER w AS last_start,lead(begin) OVER w AS next_start
            FROM unique_spans
            WINDOW w AS (PARTITION BY metric,unit ORDER BY begin,finish,signature)
        )
        SELECT signature FROM neighbors
        WHERE begin<prior_end OR last_start=begin OR next_start=begin OR next_start<finish""")
    db.execute("CREATE UNIQUE INDEX overlap_key ON overlaps(signature)")
    if start or end:
        removed = db.execute(
            "DELETE FROM intervals WHERE substr(bucket,1,10) NOT BETWEEN ? AND ?",
            (start or "0001-01-01", end or "9999-12-31"),
        )
        excluded["outside_period"] = removed.rowcount
    return excluded


def aggregate(db, start=None, end=None, metric=None, source=None, hourly=False, trace=False):
    period(start, end)
    prefs = settings(db)
    tz = zone(prefs["timezone"])
    counts = prepare(db, tz, start, end, metric, source, hourly)
    cursor = db.execute(
        """SELECT i.*,o.signature IS NOT NULL AS overlap FROM intervals i
        LEFT JOIN overlaps o ON i.signature=o.signature
        ORDER BY bucket,metric,unit,source,begin,finish,i.signature,rid"""
    )
    for (label, m, unit), group in itertools.groupby(cursor, lambda r: tuple(r[:3])):
        rule = RULES[m][0]
        sources = set()
        amounts = []
        ids = []
        seen = set()
        conflicts = set()
        duplicate = 0
        for r in group:
            sources.add(r["source"])
            if r["ambiguous"]:
                conflicts.add("ambiguous revision")
            if r["overlap"]:
                conflicts.add("overlapping intervals")
            if r["signature"] in seen:
                duplicate += 1
                continue
            seen.add(r["signature"])
            ids.append(r["rid"])
            amounts.append(Decimal(r["amount"]))
        if len(sources) > 1:
            conflicts.add("multiple sources")
        counts["duplicate"] += duplicate
        total = sum(amounts)
        if rule == "mean":
            total /= len(amounts)
        if conflicts:
            counts["conflicting"] += len(amounts)
        else:
            counts["used"] += len(amounts)
        result = dict(
            bucket=label,
            metric=m,
            unit=unit,
            rule=rule,
            value=None if conflicts else str(total),
            sources=sorted(sources),
            n=len(ids),
            duplicates=duplicate,
            issues=sorted(conflicts),
            timezone=prefs["timezone"],
            version=METHOD,
            selection=uid(sorted(ids)),
        )
        if trace:
            result["input_ids"] = ids
        if rule == "mean" and not conflicts:
            result.update(min=str(min(amounts)), max=str(max(amounts)))
        yield result
    yield dict(
        coverage=dict(counts),
        start=start,
        end=end,
        metric=metric,
        source=source,
        timezone=prefs["timezone"],
        version=METHOD,
    )


def trend(db, start, end, metric, source=None):
    period(start, end)
    require(start and end and metric, "Specify both dates and a metric for trend")
    current = date.fromisoformat(start).replace(day=1)
    final = date.fromisoformat(end)
    months = {}
    while current <= final:
        months[current.isoformat()[:7]] = {}
        if current.year == 9999 and current.month == 12:
            break
        current = current.replace(
            year=current.year + current.month // 12, month=current.month % 12 + 1
        )
    for r in aggregate(db, start, end, metric, source):
        if "coverage" in r:
            report = r
            continue
        by_unit = months[r["bucket"][:7]].setdefault(
            r["unit"], dict(days=[], sources=set(), count=0, conflicts=0)
        )
        by_unit["sources"].update(r["sources"])
        if r["issues"]:
            by_unit["conflicts"] += 1
            continue
        by_unit["count"] += r["n"]
        by_unit["days"].append(Decimal(r["value"]))
    prior = {}
    for month, units in months.items():
        if not units:
            yield dict(month=month, gap=True)
        for unit, item in units.items():
            days = item.pop("days")
            mean = sum(days) / len(days) if days else None
            before = prior.get(unit)
            sources = sorted(item.pop("sources"))
            yield dict(
                month=month,
                unit=unit,
                days_observed=len(days),
                sources=sources,
                observed_day_mean=str(mean) if days else None,
                source_change=bool(before and before[1] != sources),
                difference_from_previous_observed_month=str(mean - before[0])
                if before and days
                else None,
                **item,
            )
            if days:
                prior[unit] = mean, sources
    yield report
