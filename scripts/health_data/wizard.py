"""A first report and source check in a local terminal, without a model session."""

import json
import locale
from contextlib import closing
from datetime import date
from pathlib import Path

from . import demo, documents, intake, records, review
from .core import (
    DB,
    ROOT,
    connect,
    require,
    require_screened,
    resume,
    settings,
    stamp,
    status,
)

MESSAGES = json.loads((ROOT / "references" / "terminal.json").read_text(encoding="utf-8"))
FIELDS = {
    "clinical": ["test", "result", "unit", "sample", "report", "date", "study", "sample_time"],
    "event": ["event", "visit", "date", "scope"],
    "text": ["text", "translation"],
    "device": ["value", "unit", "start", "end"],
}


class Terminal:
    def __init__(self, language):
        self.lang = "ru" if language.lower().startswith("ru") else "en"

    def label(self, key, *args):
        for prefix in ("conflicting header dates for ", "uncertain OCR date for "):
            if key.startswith(prefix):
                return MESSAGES[prefix.strip()][self.lang].format(self.label(key[len(prefix) :]))
        if key not in MESSAGES:
            return review.snippet(key)
        return MESSAGES[key][self.lang].format(*args)

    def say(self, key, *args):
        print(self.label(key, *args))

    def ask(self, key, *args, default=""):
        suffix = f" [{default}]" if default else ""
        return input(self.label(key, *args) + suffix + " > ").strip() or default

    def yes(self, key):
        return self.ask(key).casefold() in ("да", "yes", "y", "д")

    def choose(self, options):
        for n, option in enumerate(options, 1):
            print(n, self.label(option))
        answer = self.ask("choose")
        if answer.isascii() and answer.isdecimal() and 0 < int(answer) <= len(options):
            return options[int(answer) - 1]
        return None

    def preferences(self):
        options = dict(language=self.lang, report=self.lang, ocr="eng")
        if self.lang == "ru":
            try:
                if {"rus", "eng"} <= set(documents.languages()):
                    options["ocr"] = "eng+rus"
            except (ValueError, OSError):
                pass
        self.say("defaults", options["ocr"])
        if self.yes("customize"):
            for key, value in (
                ("report_language", self.lang),
                ("timezone", "UTC"),
                ("ocr", options["ocr"]),
                ("order", "auto"),
                ("decimal", "auto"),
                ("repeats", "flag"),
                ("subject", ""),
            ):
                options["report" if key == "report_language" else key] = self.ask(
                    key, default=value
                )
        return options

    def add(self, root, db, path):
        if not path:
            path = self.ask("file")
        if not path:
            self.say("guide")
            return
        totals = next(intake.inventory(root, db, [path]))["totals"]
        self.say(
            "inventory",
            sum(totals.get(k, 0) for k in set(intake.TYPES.values()) | {"fitbit", "unknown"}),
            totals.get("copies", 0),
            totals.get("changed_names", 0),
            totals.get("unknown", 0),
            totals.get("bytes", 0),
        )
        if not totals:
            return
        if totals.get("pdf") or totals.get("image"):
            prefs = settings(db)
            check = documents.doctor(prefs["ocr"], prefs["timezone"])
            if check["actions"]:
                self.say("tools", prefs["ocr"])
                for message in check["actions"]:
                    print(message)
        if not self.yes("consent"):
            self.say("stopped")
            return
        source = self.ask("source", default="local")
        batch = stamp()
        result = review.report(
            intake.ingest(root, db, [path], source, batch, date.today().isoformat()), source, batch
        )
        resume(root, db)
        self.say(
            "added",
            result["new_documents"],
            result["copies"],
            sum(result["added"].values()),
            result["skipped"],
            result["warnings"],
            result["review_documents"],
        )
        for key, count in result["added"].items():
            print(self.label(key), count)
        for key, span in result["periods"].items():
            print(self.label(key), span["first"], "–", span["last"])

    def inspect(self, root, db, queue):
        if queue:
            page = review.queue(db, snippets=True, root=root)
            items = page["items"]
            more = page["next_offset"] is not None
        else:
            matches = list(records.search(db, self.ask("query"), limit=10))
            more = bool(matches and matches[-1].get("more"))
            items = matches[:-1] if more else matches
        if not items:
            self.say("empty")
            return
        for n, item in enumerate(items, 1):
            reasons = ", ".join(self.label(i) for i in item["issues"])
            detail = item.get("fragment", item.get("owner_header"))
            if detail is None:
                d = item.get("data", {})
                detail = review.snippet(
                    " ".join(
                        d.get(k, "")
                        for k in (
                            "day",
                            "test",
                            "result",
                            "event",
                            "metric",
                            "value",
                            "unit",
                            "text",
                        )
                    ).strip()
                )
            print(
                n,
                self.label(item["kind"]),
                review.snippet(item.get("locator", "")),
                detail,
                reasons,
            )
        if more:
            self.say("more")
        selected = self.ask("choose")
        if (
            not selected.isascii()
            or not selected.isdecimal()
            or not 1 <= int(selected) <= len(items)
        ):
            return
        item = items[int(selected) - 1]
        if "id" not in item:
            self.say("advanced", item.get("document", item.get("selection")))
            print(", ".join(self.label(a) for a in item["actions"]))
            return
        rid = item["id"]
        ref = records.evidence(root, db, rid)
        self.say(
            "evidence",
            rid,
            ref["original"],
            review.snippet(ref["locator"]),
            review.snippet(ref["raw"]),
        )
        for key in FIELDS[ref["kind"]]:
            if ref["data"].get(key):
                print(self.label(key), review.snippet(ref["data"][key]))
        for entries in ref["data"].get("date_sources", {}).values():
            for entry in entries:
                self.say(
                    "heading", *(review.snippet(entry[k]) for k in ("label", "value", "locator"))
                )
        if item.get("state") == "version":
            self.say("advanced", item["document"])
            return
        actions = ["correct"]
        if item["issues"] and not item.get("acknowledged"):
            actions.append("acknowledge")
        if records.live_edits(db, rid):
            actions.append("undo")
        action = self.choose(actions)
        if not action:
            return
        if action == "correct":
            field = self.choose(FIELDS[ref["kind"]])
            if not field:
                return
            value = self.ask("replacement")
            if not value:
                return
        reason = self.ask("reason")
        if not reason:
            return
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = records.evidence(root, db, rid)
            require(current == ref, self.label("changed"))
            if action == "correct":
                records.correct(db, rid, {field: value}, reason)
            elif action == "undo":
                records.undo_edit(db, rid, reason)
            else:
                records.acknowledge(db, rid, reason)
        resume(root, db)
        self.say("saved", rid)

    def run(self, root, db, path):
        overview = status(db)
        if overview["needs_refresh"] or overview["needs_reindex"]:
            self.say("upgrade" if overview["needs_refresh"] else "reindex")
            if not self.yes("retry"):
                if overview["needs_refresh"]:
                    return
            else:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    for _ in intake.refresh(root, db):
                        pass
                resume(root, db)
        require_screened(db)
        self.say("local", sum(status(db)["records"].values()))
        practice = overview["demo"]
        if practice:
            self.say("practice")
        if path:
            self.add(root, db, path)
        while True:
            choice = self.ask("demo_menu" if practice else "menu")
            if choice == "1":
                self.add(root, db, root / "incoming" / "next" / "report.pdf" if practice else None)
            elif choice in ("2", "3"):
                self.inspect(root, db, choice == "3")
            else:
                return


def start(folder, path, language):
    if not folder and not language:
        answer = input("1 Русский    2 English    Enter / ↵ Exit > ").strip()
        if answer not in ("1", "2"):
            return
        language = "ru" if answer == "1" else "en"
    terminal = Terminal(language or locale.getlocale()[0] or "en")
    if not folder:
        choice = terminal.choose(["try_demo", "open", "help"])
        if choice == "help":
            terminal.say("guide")
            terminal.ask("return")
            return
        if not choice:
            return
        if choice == "try_demo":
            folder = terminal.ask("demo_folder", default=str(Path.home() / "Health Demo"))
            destination = Path(folder).expanduser()
            if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
                terminal.say("occupied")
                terminal.ask("return")
                return
            demo.create(folder, terminal.lang)
        else:
            folder = terminal.ask("folder")
            if not folder:
                return
    existing = (Path(folder).expanduser() / DB).is_file()
    init = None
    if not existing:
        terminal.say("privacy")
        if not terminal.yes("create"):
            return
        init = terminal.preferences()
    root, db = connect(folder, init)
    with closing(db):
        if existing:
            terminal = Terminal(language or settings(db)["language"])
            terminal.say("privacy")
        else:
            resume(root, db)
        terminal.run(root, db, path)
