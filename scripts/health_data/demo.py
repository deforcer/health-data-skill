"""Build a standalone training project using the same importer as a private archive."""

from contextlib import closing

from . import intake, review
from .core import connect, local, resume, status
from .samples import demo_files

GUIDE = {
    "ru": """# Учебный архив

Все записи вымышлены. Для своих документов создайте отдельный проект.
Откройте эту папку в мастере или укажите её скиллу в чате.

1. В меню 2 найдите «Бета». Сверьте оба результата с оригиналами и датой забора в шапке.
2. Исправьте октябрьский результат на 16 с причиной «учебная проверка». Найдите запись снова и отмените исправление.
3. В меню 3 проверьте дату Delta. Можно ли однозначно определить месяц?
4. Спросите скилл, почему копия сентябрьского отчёта не удвоила результаты и за какие дни есть данные о шагах.
5. Если установлен Poppler, в меню 1 добавьте учебный PDF из incoming/next.

Локальные исправления сохраняются. Чтобы начать заново, создайте демо в другой пустой папке.
""",
    "en": """# Practice archive

All records are invented. Create a separate project for your own documents.
Open this folder in the wizard or give the skill its path in chat.

1. Use menu 2 to find “Бета”. Check both values and the collection date in the heading against the originals.
2. Change the October result to 16 with the reason “practice”. Find it again and undo the change.
3. Use menu 3 to review the Delta date. Can you tell which month it means?
4. Ask the skill why the September copy did not double the results and which days have step data.
5. With Poppler installed, use menu 1 to add the sample PDF from incoming/next.

Local edits persist. To start over, create a demo in another empty folder.
""",
}


def create(folder, language):
    root, db = connect(folder, dict(language=language, report=language), demo=True)
    with closing(db):
        local(root, "incoming", "next", directory=True).mkdir(mode=0o700)
        selected = []
        for name, data in demo_files().items():
            path = local(root, "incoming", *name.split("/"))
            with path.open("xb") as out:
                out.write(data)
            if path.parent == root / "incoming":
                selected.append(path)
        result = review.report(
            intake.ingest(root, db, selected, "synthetic", "practice", "2024-10-21"),
            "synthetic",
            "practice",
        )
        with local(root, "DEMO.md").open("x", encoding="utf-8") as file:
            file.write(GUIDE[language])
        resume(root, db)
        return dict(demo=True, guide="DEMO.md", batch=result, records=status(db)["records"])
