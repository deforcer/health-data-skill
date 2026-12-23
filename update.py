"""Opt-in update from a clean local checkout matching the published main branch."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import install

ORIGINS = {
    "git@github.com:deforcer/health-data-skill.git",
    "https://github.com/deforcer/health-data-skill.git",
    "https://github.com/deforcer/health-data-skill",
}


def git(path, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    job = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(path), *args],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=90,
    )
    if job.returncode:
        raise ValueError(f"Git {args[0]} failed. Check access and the local branch history.")
    return job.stdout.decode("utf-8", "replace").strip()


def clean_main(path):
    if not install.checked(path / ".git").is_dir():
        raise ValueError("Use a regular Git checkout of the skill as the update source.")
    if git(path, "remote", "get-url", "origin") not in ORIGINS:
        raise ValueError("Unexpected origin. Use the official health-data-skill repository.")
    if git(path, "symbolic-ref", "--short", "HEAD") != "main":
        raise ValueError("Select the main branch before updating.")
    if git(path, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Local changes detected. Update stopped.")
    return git(path, "rev-parse", "--verify", "HEAD")


def published(path):
    result = git(path, "ls-remote", "--heads", "origin", "refs/heads/main").split()
    if (
        len(result) != 2
        or result[1] != "refs/heads/main"
        or not re.fullmatch("[0-9a-f]{40}", result[0])
    ):
        raise ValueError("Cannot verify published main.")
    return result[0]


def sync(workspace, client, apply=False):
    source = install.BASE
    target = install.destination(workspace, client)
    if not target.is_dir() or target == source or (target / "health.sqlite3").exists():
        raise ValueError("Choose a separate, existing skill installation.")
    head = clean_main(source)
    checkout = install.checked(target / ".git").is_dir()
    if checkout:
        old = clean_main(target)
        if old != head:
            git(source, "merge-base", "--is-ancestor", old, head)
        same = old == head
    else:
        same = install.managed_files(target) == install.payload()
    if published(source) != head:
        raise ValueError("Local source and published main differ. Update stopped.")
    if same:
        return "current", head
    if not apply:
        return "available", head
    if clean_main(source) != head:
        raise ValueError("Source changed during update.")
    if checkout:
        # Only the audited local commit may be installed. Never pull a moving branch.
        git(target, "fetch", "--no-tags", "--no-recurse-submodules", str(source), head)
        if clean_main(target) != old:
            raise ValueError("Installation changed during update.")
        git(target, "merge", "--ff-only", "--no-overwrite-ignore", head)
        if clean_main(target) != head:
            raise ValueError("Update verification failed.")
    else:
        install.install(workspace, client, True)
        if install.managed_files(target) != install.payload():
            raise ValueError("Update verification failed.")
    return "updated", head


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=install.CLIENTS)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--user", action="store_true")
    group.add_argument("--workspace", type=Path)
    parser.add_argument("--apply", action="store_true", help="Apply a verified update")
    parser.add_argument("--quiet", action="store_true", help="Stay silent if already current")
    args = parser.parse_args()
    state, head = sync(Path.home() if args.user else args.workspace, args.client, args.apply)
    if state != "current" or not args.quiet:
        print(state, head)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
