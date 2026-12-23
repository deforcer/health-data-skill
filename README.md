# Health Data Skill

### Русский

Health Data Skill помогает собрать анализы, выписки, данные о сне и активности в личном архиве на компьютере. Спросите у Codex или Claude Code, как менялся показатель, и откройте страницу или строку с исходным результатом. Начать можно с одного документа, без часов и подписки на облачный проект.

Скилл покажет спорные записи и состав пакета для ChatGPT, Claude, Perplexity или другого проекта. Исправления можно отменить. Вы проверяете файлы и загружаете их сами. В чате общайтесь на удобном языке. Для работы без модели есть [мастер первого запуска](references/commands.md#first-use) на русском и английском. [Установка и зависимости для Windows, macOS и Linux](references/setup.md) · [Что проверено](VERIFICATION.md).

**Попробуйте без личных документов.** Нужен Python 3.11 или новее. Распакуйте ZIP и откройте `start.command` на Mac или `start.cmd` в Windows. В Linux запустите `sh start.command`. Выберите русский язык, затем пункт 1. В учебном архиве выберите пункт 2 и найдите «Бета». После установки в чате вызовите `$health-data-skill` в Codex или `/health-data-skill` в Claude Code и попросите «Создай демо в новой папке и покажи, как менялась Бета. Укажи даты и строки источников».

### English

Health Data Skill helps you organize reports, clinical notes, sleep and activity data in a personal archive on your computer. Ask Codex or Claude Code how a measurement changed and open the page or row behind the result. Start with one document, without a wearable or cloud project subscription.

The skill flags records for review and previews the package for ChatGPT, Claude, Perplexity or another project. You can undo corrections. You review and upload the files yourself. Chat in your preferred language or use the [first-run wizard](references/commands.md#first-use) in Russian or English without a model. [Setup and dependencies for Windows, macOS and Linux](references/setup.md) · [What has been verified](VERIFICATION.md).

**Try it without personal documents.** You need Python 3.11 or later. Extract the ZIP and open `start.command` on macOS or `start.cmd` on Windows. On Linux run `sh start.command`. Choose English, then option 1. In the demo, choose 2 and search for “Бета”. After installation, invoke `$health-data-skill` in Codex or `/health-data-skill` in Claude Code and ask “Create a demo in a new folder. Show how Бета changed, including dates and source rows.”

## Start with one report

1. Download this repository or the installable skill ZIP and extract it. Open a terminal in the folder containing install.py. You can also ask your client to follow [the setup guide](references/setup.md) for your operating system.
2. Check for Python 3.11 or later. Run one of the following commands. For Windows use the interpreter from [Windows setup](references/setup.md#windows-10-or-11). For a single workspace, replace `--user` with `--workspace "path to workspace"`.
3. Open a new session and invoke `$health-data-skill` in Codex or `/health-data-skill` in Claude Code. Choose a separate folder for your archive. The skill does not need your legal name or account password.

| Client | Install for your user account |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `python3 -I install.py codex --user` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `python3 -I install.py claude --user` |

Try asking “I have a lab report. Show me what will stay on disk and how to count the files before you read any results.”

Choose option 2 at startup to reopen an extracted demo or create a separate private project. The wizard previews file counts, asks before copying, and lets you find, check and correct a record. For a direct start, run `python3 -I scripts/health.py wizard "PROJECT" "INPUT" --language en` with your actual paths. Use `--language ru` for Russian. The [practice walkthrough](references/commands.md#practice-without-personal-files) needs no add-ons unless you try the extra PDF.

**Upgrading an existing archive** preserves corrections. Check `status "PROJECT" --brief`. Older projects can need `refresh` for ownership checks or improved date and table extraction. Review old releases separately. See [setup](references/setup.md#upgrade-an-existing-project).

The [command guide](references/commands.md) also works directly in a terminal. The local helpers use Python and SQLite. Poppler handles PDFs. Tesseract and language packs handle scans and photos. Named time zones need IANA data, provided by the system or the tzdata package. Check your environment with `python3 -I scripts/health.py doctor --check --ocr eng --timezone Europe/Paris`.

## Optional updates

From a separate clean Git checkout of this repository, run `python3 -I update.py codex --user` to check an existing installation. Add `--apply` to install a matching published commit. Substitute `claude` for Claude Code. [Update safeguards and scheduling](references/setup.md#optional-updates) cover Git installations and installer receipts. Nothing is scheduled by default. Ordinary health commands do not check the network.

## Explore and update

| Ask the skill | What to expect |
| --- | --- |
| “Where can I download my history?” | A [source walkthrough](references/get-your-data.md) tailored to your app. Supported input layouts vary. |
| “Show every result for this test with dates and source rows.” | A chronological list with original terms, reference intervals where present and unresolved date counts. |
| “I have the same report twice. Which records are repeated?” | File hashes, intake origins and a separate choice about grouping equal results. |
| “They corrected my report. What changed?” | A comparison by source row and a choice to replace the previous version, keep both or skip the new file. |
| “What would you include in this package?” | A preview with document IDs, page numbers, dates, exclusions, warnings and verified file sizes. |
| “Which months lack sleep records?” | Observed days, gaps and changes of source within your requested period. |
| “Add this export. The new phone may only have recent data.” | A comparison with your active full export before replacement. |
| “What do I replace in my Claude project?” | A local set of files and exact changes relative to the last upload you confirmed. |

See the [data model and supported layouts](references/method.md) and [compatibility matrix](VERIFICATION.md). Parser tests use generated records. Support for one layout does not imply support for all versions of an app or provider.

## Privacy and limitations

Keep originals outside the checkout, client configuration and installation folders. Work in a private location. The helper does not encrypt the archive. Local commands work without a network connection. Your AI client may send prompts, command output and selected excerpts to its provider. You can run inventory locally and share only counts. Never submit personal files in examples, issue reports or pull requests.

Export is optional. [Destination profiles](references/profiles.json) cover ChatGPT Projects starting at Go, Claude Projects, Perplexity Projects and custom limits. Review text, dates, comments and visible identifiers in PDF pages before sharing. Only you change cloud files. The skill does not provide backups, account login, diagnosis or treatment advice.

## Development

The [specification](SPEC.md) defines version 1.0. Run the synthetic suite and build a ZIP from the explicit distribution list with Python 3.11+.

```sh
python3 -I -B tests/check_local.py
python3 -I -B tests/check_local.py --full --large --timezone America/New_York
python3 -I install.py --archive health-data-skill.zip
python3 -I -B tests/package_demo.py health-data-demo.zip --language en
```

Verification runs locally without GitHub Actions. The separate demo packager always creates new examples in a temporary directory. It accepts no source archive. See [verification notes](VERIFICATION.md) for the opt-in client checks and open acceptance items.

[MIT license](LICENSE)
