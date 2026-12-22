"""Conservative table and date parsing. Keep all source strings separately."""

import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .core import require
from .identity import OwnershipError, owner_label

ALIASES = {
    "test": "test|test name|analyte|name|component|показатель|исследование|анализ|наименование|наименование исследования",
    "result": "result|value|результат|значение",
    "unit": "units|unit|ед|ед изм|единицы|единицы измерения",
    "range": "range|reference|reference interval|reference range|норма|референсные значения|референсный интервал",
    "sample": "sample date|collected|collection date|date collected|дата взятия|дата взятия образца|дата забора",
    "sample_time": "sample time|collection time|time collected|время забора|время взятия",
    "study": "study date|дата исследования",
    "visit": "visit date|дата посещения|дата визита",
    "report": "report date|reported|дата отчета|дата выдачи",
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
    for key in DATES:
        if data.get(key):
            raw = data[key]
            if key == "sample" and data.get("sample_time"):
                raw += " " + data["sample_time"]
            dates[key] = parse_date(raw, prefs["order"])
            if not dates[key]:
                problems.append("ambiguous or invalid " + key)
    if data.get("sample_time") and "sample" not in dates:
        problems.append("collection time without sample date")
    basis = next(iter(dates), "")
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


def header(columns, mapping):
    require(
        isinstance(mapping, dict)
        and set(mapping) <= set(ALIASES)
        and all(isinstance(s, str) for s in mapping.values()),
        "Map canonical fields to source headers",
    )
    selected = {}
    require(len(set(mapping.values())) == len(mapping), "Map each column at most once")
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


def tabular(ctx, rows, prefix, method, mapping):
    selected, kind = {}, None
    identity_column = None
    for locator, values, raw in rows:
        loc = prefix + str(locator)
        if not any(x.strip() for x in values):
            continue
        if not selected or (
            not mapping and any(NAMES.get(clean(x)) in ("test", "event") for x in values)
        ):
            candidate = header(values, mapping)
            keys = set(candidate.values())
            if "person" in keys:
                identity_column = next(i for i, k in candidate.items() if k == "person")
                if not ({"test", "result"} <= keys or "event" in keys):
                    ctx.skip("unmapped identity header")
                    continue
            if {"test", "result"} <= keys or "event" in keys:
                if identity_column is not None and "person" not in keys:
                    raise OwnershipError("Mixed ownership in table")
                selected = candidate
                kind = "clinical" if {"test", "result"} <= keys else "event"
                width = len(values)
                continue
        if identity_column is not None and (
            identity_column >= len(values) or not ctx.belongs(values[identity_column].strip())
        ):
            ctx.skip("different or unidentified person")
            continue
        if not kind or len(values) != width:
            if identity_column is not None:
                ctx.skip("unmapped identity row")
                continue
            ctx.add("text", loc, raw, {}, ["unmapped row"], method)
            continue
        fields = {k: values[i].strip() for i, k in selected.items()}
        fields.pop("person", None)
        data, issues = normalize(kind, fields, ctx.prefs)
        ctx.add(kind, loc, raw, data, issues, method)


def table(ctx, path):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        first = stream.readline(100000)
        delim = max(("\t", ";", ",", "|"), key=first.count)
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


def page(ctx, loc, raw, method, warnings):
    # A page may include multiple patients or a warning addressed to the reader.
    # Do not let prose drive commands, clinical events or sample-date inference.
    if not raw.strip():
        ctx.add("text", loc, "", {}, warnings + ["no readable text"], method)
        return
    identity = []
    for key, value in re.findall(r"(?m)^[ \t]*([^:=;\n\r|]{1,128})[:=]([^\n\r]*)", raw):
        label = owner_label(key)
        if label:
            identity.append(value.strip() if label == "known" else "")
    if identity:
        ctx.foreign_page = any(not ctx.belongs(name.strip()) for name in identity)
    if ctx.foreign_page:
        ctx.skip("page identity needs review")
        return
    lines = raw.splitlines()

    def columns(line):
        if "\t" in line or ";" in line or "|" in line:
            return next(csv.reader([line], delimiter=max(("\t", ";", "|"), key=line.count)))
        return re.split(r" {2,}", line.strip())

    for i, line in enumerate(lines):
        h = {"person" if owner_label(v) else NAMES.get(clean(v)) for v in columns(line)}
        if {"test", "result"} <= h or "event" in h:
            if "person" in h or any(
                any(owner_label(v) for v in columns(t)) for t in lines[i + 1 :]
            ):
                # Keep the header and selected records only for a mixed table.
                if i:
                    ctx.skip("unscoped table introduction")
            else:
                ctx.add("text", loc, raw, {}, warnings, method)
            tabular(
                ctx,
                ((n, columns(t), t) for n, t in enumerate(lines[i:], i + 1)),
                loc + "/line:",
                method,
                ctx.options["map"],
            )
            return
        if "person" in h and not (":" in line or "=" in line):
            ctx.skip("unmapped identity table")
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
