"""Entirely generated inputs. All names, dates, values and IDs are artificial."""

import json
import zipfile
from xml.sax.saxutils import quoteattr

TABLE = "Test,Result,Unit,Collected,Reference Range\nExample,9,u,2024-01-01,3-7\n"
RUSSIAN = (
    "Показатель;Результат;Ед. изм.;Дата забора;Референсные значения;Метод;Биоматериал;Комментарий\n"
    "Альфа;<0,5;ед;2024-01-02;0-2;A;S;тест\n"
    "Бета;не найдено;;03/04/2024;;;;\n"
)


def zip_files(path, files):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return path


def xml(*elements):
    return (
        '<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE HealthData [<!ELEMENT HealthData ANY>]><HealthData><Me/>'
        + "".join(elements)
        + "</HealthData>"
    )


def record(
    value,
    start="2024-01-01 08:00:00 +0000",
    end=None,
    source="Sample",
    model="A",
    metric="StepCount",
    unit="count",
    revision=None,
    **kw,
):
    tag = "Record"
    a = dict(value=value, unit=unit, type="HKQuantityTypeIdentifier" + metric)
    if metric == "Workout":
        a = dict(
            duration=value, durationUnit="min", workoutActivityType="HKWorkoutActivityTypeWalking"
        )
        tag = "Workout"
    if metric == "Sleep":
        a = dict(
            value="HKCategoryValueSleepAnalysis" + value,
            type="HKCategoryTypeIdentifierSleepAnalysis",
        )
    a.update(sourceName=source, device=model, startDate=start, endDate=end or start, **kw)
    attrs = " ".join(k + "=" + quoteattr(str(v)) for k, v in a.items())
    meta = "" if revision is None else f'<MetadataEntry key="HKSyncVersion" value="{revision}"/>'
    return f"<{tag} {attrs}>{meta}</{tag}>"


def fitbit(*values):
    return json.dumps(
        [dict(dateTime=f"01/25/24 12:{i:02d}:00", value=str(v)) for i, v in enumerate(values)]
    )


def pdf(*texts):
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for text in texts:
        n = len(objs) + 1
        kids.append(f"{n} 0 R")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 640 240] /Resources << /Font << /F 3 0 R >> >> /Contents {n + 1} 0 R >>".encode()
        )
        escaped = [
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for line in text.split("\n")
        ]
        body = ") Tj 0 -35 Td (".join(escaped)
        stream = f"BT /F 30 Tf 50 130 Td ({body}) Tj ET".encode()
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    objs[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    objs.append(b"<< /Author (UNRELATED-METADATA) >>")
    data = b"%PDF-1.4\n"
    offsets = []
    for n, obj in enumerate(objs, 1):
        offsets.append(len(data))
        data += f"{n} 0 obj\n".encode() + obj + b"\nendobj\n"
    start = len(data)
    data += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        data += f"{off:010d} 00000 n \n".encode()
    return (
        data
        + f"trailer << /Size {len(objs) + 1} /Root 1 0 R /Info {len(objs)} 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
