"""Install the same reviewed skill into either client, or build a reproducible ZIP."""

import argparse
import hashlib
import json
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
NAME = "health-data-skill"
CLIENTS = {"codex": ".agents", "claude": ".claude"}
FILES = (
    "LICENSE",
    "SKILL.md",
    "install.py",
    "requirements.txt",
    "start.command",
    "start.cmd",
    "references/setup.md",
    "references/get-your-data.md",
    "references/commands.md",
    "references/method.md",
    "references/profiles.json",
    "references/wording.json",
    "references/wording.ru.json",
    "references/terminal.json",
    "scripts/health.py",
    "scripts/health_data/__init__.py",
    "scripts/health_data/schema.sql",
    "scripts/health_data/core.py",
    "scripts/health_data/clinical.py",
    "scripts/health_data/identity.py",
    "scripts/health_data/documents.py",
    "scripts/health_data/diagnostics.py",
    "scripts/health_data/samples.py",
    "scripts/health_data/demo.py",
    "scripts/health_data/devices.py",
    "scripts/health_data/intake.py",
    "scripts/health_data/records.py",
    "scripts/health_data/review.py",
    "scripts/health_data/wizard.py",
    "scripts/health_data/summary.py",
    "scripts/health_data/release.py",
)
RECEIPT = ".health-data-install.json"


def checked(path):
    if (
        path.is_symlink()
        or getattr(path, "is_junction", lambda: False)()
        or (
            path.exists()
            and getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    ):
        raise ValueError("Installation paths must be regular files and directories")
    return path


def payload():
    result = {}
    for name in FILES:
        path = checked(BASE / name)
        if not path.resolve().is_relative_to(BASE):
            raise ValueError("Package path escapes the skill")
        data = path.read_bytes()
        if name == "start.cmd":
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        result[name] = data
    return result


def pack(file):
    content = payload()
    with zipfile.ZipFile(file, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(content.items()):
            info = zipfile.ZipInfo(NAME + "/" + name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name == "start.command" else 0o100644) << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(file) as z:
        if z.testzip() or len(z.namelist()) != len(FILES):
            raise ValueError("Package verification failed")
    return file


def hashes(content):
    return {name: hashlib.sha256(data).hexdigest() for name, data in content.items()}


def destination(workspace, client):
    workspace = checked(workspace.expanduser().absolute()).resolve()
    if (
        not workspace.is_dir()
        or workspace.is_relative_to(BASE)
        or (workspace / "health.sqlite3").exists()
    ):
        raise ValueError("Choose an existing workspace outside both the source and private archive")
    parent = checked(checked(workspace / CLIENTS[client]) / "skills")
    return checked(parent / NAME)


def managed_files(dest):
    receipt = checked(dest / RECEIPT)
    if not receipt.is_file():
        raise ValueError("This copy has no installer receipt.")
    actual = {
        p.relative_to(dest).as_posix(): p.read_bytes()
        for p in dest.rglob("*")
        if checked(p).is_file() and p != receipt
    }
    if hashes(actual) != json.loads(receipt.read_text(encoding="utf-8")):
        raise ValueError("Local files have changed. Preserve them and use a clean workspace.")
    return actual


def install(workspace, client, upgrade):
    dest = destination(workspace, client)
    parent = dest.parent
    content = payload()
    if dest.exists():
        if not upgrade:
            raise ValueError("Already installed. Use --upgrade only for an installer-managed copy.")
        managed_files(dest)
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp) / "candidate"
        backup = Path(tmp) / "old"
        for name, data in content.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if name == "start.command" and sys.platform != "win32":
                path.chmod(0o755)
        (stage / RECEIPT).write_text(json.dumps(hashes(content), sort_keys=True), encoding="utf-8")
        if dest.exists():
            if not upgrade:
                raise ValueError("Installation path appeared while staging. Retry.")
            managed_files(dest)
            dest.rename(backup)
        try:
            stage.rename(dest)
        except BaseException:
            if backup.exists():
                backup.rename(dest)
            raise
    return dest


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", nargs="?", choices=CLIENTS)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--workspace", type=Path)
    target.add_argument("--user", action="store_true", help="Install under your home folder")
    target.add_argument("--archive", type=Path, help="Create a new ZIP instead of installing")
    parser.add_argument("--upgrade", action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Use Python 3.11 or later")
    if args.archive:
        print(pack(args.archive))
    elif args.client:
        print(install(Path.home() if args.user else args.workspace, args.client, args.upgrade))
    else:
        parser.error("Choose codex or claude")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
