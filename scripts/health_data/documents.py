"""Optional local Poppler and Tesseract integrations, including page-only PDF export."""

import csv
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from .clinical import page
from .core import require, zone

TOOLS = ("pdfinfo", "pdftotext", "pdftoppm", "tesseract")


def run(program, *args):
    exe = shutil.which(program)
    require(exe, f"Missing {program}. See references/setup.md and run doctor.")
    cmd = [exe, *map(str, args)]
    try:
        job = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
            env={**os.environ, "LC_ALL": "C", "OMP_THREAD_LIMIT": "1"},
        )
    except subprocess.TimeoutExpired:
        raise ValueError(f"{program} timed out") from None
    require(job.returncode == 0, f"{program} could not read this file")
    return job.stdout


def languages():
    return run("tesseract", "--list-langs").decode("utf-8", "replace").splitlines()[1:]


def doctor(ocr, timezone):
    messages = []
    db = sqlite3.connect(":memory:")
    try:
        db.execute("SELECT json_extract('{}','$.test')")
    except sqlite3.Error:
        messages.append("Use a Python build with SQLite JSON support.")
    finally:
        db.close()
    try:
        zone(timezone)
    except ValueError as exc:
        messages.append(str(exc))
    available = {name: bool(shutil.which(name)) for name in TOOLS}
    if not all(available[n] for n in TOOLS[:3]):
        messages.append("Install Poppler for PDF extraction and page images, or use UTF-8 TXT/CSV.")
    try:
        missing = sorted(set(ocr.split("+")) - set(languages()))
        if missing:
            messages.append(
                "Install Tesseract language data for "
                + ", ".join(missing)
                + " or select installed languages."
            )
    except (ValueError, OSError):
        messages.append("Install Tesseract for scans or use embedded text or a table export.")
    return dict(
        python=sys.version.split()[0],
        sqlite=sqlite3.sqlite_version,
        platform=sys.platform,
        tools=available,
        timezone=timezone,
        ocr=ocr,
        actions=messages,
    )


def pages(path):
    info = run("pdfinfo", path)
    match = re.search(rb"(?m)^Pages:\s+([0-9]+)", info)
    require(match and 0 < int(match[1]) <= 10000, "Invalid or oversized PDF page count")
    return int(match[1])


def render(path, n, prefix, pixels=3000):
    run("pdftoppm", "-f", n, "-l", n, "-scale-to", pixels, "-singlefile", path, prefix)
    return prefix.with_suffix(".ppm")


def recognize(path, prefs):
    codes = prefs["ocr"].split("+")
    require(set(codes) <= set(languages()), "Missing OCR language pack. See doctor.")
    raw = run("tesseract", path, "stdout", "-l", prefs["ocr"], "tsv")
    lines = {}
    warnings = []
    for row in csv.DictReader(
        io.StringIO(raw.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE
    ):
        if row["level"] != "5" or not row["text"]:
            continue
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        words = lines.setdefault(key, [])
        x = int(row["left"])
        gap = x - words[-1][1] if words else 0
        space = "  " if gap > int(row["height"]) * 1.5 else (" " if words else "")
        words.append((space + row["text"], x + int(row["width"])))
        if float(row["conf"]) < 55:
            warnings.append(f"uncertain word at line {len(lines)}, word {len(words)}")
    return "\n".join("".join(w for w, x in words) for words in lines.values()), warnings


def document(ctx, path):
    pdf = ctx.adapter == "pdf"
    count = pages(path) if pdf else 1
    for n in range(1, count + 1):
        content = ""
        warnings = []
        method = "embedded"
        if pdf:
            try:
                content = (
                    run("pdftotext", "-layout", "-enc", "UTF-8", "-f", n, "-l", n, path, "-")
                    .decode("utf-8")
                    .strip("\f")
                )
            except ValueError as exc:
                warnings.append(str(exc))
        if (
            not content.strip()
            or "\ufffd" in content
            or "all" in ctx.options["ocr_pages"]
            or str(n) in ctx.options["ocr_pages"]
        ):
            if content.strip():
                page(ctx, f"page:{n}/embedded", content, method, warnings)
                warnings = []
            method = "ocr"
            content = ""
            try:
                with tempfile.TemporaryDirectory(dir=ctx.root) as tmp:
                    image = render(path, n, Path(tmp) / "page") if pdf else path
                    content, flags = recognize(image, ctx.prefs)
                    warnings.extend(flags)
            except ValueError as exc:
                warnings.append(str(exc))
        page(ctx, f"page:{n}", content, method, warnings)


def raster_pdf(path, first, last):
    """Build fresh PDF pages from RGB pixels. No active objects or original metadata."""
    output = io.BytesIO()
    output.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]

    def obj(value):
        i = len(offsets)
        offsets.append(output.tell())
        output.write(f"{i} 0 obj\n".encode() + value + b"\nendobj\n")

    def stream(meta, body):
        return f"<< {meta} /Length {len(body)} >>\nstream\n".encode() + body + b"\nendstream"

    obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    ids = " ".join(f"{3 + 3 * i} 0 R" for i in range(last - first + 1))
    obj(f"<< /Type /Pages /Count {last - first + 1} /Kids [{ids}] >>".encode())
    with tempfile.TemporaryDirectory() as tmp:
        for n in range(first, last + 1):
            ppm = render(path, n, Path(tmp) / "print", 2000).read_bytes()
            header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\n", ppm)
            require(header, "Unsupported PDF raster")
            w, h = map(int, header.groups())
            pixels = ppm[header.end() :]
            require(len(pixels) == 3 * w * h, "Incomplete raster")
            i = len(offsets)
            obj(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << /XObject << /Im {i + 1} 0 R >> >> /Contents {i + 2} 0 R >>".encode()
            )
            obj(
                stream(
                    f"/Type /XObject /Subtype /Image /ColorSpace /DeviceRGB /BitsPerComponent 8 /Width {w} /Height {h} /Filter /FlateDecode",
                    zlib.compress(pixels),
                )
            )
            obj(stream("", f"q {w} 0 0 {h} 0 0 cm /Im Do Q".encode()))
    start = output.tell()
    output.write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.write(f"{offset:010d} 00000 n \n".encode())
    output.write(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return output.getvalue()
