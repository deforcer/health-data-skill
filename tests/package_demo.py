"""Package only a newly generated practice archive. Never take a source project."""

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from health_data import demo
from health_data.core import DB, digest
from health_data.samples import demo_files


def pack(output, language="en"):
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp) / "Health Demo"
        demo.create(project, language)
        members = ["DEMO.md", "RESUME.md", DB, "releases/"]
        files = ["incoming/" + name for name in demo_files()]
        members.extend(files)
        members.extend(
            sorted({"originals/" + digest(project / f) for f in files if f.count("/") == 1})
        )
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in members:
                archive.write(project / name, project.name + "/" + name)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() or len(archive.namelist()) != len(members):
            raise ValueError("Invalid demo archive")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--language", choices=["ru", "en"], default="en")
    args = parser.parse_args()
    print(pack(args.output, args.language))
