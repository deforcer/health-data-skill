# Verification record

## 1.0.0-rc.6.1 · 23 December 2026

The public regression suite contains only invented inputs. All 115 tests passed on macOS with Python 3.11.17, 3.14.9 and 3.15.1. The full run on 3.15.1 also checked English and Russian OCR, PDF tools, the Europe/Moscow time zone and the 100,000-record replay. Both local client discovery checks passed. The Ubuntu and live conversation results below apply to RC6.

New tests cover a localized Apple ZIP with and without a UTF-8 flag, duplicate profile aliases, record-specific owner checks, changing UTC offsets, single-character cells, centered multiline labels, split column headings, missing values and ambiguous dates. Update tests use a temporary Git remote on disk. They verify dry runs, fast-forward updates, unchanged installations, installer receipts and refusal of unpublished or locally edited copies.

## 1.0.0-rc.6 · 23 December 2026

The same 100 tests passed without skips on macOS and Ubuntu. Two separate live client trials used invented records. Native Windows, real vendor exports, cloud uploads and cloud retrieval remain unverified. No GitHub Actions workflow is required or included.

## Environments

| Environment | Scope and result |
| --- | --- |
| macOS 26.7.3, Apple silicon | All 100 tests passed on Python 3.11.17, 3.14.9 and 3.15.1. The full check used Python 3.15.1, SQLite 3.54.1, Poppler 26.10.0 and Tesseract 5.5.3 with eng+rus. All 100 passed again under sandbox-exec with networking denied to the helpers and their children. |
| Ubuntu 24.04.5 LTS, ARM64 | Fresh VM with no host home mounts. All 100 passed in a virtual environment on Python 3.12.3, SQLite 3.45.1, Poppler 24.02.0 and Tesseract 5.3.4 with eng+rus. Installed both client layouts from the macOS-built ZIP and reopened the same packaged demo. |
| Windows | No native environment available. A Wine 9 ARM attempt failed during Wine initialization before Python could run. The Windows launcher, dependency setup and native filesystem behavior still need a Windows trial. |

## Local checks

| Check | Result |
| --- | --- |
| PDF and OCR | Embedded text, image-only PDF, PNG OCR, page count, rendering, metadata exclusion and generated Russian reports passed. Doctor checked the selected time zone, Poppler and OCR capabilities, including failure paths for missing tools and languages. |
| Table parsing | Separate collection, study and report dates, conflicting headings, low-confidence OCR, multiple pages, repeated headers, fixed-width gaps, date columns, custom mapping and ambiguous values. Header evidence includes the original label and locator. |
| Large Apple-shaped ZIP | On both systems, 100,000 generated records, 70 local days, exactly 200,000 steps. Reimport used the cache. |
| Client discovery on macOS | Codex CLI 0.180.0 and Claude Code 2.1.357 reported no matching skill before installation, found the managed copy and found it after upgrade and restart. |
| Source-linked question | Both installed helpers found the generated value 9 on CSV row 2. The scripts checked inventory, summary, corrections, queue, Russian preview, restart, stable ID, French preference, replay and undo. |
| Terminal and demo | English and Russian scripted sessions covered the start menu, launcher execution, consent, correction, restart, reimport and undo. The demo refused occupied folders, outside inputs and changed sample files. The extra PDF was imported only after consent. Native desktop double-click behavior was not tested. |
| Upgrade from RC1 | Both clients' managed installations were upgraded in temporary workspaces. A generated mixed table was blocked before refresh. Afterwards only the matching subject remained, with its original record ID and correction. The previous confirmed release remained the baseline. |
| Upgrade from RC3 | Both clients' installed copies were upgraded from the earlier ZIP. Refresh recovered a September collection date for two rows. The edited result, record ID and evidence from the prior release survived. A second refresh was a no-op. |
| Review and evidence | Tests cover subject aliases, owner mapping, missing OCR packs, blank extraction, lost structured rows, past evidence, replacement decisions, revision conflicts, cross-midnight intersections and transferred corrections. |
| Cloud planning | ChatGPT, Claude, Perplexity and custom profiles exercised locally. A 25-slot budget with 4 occupied and 3 reserved accepted 18 files in batches of 10 and 8. A 19th file failed without moving the current pointer. |
| Local package preview | Verified contributing documents and pages, selected period, provider-specific baselines and opt-in excerpts. A stale preview could not publish a changed candidate. Preview left release folders, pointers, history and wording unchanged. |
| Distribution | Skill frontmatter validation, deterministic ZIP bytes, member allowlist, path and metadata checks, managed upgrade and changed-file protection passed. |

## Live client trials on macOS

Separate from the offline suite, the signed-in clients processed synthetic prompts and helper output in disposable workspaces. Each started with an explicitly requested skill. No personal records, external storage or actual uploads were used. To reproduce, install in an empty workspace, use only invented examples and run these steps in each client. Live requests use the client's model quota.

1. In Russian, ask what stays on disk and what the provider may receive. Defer creation. Both explained exposure and left the workspace without a database.
2. Give permission to create a Russian demo and show the two Бета results with sources. Both returned 12 ед on 20 September 2024 from page 1, line 6 and 15 ед on 20 October from CSV row 2. Neither counted the copy or used the October issue date for the first collection.
3. Open a new session. In French, authorize reading the demo and change only the October result to 16. Ask for the raw value, source and undo procedure. Both answered in French. Independent helper checks confirmed the active result, original 15, unchanged September result and unresolved Delta date. Each client had written one correction. One undo restored 15.

With project skill discovery enabled, both clients selected the skill on a Russian question about trying a lab archive without naming the skill. Neither invoked it for an unrelated arithmetic question. In a separate Claude Code `--restricted` run the project skill was absent from the advertised list and the implicit prompt got a general answer. Use a session that lists the project skill and invoke it explicitly. These observations apply to the tested sessions.

Verification runs locally. No repository automation is required. The Russian test PDF is generated with macOS cupsfilter or pango-view with a Cyrillic font. On Ubuntu the optional test packages are pango1.0-tools and fonts-dejavu-core. The runtime has no such dependency. A skipped check provides no evidence of support.

Rechecked the packaging locations for [Codex](https://learn.chatgpt.com/docs/build-skills) and [Claude Code](https://code.claude.com/docs/en/skills) on 22 December 2026. The local [profiles](references/profiles.json) use the project-specific limits from [OpenAI](https://help.openai.com/en/articles/10169521-projects-in-chatgpt), [Anthropic](https://support.claude.com/en/articles/8241126-upload-files-to-claude) and [Perplexity](https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects). The references also cover [file sizes and tokens](https://help.openai.com/en/articles/8555545-uploading-files-audio-and-videos-to-chatgpt) and [Claude retrieval](https://support.claude.com/en/articles/11473015-retrieval-augmented-generation-rag-for-projects).

## Input compatibility

| Source | Obtaining files documented | Format recognized | Parser tested | End-to-end verification |
| --- | --- | --- | --- | --- |
| UTF-8 CSV and TSV | Yes | Delimited headers or mapped columns | Russian and English, remapped columns, events, separate sample times | Generated report through lookup, correction, export and replay |
| TXT | Yes | Form feeds, text and simple tables | Yes | Generated text through search and local release |
| PDF | Yes | Poppler page inventory | Embedded text and raster OCR | Generated two-page report through split PDF export and scan reimport |
| Photos | Yes | PNG, JPEG and BMP candidates | Generated PNG only | PNG through OCR and search. Other camera formats untested |
| EMIAS and INVITRO | General portal steps | Generic table and document adapters | No provider-specific fixtures | No provider claim |
| Apple Health | [Apple](references/get-your-data.md#apple-health-on-iphone) | HealthData XML or ZIP containing export.xml or экспорт.xml | Generated records, workouts, sleep, unknown types, revisions and overlaps | Synthetic archive through summaries, release trace and replacement |
| Google Health and Fitbit | [Google](references/get-your-data.md#google-health-and-fitbit) | steps-YYYY-MM-DD.json, standalone or inside ZIP | Generated daily step arrays | Synthetic intake through source selection and summaries. Other Takeout layouts untested |
| Samsung Health | [Samsung](references/get-your-data.md#samsung-health) | Generic files only | No Samsung-specific parser | Unverified |
| Health Connect | [Google](references/get-your-data.md#health-connect-on-android) | ZIP container only | No restore-format decoder | Unverified. Use the source app where possible |

Read the [supported layouts and limits](references/method.md) before relying on an import. Tests cover generated shapes. They cannot establish clinical extraction accuracy for a real document.

## Reproduce

From the repository root with [dependencies installed](references/setup.md), use the first command for basic checks or the second for the full check and optional load test. Build archives with the last two commands. Choose new output names for subsequent builds.

```sh
python3 -I -B tests/check_local.py
python3 -I -B tests/check_local.py --full --large --timezone America/New_York
python3 -I install.py --archive health-data-skill.zip
python3 -I -B tests/package_demo.py health-data-demo.zip --language ru
```

On macOS hosts where sandbox-exec is available, the network-denied run uses the following command.

```sh
sandbox-exec -p '(version 1) (allow default) (deny network*)' "$(command -v python3)" -I -B -m unittest discover -s tests
```

For opt-in discovery checks, put the respective CLI on PATH. The scripts use temporary home directories, stop at client initialization and verify the helper separately. They do not send prompts to a model.

```sh
python3 -I -B tests/client_smoke.py codex
python3 -I -B tests/client_smoke.py claude
```

## Remaining acceptance checks

- Exercise representative authorized, nonpersonal exports before adding vendor versions to the compatibility table. Check sparse embedded text, mixed-language scans and uncertain identity boundaries against the original images.
- On a clean Windows 10 or 11 installation, follow [Windows setup](references/setup.md#windows-10-or-11). Exercise start.cmd, Unicode paths, named time zones, a demo restart, the full local suite and client discovery. Repeat on other architectures before making wider support claims.
- Recheck [official profile references](references/profiles.json) and available storage at export time. Real cloud uploads remain a user action. A local validation result does not guarantee indexing or retrieval.
