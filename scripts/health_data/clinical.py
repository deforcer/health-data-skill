"""Conservative table and date parsing. Keep all source strings separately."""

import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .core import require
from .identity import OwnershipError, owner_label

ALIASES = {
    "test": "test|test name|analyte|name|component|тест|показатель|исследование|анализ|наименование|наименование исследования|наименование теста|название теста",
    "result": "result|value|результат|значение",
    "unit": "units|unit|ед|ед изм|единицы|единицы измерения",
    "range": "range|reference|reference interval|reference range|норма|референсные значения|референсный интервал",
    "sample": "sample date|collected|collection date|date collected|specimen collected|specimen collection date|collection date and time|дата взятия|дата взятия образца|дата забора|дата забора биоматериала|дата взятия биоматериала|дата и время забора|дата и время взятия биоматериала",
    "sample_time": "sample time|collection time|time collected|время забора|время взятия",
    "study": "study date|дата исследования|дата проведения исследования",
    "visit": "visit date|дата посещения|дата визита",
    "report": "report date|reported|date reported|дата отчета|дата выдачи|дата выдачи результата|дата выдачи результатов|дата формирования отчета",
    "date": "date|дата",
    "specimen": "sample type|specimen|material|биоматериал|материал",
    "method": "method|метод",
    "flag": "flag|flags|отклонение|флаг",
    "comment": "comments|comment|notes|комментарий|примечание",
    "person": "person",
    "event": "event|event type|событие|тип события",
    "scope": "scope|description|описание",
    "assertion": "assertion|basis|основание",
}
DATES = ("sample", "study", "visit", "report", "date")
ASSERTIONS = ("source_fact", "prescription", "reported_use", "user_statement", "hypothesis")
FIELDS = set(ALIASES) - {"person"} | {"translation"}


def clean(value):
    return " ".join(re.sub(r"[._:]+", " ", value.casefold().replace("ё", "е")).split())


NAMES = {clean(v): k for k, values in ALIASES.items() for v in values.split("|")}
CALENDAR = r"(?:\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]\d{4})"
CLOCK = r"\d{1,2}:\d\d(?::\d\d)?(?:Z|[+-]\d\d:?\d\d)?"
HEADING = re.compile(
    rf"(?P<label>[^\d:;=|\t]{{1,90}}?)\s*(?:[:;=|\t]\s*| +)(?P<value>{CALENDAR}(?:[T ]{CLOCK})?|{CLOCK})"
)


def heading_dates(line, loc, uncertain=False):
    """Only accept explicit role labels and a whole date/time, never prose or a bare date."""
    if len(line) > 1500:
        return []
    matches = []
    for field in re.split(r"(?<=\d)(?:[ \t]{2,}|\s*[;\t|]\s*)", line.strip()):
        if not field.strip():
            continue
        match = HEADING.fullmatch(field.strip().removesuffix("."))
        if not match:
            return []
        label, value = match["label"].strip(), match["value"]
        role = NAMES.get(clean(label))
        if role not in {*DATES, "sample_time"}:
            return []
        if (role == "sample_time") != bool(re.fullmatch(CLOCK, value)):
            return []
        matches.append((role, dict(label=label, value=value, locator=loc, uncertain=uncertain)))
    return matches


def apply_heading(fields, dates, kind):
    """Keep original labels and positions. More specific row dates take priority."""
    sources = {}
    row_basis = next((k for k in DATES if fields.get(k)), None)
    for key, entries in dates.items():
        if fields.get(key) or (kind == "event" and key in ("sample", "sample_time")):
            continue
        if row_basis and (key == "sample_time" or DATES.index(key) <= DATES.index(row_basis)):
            continue
        if key == "sample_time" and "sample" not in dates:
            continue
        sources[key] = entries
        if len({e["value"] for e in entries}) == 1:
            fields[key] = entries[0]["value"]
    if sources:
        fields["date_sources"] = sources


def parse_date(value, order="auto"):
    # Never infer the clinical meaning of a date from its location.
    v = value.strip()
    try:
        if len(v) == 10:
            return date.fromisoformat(v).isoformat()
        if re.match(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d", v):
            return datetime.fromisoformat(v).isoformat()
    except ValueError:
        pass
    match = re.fullmatch(r"(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})(.*)", v)
    if not match:
        return ""
    a, b, c, time = match.groups()
    if len(a) == 4:
        order = "YMD"
    elif len(c) != 4:
        return ""
    elif int(a) > 12:
        order = "DMY"
    elif int(b) > 12:
        order = "MDY"
    elif order == "auto":
        if a != b:
            return ""
        order = "DMY"
    try:
        d = dict(zip(order, map(int, (a, b, c))))
        result = date(d["Y"], d["M"], d["D"]).isoformat()
        if not time:
            return result
        if re.match(r"^[ T]\d\d:\d\d", time):
            return datetime.fromisoformat(result + time).isoformat()
    except ValueError:
        pass
    return ""


def number(raw, decimal="auto"):
    if len(raw) > 256:
        return {}, ["long result retained as text"]
    match = re.fullmatch(
        r"\s*(<=|>=|[=<>≤≥])?\s*([+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[Ee][+-]?\d+)?)\s*", raw
    )
    if not match:
        return {}, []
    op, v = match.groups()
    if decimal == "auto" and re.fullmatch(r"[+-]?[1-9]\d{0,2}[.,]\d{3}", v):
        return {"operator": op or ""}, ["ambiguous decimal separator"]
    if decimal != "auto" and ("," if decimal == "." else ".") in v:
        return {"operator": op or ""}, ["decimal conflicts with preference"]
    try:
        return {"operator": op or "", "numeric": str(Decimal(v.replace(",", ".")))}, []
    except InvalidOperation:
        return {"operator": op or ""}, ["unparsed number"]


def normalize(kind, fields, prefs):
    data = {k: v for k, v in fields.items() if k in FIELDS}
    problems = []
    dates = {}
    blocked = set()
    if sources := fields.get("date_sources"):
        data["date_sources"] = sources
        for role, entries in sources.items():
            if len({e["value"] for e in entries}) > 1:
                blocked.add(role)
                problems.append("conflicting header dates for " + role)
            elif any(e["uncertain"] for e in entries):
                blocked.add(role)
                problems.append("uncertain OCR date for " + role)
    for key in DATES:
        if key in blocked or (key == "sample" and "sample_time" in blocked):
            dates[key] = ""
        elif data.get(key):
            raw = data[key]
            if key == "sample" and data.get("sample_time"):
                raw += " " + data["sample_time"]
            dates[key] = parse_date(raw, prefs["order"])
            if not dates[key]:
                problems.append("ambiguous or invalid " + key)
    if data.get("sample_time") and "sample" not in dates:
        problems.append("collection time without sample date")
    basis = next((k for k in dates if k not in data.get("date_sources", {})), next(iter(dates), ""))
    data.update(dates=dates, basis=basis, day=dates.get(basis, "")[:10])
    if not dates:
        problems.append("missing date")
    if kind == "clinical":
        if not data.get("test") or not data.get("result"):
            problems.append("missing test or result")
        parsed, warnings = number(data.get("result", ""), prefs["decimal"])
        data.update(parsed)
        problems += warnings
    if kind == "event":
        data["assertion"] = data.get("assertion") or "source_fact"
        if data["assertion"] not in ASSERTIONS:
            problems.append("unknown assertion")
    return data, problems


def validate_mapping(mapping):
    require(
        isinstance(mapping, dict)
        and set(mapping) <= set(ALIASES)
        and all(isinstance(s, str) for s in mapping.values()),
        "Map canonical fields to source headers",
    )
    require(len(set(mapping.values())) == len(mapping), "Map each column at most once")


def header(columns, mapping):
    selected = {}
    for i, label in enumerate(columns):
        subject = owner_label(label)
        key = "person" if subject else NAMES.get(clean(label))
        if subject == "uncertain" and mapping.get("person") != label:
            raise OwnershipError(f"Review owner column {i + 1}. Map it to person before import.")
        override = next((k for k, v in mapping.items() if v == label), None)
        if key == "person" and (
            override not in (None, "person") or mapping.get("person", label) != label
        ):
            raise OwnershipError("Cannot remap identity column")
        if override or (key and key not in mapping):
            selected[i] = override or key
    require(all(v in columns for v in mapping.values()), "Missing mapped header")
    require(
        len(selected) == len(set(selected.values())),
        "Ambiguous headers. Supply an explicit column map.",
    )
    return selected


def table_keys(columns, mapping):
    overrides = {v: k for k, v in mapping.items()}
    return {overrides.get(v, NAMES.get(clean(v))) for v in columns}


def layout(columns, mapping):
    keys = table_keys(columns, mapping)
    if {"test", "result"} <= keys:
        return "clinical"
    if "event" in keys:
        return "event"
    if "test" in keys and sum(bool(re.fullmatch(CALENDAR, c.strip())) for c in columns) >= 2:
        return "wide"
    return None


def spans(line):
    # A one-character value must end before the next column, even if both contain dashes.
    return [(m.start(), m[0]) for m in re.finditer(r"\S+(?: \S+)*", line)]


def aligned_cells(header_line, raw, width):
    """Preserve empty fixed-width cells only when every value aligns with a column."""
    starts = [i for i, _ in spans(header_line)]
    if len(starts) != width:
        return None
    cells = [""] * width
    for i, value in spans(raw):
        close = [n for n, col in enumerate(starts) if abs(i - col) <= 1]
        if len(close) != 1 or cells[close[0]]:
            return None
        cells[close[0]] = value
    return cells


def portal_columns(line, values, previous):
    """Fixed-width Russian tables may put the severity header above the main line."""
    names = [clean(v) for v in values]
    if names[:3] != ["тест", "результат", "норма"] or names[3:] not in (
        [],
        ["отклонение", "ед изм"],
        ["отклонение", "критичность отклонения", "ед изм"],
    ):
        return None
    columns = [(start, i) for i, (start, _) in enumerate(spans(line))]
    if len(columns) != len(names):
        return None
    if len(names) == 5 and clean(previous) == "критичность":
        extra = len(previous) - len(previous.lstrip())
        if columns[3][0] < extra < columns[4][0]:
            columns.insert(4, (extra, None))
    return columns


def portal_cells(columns, raw, width, *, partial=False):
    """Map by horizontal position. Never shift a range into an empty result."""
    cells = [""] * width
    seen = set()
    for pos, value in spans(raw):
        choices = [
            index for start, index in columns if abs(pos - start) <= (7 if len(columns) == 6 else 5)
        ]
        if len(choices) != 1:
            # A centered dash can fall between deviation and severity. Leave both blank.
            if (
                value in ("-", "–", "—")
                and len(columns) == 6
                and columns[3][0] < pos < columns[5][0]
            ):
                continue
            return []
        index = choices[0]
        if index in seen:
            return []
        seen.add(index)
        if index is not None:
            cells[index] = value
    if (not partial and not cells[0]) or not cells[1] or clean(cells[0]) == "тест":
        return []
    return cells


def wrapped_portal_row(lines, start, columns, width):
    """Join a centered result only in a blank-delimited block of label fragments."""
    if len(columns) != 6 or not start or lines[start - 1].strip():
        return None
    stop = start
    while stop < len(lines) and lines[stop].strip() and stop - start < 6:
        stop += 1
    if stop - start not in (3, 5):
        return None
    mid = (start + stop) // 2
    cells = portal_cells(columns, lines[mid], width, partial=True)
    if not cells:
        return None
    parts = []
    for i in range(start, stop):
        if i == mid:
            fragment = cells[0]
            if not fragment:
                continue
        else:
            pieces = spans(lines[i])
            if len(pieces) != 1:
                return None
            offset, fragment = pieces[0]
            if abs(offset - columns[0][0]) > 1 or offset + len(fragment) >= columns[1][0]:
                return None
        if owner_label(fragment) or re.search(r"[:=;|\t]", fragment):
            return None
        parts.append(fragment)
    cells[0] = " ".join(parts)
    return mid + 1, stop, cells, "\n".join(lines[start:stop])


def tabular(ctx, rows, prefix, method, mapping, uncertain=(), lines=None):
    selected, kind = {}, None
    identity_column = None
    pending = {}
    dates = {}
    headings = 0
    width = 0
    previous = ""
    portal = None
    consumed = 0
    for locator, values, raw in rows:
        if locator <= consumed:
            continue
        before, previous = previous, raw
        loc = prefix + str(locator)
        if not any(x.strip() for x in values):
            continue
        hints = (
            heading_dates(raw, loc, locator in uncertain)
            if any(c.isdigit() for c in raw[:100])
            else []
        )
        if hints:
            if kind:
                selected, kind = {}, None
            for role, entry in hints:
                entries = pending.setdefault(role, [])
                if len(entries) < 4:
                    entries.append(entry)
                else:
                    entries[-1]["uncertain"] = True
            continue

        candidate = layout(values, mapping)
        if candidate:
            mapped = header(values, mapping)
            if identity_column is not None and "person" not in mapped.values():
                raise OwnershipError("Mixed ownership in table")
            identity_column = next((i for i, key in mapped.items() if key == "person"), None)
            selected, kind = mapped, candidate
            headings += 1
            width = len(values)
            header_line = raw
            portal = None
            if method in ("embedded", "text") and not mapping and not re.search(r"[\t;|]", raw):
                portal = portal_columns(raw, values, before)
            dates, pending = pending, {}
            wide = {i: v.strip() for i, v in enumerate(values) if re.fullmatch(CALENDAR, v.strip())}
            if kind == "wide":
                require(
                    len(wide) <= 256 and width <= 512, "Too many dated columns. Split the table."
                )
                require(
                    not set(selected.values()).intersection(DATES), "Ambiguous wide date layout"
                )
            continue
        if not kind and method == "csv" and any(owner_label(v) for v in values):
            identity_column = next(i for i, v in enumerate(values) if owner_label(v))
            ctx.skip("unmapped identity header")
            continue
        if kind and portal:
            block = wrapped_portal_row(lines, locator - 1, portal, width) if lines else None
            if block:
                middle, consumed, values, raw = block
                loc = prefix + str(middle)
            else:
                values = portal_cells(portal, raw, width)
        elif (
            kind
            and method != "csv"
            and len(values) < width
            and not re.search(r"[\t;|]", header_line + raw)
        ):
            values = aligned_cells(header_line, raw, width) or values
        if identity_column is not None and (
            identity_column >= len(values) or not ctx.belongs(values[identity_column].strip())
        ):
            ctx.skip("different or unidentified person")
            continue
        if not kind or len(values) != width:
            if identity_column is not None:
                ctx.skip("unmapped identity row")
                continue
            if method == "csv" or headings:
                ctx.add("text", loc, raw, {}, ["unmapped row"], method)
            continue
        fields = {k: values[i].strip() for i, k in selected.items() if k != "person"}
        if kind == "wide":
            # Column headings define a date, but not its clinical role.
            for i, date_value in wide.items():
                result = values[i].strip()
                if not result:
                    continue
                data, issues = normalize(
                    "clinical", dict(fields, result=result, date=date_value), ctx.prefs
                )
                ctx.add("clinical", loc + f"/column:{i + 1}", raw, data, issues, method)
        else:
            apply_heading(fields, dates, kind)
            data, issues = normalize(kind, fields, ctx.prefs)
            ctx.add(kind, loc, raw, data, issues, method)
    if mapping and not headings and method == "csv":
        raise ValueError("Missing mapped header")


DELIMITERS = ("\t", ";", ",", "|")


def table(ctx, path):
    validate_mapping(ctx.options["map"])
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        first = stream.readline(100000)
        delim = max(DELIMITERS, key=first.count)
        # A short preamble can precede the CSV header.
        stream.seek(0)
        for _ in range(25):
            line = stream.readline(100000)
            if not line:
                break
            matches = [
                d
                for d in DELIMITERS
                if d in line and layout(next(csv.reader([line], delimiter=d)), ctx.options["map"])
            ]
            if matches:
                delim = max(matches, key=line.count)
                break
        stream.seek(0)
        lines = []

        def track():
            for line in stream:
                lines.append(line)
                yield line

        reader = csv.reader(track(), delimiter=delim, strict=True)

        def rows():
            for row in reader:
                raw = "".join(lines)
                lines.clear()
                yield reader.line_num, row, raw

        tabular(ctx, rows(), "row:", "csv", ctx.options["map"])


def columns(line):
    if any(d in line for d in ("\t", ";", "|")):
        return next(csv.reader([line], delimiter=max(("\t", ";", "|"), key=line.count)))
    return re.split(r" {2,}", line.strip())


def page(ctx, loc, raw, method, warnings):
    if not raw.strip():
        ctx.add("text", loc, "", {}, warnings + ["no readable text"], method)
        return
    identity = []
    for key, value in re.findall(r"(?m)^[ \t]*([^:=;\n\r|]{1,128})[:=]([^\n\r]*)", raw):
        label = owner_label(key)
        if label:
            identity.append(value.strip() if label == "known" else "")
    if identity:
        ctx.foreign_page = any(not ctx.belongs(name) for name in identity)
    if ctx.foreign_page:
        ctx.skip("page identity needs review")
        return
    lines = raw.splitlines()
    mapping = ctx.options["map"]
    validate_mapping(mapping)
    first = None
    guarded = False
    for i, line in enumerate(lines):
        values = columns(line)
        if layout(values, mapping):
            if first is None:
                first = i
            if "person" in table_keys(values, mapping) or any(owner_label(v) for v in values):
                guarded = True
        elif any(owner_label(v) for v in values) and not (":" in line or "=" in line):
            if first is None:
                ctx.skip("unmapped identity table")
                return
            guarded = True
    if first is not None:
        if guarded:
            if first:
                ctx.skip("unscoped table introduction")
        else:
            ctx.add("text", loc, raw, {}, warnings, method)
        uncertain = {
            int(m[1]) for s in warnings if (m := re.search(r"uncertain word at line (\d+)", s))
        }
        tabular(
            ctx,
            ((n, columns(t), t) for n, t in enumerate(lines, 1)),
            loc + "/line:",
            method,
            mapping,
            uncertain,
            lines,
        )
        return
    ctx.add(
        "text",
        loc,
        raw,
        {},
        warnings if method == "fallback" else warnings + ["searchable text only"],
        method,
    )


def text_file(ctx, path):
    with path.open("r", encoding="utf-8-sig") as src:
        for i, segment in enumerate(src.read().split("\f"), 1):
            page(ctx, f"page:{i}", segment, "text", [])
