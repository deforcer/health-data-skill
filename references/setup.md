# Installation and dependency checks

Start with a local copy of the skill. In the folder containing install.py, ask your client to run the commands for your system or run them in a terminal. The installer copies an explicit file list. It does not install dependencies, create data folders, log in or change global settings. Use a workspace outside the downloaded skill and a separate private folder outside either installation. Select a location with appropriate OS access controls. These files are not encrypted.

## What you need

| Capability | Dependency | If unavailable |
| --- | --- | --- |
| Local archive, text, CSV, Apple XML, Fitbit JSON, ZIP, summaries and releases | Current patched Python 3.11+ with sqlite3, XML and zlib. Use SQLite 3.38+ with JSON functions. No pip package required for UTC. | Install a supported full Python distribution. |
| Named time zones and daylight saving | OS IANA database or [tzdata](https://docs.python.org/3/library/zoneinfo.html#data-sources) 2024.1+ in the same interpreter | Install current tzdata or use UTC explicitly if appropriate. Leave uncertain source zones unresolved. |
| PDF pages, embedded text and PDF attachments | Poppler utilities pdfinfo, pdftotext and pdftoppm. Target 22.02+ | Ask for TXT or CSV. Retry originals after setup. |
| JPG, PNG, BMP and scanned PDFs | [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) 5.x with appropriate traineddata. PDFs also need Poppler | Request a text export, choose installed languages, or revisit skipped pages after installing packs. |
| Skill discovery | [Codex](https://developers.openai.com/codex/skills/) or [Claude Code](https://code.claude.com/docs/en/skills) with skills enabled | Use the same CLI locally. Model-assisted conversation requires a working client. |

Only install components you need. The examples below use English and Russian OCR. Substitute the languages of your sources. Use trusted executable locations on PATH. Restart the client after PATH changes. Never download dependencies into an archive of health records.

## First local run

Extract the whole ZIP. With Python ready, open start.command on macOS or start.cmd on Windows. On Linux use `sh start.command` from the extracted folder. Choose your language and press 1 to create an example in a new folder, or 2 to open a project. With a separate demo ZIP, extract it first and use option 2 to select the folder containing DEMO.md. Keep its subfolders together. The local wizard runs without a client or login.

If a launcher is unavailable, run `python3 -I scripts/health.py wizard` in your checked environment. Follow your system's security prompts. The Mac launcher looks for a recent Homebrew Python before using PATH. The Windows launcher prefers the health-tools virtual environment below, then py -3, then python. To use conda, run `python -I scripts/health.py wizard` from its activated terminal.

## Local diagnostic

Run `python3 -I scripts/health.py doctor --check --ocr eng+rus --timezone Europe/Paris` from the extracted skill. Windows users can substitute the command below. No project or personal documents are needed. The check creates a synthetic report and a disposable SQLite project, verifies PDF text and rendering with Poppler if present, and exercises Tesseract with the requested language packs. Without Poppler, the OCR probe only checks that the engine can process a blank test image.

Read `checks` for pass, unavailable or failed. The `ready` flag and process exit status describe the required features only. By default these are the core workflow and selected time zone. Add `--require pdf ocr` to require both optional tools. Missing requirements return exit code 2. Run doctor again after following the suggested actions. It never installs dependencies.

## macOS

With [Homebrew](https://formulae.brew.sh/formula/poppler) installed, these commands include the [additional OCR languages](https://formulae.brew.sh/formula/tesseract-lang).

```sh
brew install python poppler tesseract tesseract-lang
python3 -I scripts/health.py doctor --ocr eng+rus --timezone Europe/Paris
```

## Ubuntu 24.04+ and Debian 12+

```sh
sudo apt update
sudo apt install python3 python3-venv tzdata poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-rus
python3 -I scripts/health.py doctor --ocr eng+rus --timezone Europe/Paris
```

For other Linux distributions, use the distribution packages providing those executables and language data. Check `python3 --version` first. Some older distributions ship Python below 3.11. Install a supported interpreter separately, leaving the system Python in place. If zone data is missing, use a separate virtual environment and run `python -m pip install tzdata` inside it.

## Windows 10 or 11

Use PowerShell with a current [Python for Windows](https://www.python.org/downloads/windows/) and the Python launcher. Use the virtual environment interpreter in all subsequent commands. This works without changing PowerShell execution policy.

```powershell
py -3 -m venv "$HOME\health-tools"
& "$HOME\health-tools\Scripts\python.exe" -m pip install -r requirements.txt
& "$HOME\health-tools\Scripts\python.exe" -I scripts\health.py doctor --check --timezone Europe/Paris
```

For PDF and OCR support, one option is a separate conda environment with [Poppler](https://anaconda.org/conda-forge/poppler) and [Tesseract](https://anaconda.org/conda-forge/tesseract). Run from a conda-enabled terminal. This environment replaces the virtual environment in the example above.

```powershell
conda create -n health-tools -c conda-forge python=3.12 poppler tesseract pip
conda activate health-tools
python -m pip install -r requirements.txt
tesseract --list-langs
python -I scripts\health.py doctor --ocr eng+rus --timezone Europe/Paris
```

Check that all three Poppler executables are available. For missing languages, obtain the corresponding traineddata files from the [Tesseract project](https://github.com/tesseract-ocr/tessdata_fast) and place them in the tessdata directory printed by `tesseract --list-langs`. Alternatively point TESSDATA_PREFIX to a dedicated directory containing all requested packs. Use `eng` alone if that matches your documents. On WSL, install both client and tools on the Linux side and use Linux paths.

## Install into one client

Use the Python interpreter you checked above. Replace `python3` below with `python` in an activated environment or the full PowerShell invocation above. Run one command for the desired client.

```sh
python3 -I install.py codex --user
python3 -I install.py claude --user
```

For a single workspace, substitute `--workspace "path to an existing workspace"` for `--user`. Codex discovers .agents/skills/health-data-skill and Claude Code discovers .claude/skills/health-data-skill. Open a fresh session in that workspace. Try `$health-data-skill` in Codex or `/health-data-skill` in Claude Code. If a custom interpreter is needed, tell the client its path. To update a managed installation, rerun the installer from a fresh download with the same destination and `--upgrade`. Changed files block replacement. The installer never upgrades private projects.

Run `doctor --check` from the installed folder with your OCR languages and time zone. Inspect the actions array, then test a synthetic report before sharing personal information. Machine-readable commands are in [commands.md](commands.md).

## Optional updates

Use Git and Python 3.11+ from a trusted, separate local clone of [the skill repository](https://github.com/deforcer/health-data-skill). The source must be on a clean main branch with the same commit as the published main. The updater contacts that Git remote only when explicitly run. It never fetches a newer source into the development folder. A ZIP extraction alone can still use the manual `install.py --upgrade` workflow.

```sh
python3 -I update.py codex --user
python3 -I update.py codex --user --apply
```

Replace `codex` with `claude` or `--user` with `--workspace "path to the workspace"` as needed. The first command checks only. The second applies a verified change. Both report the commit. A network failure, an unpublished local commit or conflicting edits stop the update. A Git installation must be a second clean main checkout of the same repository and can only move forward. An installer-managed copy must match every file in its installation receipt. Use a fresh session to load the updated instructions.

No schedule is created. For optional automation, run the second command with `--quiet` from a scheduler of your choice, using absolute paths to Python and the source checkout's update.py. An unchanged installation exits silently. Each run still requires a matching local source commit. No personal project path, medical file, model session or GitHub Actions workflow is needed. The updater does not open a health archive or run a refresh.

## Upgrade an existing project

After upgrading, use `status "PROJECT" --brief` to check needs_reindex for older report and ZIP extractions. With approval, use `refresh "PROJECT"` to pick up table heading dates, updated layouts and localized Apple filenames. A large ZIP can take time and substantial disk space. Inspect the review queue before rebuilding local packages. The refresh retains existing corrections and blocks replacement if a corrected source fragment would change.

Use the managed installer with `--upgrade` for each client and restart it. Keep the private project in its original location. Run `status "PROJECT" --brief`. A positive needs_refresh means the project contains records indexed before the current ownership checks. Run `refresh "PROJECT"` with the new helper. The wizard also offers this step. If a dependency is missing, restore the required tools or language packs and retry.

Review skipped rows and unresolved ownership with `queue`. Earlier releases stay on disk and can include data outside the current selection. Review old upload folders and rebuild before sharing. The helper leaves the last user-confirmed upload unchanged. Use this version for subsequent writes to the project. Older helpers cannot interpret the new history entries.
