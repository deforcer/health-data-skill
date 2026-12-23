"""Private project boundaries, immutable intake and audit trail."""

import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import VERSION

ROOT = Path(__file__).resolve().parents[2]
DB = "health.sqlite3"
DEFAULT = dict(
    language="en",
    report="en",
    ocr="eng",
    order="auto",
    decimal="auto",
    timezone="UTC",
    repeats="flag",
    subject="",
    fitbit_zone="",
)
METHOD = "1.0.0-rc.2"
REPORT_PARSER = "1.0.0-rc.6.1"
ZIP_PARSER = "1.0.0-rc.6.1"


def parser_version(adapter):
    if adapter == "zip":
        return ZIP_PARSER
    return METHOD if adapter in ("apple", "fitbit") else REPORT_PARSER


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def uid(*parts):
    return hashlib.sha256(encode(parts).encode()).hexdigest()[:24]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stamp():
    return datetime.now(UTC).isoformat()


def zone(name):
    if name == "UTC":
        return UTC
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise ValueError(
            "Unknown time zone or missing IANA data. Check spelling or install tzdata in the active Python environment."
        ) from None


def period(start, end):
    for d in (start, end):
        if d:
            require(date.fromisoformat(d).isoformat() == d, "Use YYYY-MM-DD")
    require(not start or not end or start <= end, "End precedes start")


def validate(values):
    require(not values.keys() - DEFAULT.keys(), "Unknown preference")
    options = dict(DEFAULT, **values)
    for k, v in options.items():
        require(
            isinstance(v, str) and len(v) <= 120 and (v or k in ("fitbit_zone", "subject")),
            f"Invalid {k}",
        )
    require(options["order"] in ("auto", "DMY", "MDY", "YMD"), "Choose auto, DMY, MDY or YMD")
    require(options["decimal"] in ("auto", ".", ","), "Choose auto, comma or period")
    require(options["repeats"] in ("flag", "group"), "Choose flag or group")
    require(
        re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*", options["ocr"]),
        "Use OCR codes such as eng+rus",
    )
    zone(options["timezone"])
    if options["fitbit_zone"]:
        zone(options["fitbit_zone"])
    return options


def safe(path, directory=False):
    """Reject redirects and external aliases in managed storage, including Windows junctions."""
    require(
        not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(), "Refusing link"
    )
    if path.exists():
        require(
            not getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Refusing Windows reparse point",
        )
        if directory:
            require(path.is_dir(), "Expected a directory")
        else:
            require(path.is_file() and path.stat().st_nlink == 1, "Expected regular unlinked file")
    return path


def local(root, *parts, directory=False):
    path = root
    for i, part in enumerate(parts):
        require(
            isinstance(part, str)
            and re.fullmatch(r"[a-zA-Z0-9_.-]+", part)
            and part not in (".", ".."),
            "Unsafe path component",
        )
        path = safe(path / part, directory=i + 1 < len(parts) or directory)
    return path


def write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(content.encode())
    os.replace(out.name, path)


def settings(db):
    return json.loads(db.execute("SELECT body FROM settings").fetchone()[0])


def log(db, action, detail):
    db.execute(
        "INSERT INTO history(stamp,operation,detail) VALUES (?,?,?)",
        (stamp(), action, encode(detail)),
    )


def connect(folder, init=None, *, demo=False):
    raw = Path(folder).expanduser().absolute()
    safe(raw, True)
    root = raw.resolve()
    require(
        not root.is_relative_to(ROOT) and not ROOT.is_relative_to(root),
        "Choose a separate private folder outside the skill",
    )
    require(
        not any(p.name in ("skills", ".agents", ".claude", ".codex") for p in root.parents)
        and root.name not in ("skills", ".agents", ".claude", ".codex"),
        "Choose a folder outside client configuration",
    )
    path = local(root, DB)
    for suffix in ("-wal", "-shm", "-journal"):
        local(root, DB + suffix)
    fresh = not path.exists()
    if demo:
        require(fresh, "Choose a new, empty folder for the demo")
        require(
            not any((p / DB).is_file() for p in root.parents),
            "Keep the demo outside other projects",
        )
    if fresh:
        require(init is not None, "No health project here. Use init with an empty private folder.")
        prefs = validate(init)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not any(root.iterdir()), "New project needs an empty folder")
        for d in ("originals", "incoming", "releases"):
            (root / d).mkdir(mode=0o700)
        path.touch(mode=0o600, exist_ok=False)
    for d in ("originals", "incoming", "releases"):
        require(local(root, d, directory=True).is_dir(), "Incomplete project")
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    if fresh:
        db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        db.execute("INSERT INTO settings VALUES (1,?)", (encode(prefs),))
        log(db, "init", VERSION)
        if demo:
            log(db, "demo", VERSION)
        db.commit()
    require(
        db.execute("PRAGMA application_id").fetchone()[0] == 1212437297
        and db.execute("PRAGMA user_version").fetchone()[0] == 1,
        "Unknown database or schema version",
    )
    return root, db


def resume(root, db):
    overview = status(db)
    write(
        local(root, "RESUME.md"),
        ("# Synthetic demo only\n\n" if overview["demo"] else "# Private health project\n\n")
        + "Last operation "
        + overview["last"]
        + "\n\nReview pending items with the skill before exporting. Settings, evidence, corrections and history are in "
        + DB
        + ". Keep this entire folder together.\n\n"
        + encode(overview["states"])
        + "\n",
    )


def destinations(db):
    for r in db.execute("SELECT * FROM targets ORDER BY name"):
        provider, _, alias = r["name"].rpartition(":")
        yield dict(dict(r), name=alias, provider=provider or "legacy")


def legacy_count(db):
    return db.execute("""SELECT count(*) FROM documents
        WHERE state<>'review' AND json_extract(coverage,'$.parser') IS NULL""").fetchone()[0]


def require_screened(db):
    require(
        not legacy_count(db),
        "Run refresh to check ownership in this older project before reading or exporting records.",
    )


def is_demo(db):
    return db.execute("SELECT 1 FROM history WHERE operation='demo' LIMIT 1").fetchone() is not None


def status(db):
    return dict(
        version=VERSION,
        demo=is_demo(db),
        needs_refresh=legacy_count(db),
        needs_reindex=sum(
            1
            for adapter, version in db.execute(
                "SELECT adapter,json_extract(coverage,'$.parser') FROM documents"
            )
            if version and version != parser_version(adapter)
        ),
        settings=settings(db),
        states=dict(db.execute("SELECT state,count(*) FROM documents GROUP BY state")),
        records=dict(
            db.execute(
                "SELECT kind,count(*) FROM records JOIN documents ON document=documents.id WHERE state='active' GROUP BY kind"
            )
        ),
        targets=list(destinations(db)),
        last=db.execute("SELECT operation FROM history ORDER BY seq DESC LIMIT 1").fetchone()[0],
    )


def original(root, doc):
    require(re.fullmatch("[a-f0-9]{64}", doc), "Invalid document ID")
    return local(root, "originals", doc)


def preserve(root, path, doc):
    target = original(root, doc)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=root) as staging:
            temp = Path(staging) / "data"
            with path.open("rb") as src, temp.open("xb") as dest:
                while data := src.read(1024 * 1024):
                    dest.write(data)
            require(digest(temp) == doc, "Input changed during intake. Retry.")
            os.replace(temp, target)
    require(digest(target) == doc, "Original failed integrity check")
    return target


def origins(db, doc):
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM origins WHERE document=? ORDER BY received,batch,path", (doc,)
        )
    ]


def inputs(root, selected):
    """Only explicit files or descendants. No symlink traversal."""
    roots = [Path(name).expanduser().absolute() for name in selected]
    for name in selected:
        selected_path = Path(name).expanduser().absolute()
        base = safe(selected_path, selected_path.is_dir()).resolve()
        require(base.exists(), "Input not found")
        require(
            not root.is_relative_to(base)
            and (not base.is_relative_to(root) or base.is_relative_to(root / "incoming")),
            "Select incoming files, never the project or a parent",
        )
        require(
            not base.is_relative_to(ROOT) and not ROOT.is_relative_to(base),
            "Input must be outside the skill",
        )
        # Distinguish two selected roots with the same basename without saving absolute paths.
        label = base.name
        if sum(p.name == base.name for p in roots) > 1:
            label = uid(str(base.parent)) + "/" + base.name
        if base.is_file():
            yield base, label
            continue

        def fail(error):
            raise error

        for walk, dirs, files in os.walk(base, onerror=fail):
            dirs[:] = sorted(item for item in dirs if not item.startswith("."))
            for item in dirs:
                safe(Path(walk) / item, True)
            for item in sorted(files):
                if item.startswith("."):
                    continue
                path = safe(Path(walk) / item)
                yield path, label + "/" + path.relative_to(base).as_posix()
