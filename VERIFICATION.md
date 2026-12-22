# Verification record

22 December 2026 · 1.0.0-rc.3 · Synthetic inputs only

The local workflows are implemented. The release candidate has passed the checks below. Live model interaction, real vendor exports, cloud acceptance and the non-macOS environments remain unverified.

## Executed on macOS 26.7.3, Apple silicon

| Check | Result |
| --- | --- |
| Python 3.11.17, 3.14.9 and 3.15.1 | All 72 tests passed on each interpreter with no skips. |
| Network denied by macOS sandbox-exec | All 72 tests passed on Python 3.15.1 including child processes. |
| Poppler 26.10.0 and Tesseract 5.5.3 | Embedded PDF text, image-only PDF, PNG OCR, page count, raster output and metadata exclusion passed. English OCR and a generated Russian report with rus+eng passed. The Russian PDF fixture uses macOS cupsfilter in a temporary folder. |
| Large Apple-shaped ZIP | 100,000 generated records, 70 local days, exactly 200,000 steps. Reimport used the cache. |
| Codex CLI 0.179.0 | Client reported no matching skill in an empty workspace, then found the managed installation and found it again after upgrade and restart. |
| Claude Code 2.1.355 | Same sequence using the client's command discovery response. |
| Source-linked question | Both installed helpers found the generated value 9 on CSV row 2. The scripts checked inventory, summary, corrections, queue, Russian preview, restart, stable ID, French preference, replay and undo. |
| Terminal | English and Russian scripted sessions checked first run, local consent, inspection, correction, restart, reimport and undo. Declining creation or import left no patient records. |
| Upgrade from RC1 | Both clients' managed installations were upgraded in temporary workspaces. A generated mixed table was blocked before refresh. Afterwards only the matching subject remained, with its original record ID and correction. The previous confirmed release remained the baseline. |
| Review and evidence | Tests cover subject aliases, owner mapping, missing OCR packs, blank extraction, lost structured rows, past evidence, replacement decisions, revision conflicts, cross-midnight intersections and transferred corrections. |
| Cloud planning | ChatGPT, Claude, Perplexity and custom profiles exercised locally. A 25-slot budget with 4 occupied and 3 reserved accepted 18 files in batches of 10 and 8. A 19th file failed without moving the current pointer. |
| Local package preview | Verified contributing documents and pages, selected period, provider-specific baselines and opt-in excerpts. A stale preview could not publish a changed candidate. Preview left release folders, pointers, history and wording unchanged. |
| Distribution | Skill frontmatter validation, deterministic ZIP bytes, member allowlist, path and metadata checks, managed upgrade and changed-file protection passed. |

The two client checks launch real discovery protocols with isolated temporary home directories. They do not send prompts to a model. The helpers run directly under the test harness. No client account, cloud project or remote upload was tested. Discovery does not establish that a model will select the correct skill or interpret evidence correctly.

The [CI workflow](.github/workflows/check.yml) targets macOS, Windows and Ubuntu 24.04 with Python 3.11 and 3.14. It has not been run remotely. Native Windows, WSL, Ubuntu, Debian, other Linux distributions, alternate Poppler builds and conda installation remain unverified. The macOS fixture generator is optional and only used in tests. A skipped check provides no evidence of support.

Rechecked the packaging locations for [Codex](https://learn.chatgpt.com/docs/build-skills) and [Claude Code](https://code.claude.com/docs/en/skills) on 22 December 2026. The local [profiles](references/profiles.json) use the project-specific limits from [OpenAI](https://help.openai.com/en/articles/10169521-projects-in-chatgpt), [Anthropic](https://support.claude.com/en/articles/8241126-upload-files-to-claude) and [Perplexity](https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects). The references also cover [file sizes and tokens](https://help.openai.com/en/articles/8555545-uploading-files-audio-and-videos-to-chatgpt) and [Claude retrieval](https://support.claude.com/en/articles/11473015-retrieval-augmented-generation-rag-for-projects).

## Input compatibility

| Source | Obtaining files documented | Format recognized | Parser tested | End-to-end verification |
| --- | --- | --- | --- | --- |
| UTF-8 CSV and TSV | Yes | Delimited headers or mapped columns | Russian and English, remapped columns, events, separate sample times | Generated report through lookup, correction, export and replay |
| TXT | Yes | Form feeds, text and simple tables | Yes | Generated text through search and local release |
| PDF | Yes | Poppler page inventory | Embedded text and raster OCR | Generated two-page report through split PDF export and scan reimport |
| Photos | Yes | PNG, JPEG and BMP candidates | Generated PNG only | PNG through OCR and search. Other camera formats untested |
| EMIAS and INVITRO | General portal steps | Generic table and document adapters | No provider-specific fixtures | No provider claim |
| Apple Health | [Apple](references/get-your-data.md#apple-health-on-iphone) | HealthData XML or ZIP containing export.xml | Generated records, workouts, sleep, unknown types, revisions and overlaps | Synthetic archive through summaries, release trace and replacement |
| Google Health and Fitbit | [Google](references/get-your-data.md#google-health-and-fitbit) | steps-YYYY-MM-DD.json, standalone or inside ZIP | Generated daily step arrays | Synthetic intake through source selection and summaries. Other Takeout layouts untested |
| Samsung Health | [Samsung](references/get-your-data.md#samsung-health) | Generic files only | No Samsung-specific parser | Unverified |
| Health Connect | [Google](references/get-your-data.md#health-connect-on-android) | ZIP container only | No restore-format decoder | Unverified. Use the source app where possible |

Read the [supported layouts and limits](references/method.md) before relying on an import. Tests cover generated shapes. They cannot establish clinical extraction accuracy for a real document.

## Reproduce

From the repository root with [dependencies installed](references/setup.md), run the local suite, optional load test and distribution check.

```sh
python3 -I scripts/health.py doctor --ocr eng+rus --timezone America/New_York
python3 -I -B -m unittest discover -s tests -v
python3 -I -B tests/large_export.py
python3 -I install.py --archive health-data-skill.zip
```

On macOS hosts where sandbox-exec is available, the network-denied run uses the following command.

```sh
sandbox-exec -p '(version 1) (allow default) (deny network*)' "$(command -v python3)" -I -B -m unittest discover -s tests
```

For opt-in client checks, make the respective CLI available on PATH. The test stops at initialization and verifies the helper separately.

```sh
python3 -I -B tests/client_smoke.py codex
python3 -I -B tests/client_smoke.py claude
```

## Remaining acceptance checks

- In fresh interactive sessions, try a source-linked question with the generated table, ask in a third language and restart before a correction. Check the client explains model exposure and waits for consent. Verify that unrelated tasks do not trigger this skill.
- Exercise representative authorized, nonpersonal exports before adding vendor versions to the compatibility table. Check sparse embedded text, mixed-language scans and uncertain identity boundaries against the original images.
- Run the operating-system matrix and validate native Windows install steps in a clean environment. Review actual client and dependency versions before making wider support claims.
- Recheck [official profile references](references/profiles.json) and available storage at export time. Real cloud uploads remain a user action. A local validation result does not guarantee indexing or retrieval.
