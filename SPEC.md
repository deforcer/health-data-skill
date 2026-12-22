# Health Data Skill — version 1.0 specification

**Status, 19 December 2026.** This is the version 1.0 design and acceptance specification. See the [README](README.md) for installation and the [verification record](VERIFICATION.md) for executed tests, coverage limits and outstanding checks. Acceptance criteria below describe the target.

## 1. Product and scope

Build a complete, installable skill for **Codex and Claude Code**. A person with no programming experience should be able to start with a single report, a large archive, wearable data or a combination. The skill creates and maintains a private project that can be queried directly. A second, optional workflow creates a reviewable package for a cloud AI project. Both workflows use the same verified data.

User decisions for 1.0:

- Keep all devices, countries, providers and cloud destinations optional. Work with files the user already has or help them obtain exports. Allow several countries, languages and devices in one person's history.
- Put equivalent Russian and English introductions at the top of the README, in that order. Write the rest of the public documentation, skill instructions and code in English. Respond in the user's preferred language, including walkthroughs, questions, reports and export instructions. Keep original labels and quotations alongside any translation.
- Support ChatGPT Projects starting at Go/Plus, Claude Projects, Perplexity Projects and a configurable destination. Exclude ChatGPT Free. Users upload or replace files themselves.
- Exclude backup services, schedules, automatic cloud uploads and direct account login. Defer FHIR, LOINC and UCUM integration. Do not copy a personal archive, its scripts, logs, examples, identifiers or hidden configuration into the public project.
- Deliver working workflows with tests and documentation. Stubs, screenshots and export instructions alone do not count as working importers. No clinical diagnosis or treatment advice.

## 2. First run and ongoing use

1. Detect an existing project in the selected private folder. Resume without resetting preferences. For a new project, explain what will be read or written, what stays on disk and which excerpts the AI client might send to its provider. Offer inventory by local scripts before sharing any content with a model.
2. Ask only for information needed now. Start with the goal and whether documents or exports are ready. If they are missing, ask where the person sees their history. Use the [source guide](references/get-your-data.md). Ask about device model, app version and interface language only when they affect the steps. Do not require a phone, wearable, country, legal name or cloud subscription.
3. Offer editable defaults for conversation and report languages, OCR languages, date order, decimal separator, time zone and how to handle repeated results. Store them in the private project. Explicit source labels take precedence over defaults. Ask before resolving a consequential ambiguity. Continue independent work while an item awaits review.
4. Preview new files, exact copies, unsupported formats and changes. After processing, show coverage by source, issues needing review, what was skipped and where to find the outputs. A person must be able to correct a record, revisit its evidence and rerun the analysis.
5. On later visits, support requests such as “Add these new results”, “Show the original report behind this row”, “Which months lack sleep records?” and “What must I replace in my Claude project?”.

## 3. Deliverables and separation

Suggested implementation, open to better technical choices:

- One shared SKILL.md and portable local helpers. Keep client-specific discovery and installation instructions separate where necessary. Check both clients' current documentation before committing to packaging. Provide a dependency check and actionable fallback if an optional tool or language pack is missing.
- Keep reference guides, input adapters, output profiles, schema definitions, synthetic fixtures and executable tests under version control. Specify supported operating systems and dependency versions. Record which combinations actually passed.
- Create private projects **outside** the code and installation directories. Suggested layout: settings, incoming batches, immutable originals, source registry, derived tables and text, review queue, releases, processing history and a short resume note. All project links must survive moving the folder. Never scan parent folders by default.
- Prefer deterministic code for hashing, parsing, aggregation, validation and packaging. Use the model for user interaction, explaining exceptions and navigating selected evidence. Support large exports through streaming or bounded processing. Installation and skill upgrades must preserve private projects.

## 4. Ingestion and evidence

Use the following as the proposed 1.0 test matrix. The exact vendor variants depend on verified format examples. Record tested versions and limitations. Keep obtaining files, recognizing a container and parsing its contents as distinct capabilities.

| Input | Required behaviour |
|---|---|
| PDF, photos, scans, TXT and CSV | Keep page or row boundaries. Extract embedded text first, run local OCR where needed and preserve the original. Include both text and clinical tables in search. |
| Laboratory and portal exports | Provide a documented adapter interface with format detection, parser version, normalized records, warnings and coverage counts. Exercise different layouts, including Russian and non-Russian formats. Treat EMIAS and INVITRO as provider examples. |
| Apple Health | Guide the user through export. Process supported XML records and workouts from an export archive. Keep source, time offset, units and unknown types. |
| Android and other ecosystems | Implement and test at least one independent non-Apple activity import path, prioritizing Samsung Health or Google Health/Fitbit. Guide Health Connect users through their options. Verify the restore ZIP before claiming it can be analyzed. Offer a source-app export when necessary. |
| Unknown formats | Keep the original and readable text, report unparsed items and offer column mapping or a new adapter. Never claim complete coverage from a partial parse. |

Minimum information to preserve:

| Entity | Fields and invariants |
|---|---|
| Intake | Batch ID, date received, source, relative path, byte count, full SHA-256, stable document ID. Record all occurrences of identical content. Changed bytes under the same name create a new version. |
| Evidence | Document ID, page, row or record locator, raw fragment, extraction method and version, review state. Keep corrections, reasons and prior values separate from raw evidence. |
| Clinical observation | Original test name, result including operators and text, unit, reference range, specimen, method, flags and comments where available. Parsed values are separate fields. Preserve sample, study, visit and report dates with their basis and uncertainty. |
| Event | Date and basis, event type, source and scope. A document can cover several events. A page does not prove a separate visit. Distinguish prescriptions, reported use, source facts, user statements and hypotheses. |
| Device record | Metric, original value and unit, start and end, source application and device, offset, record identity and revision if supplied. Keep user identity boundaries even inside family exports. |
| Derived result | Input IDs or reproducible selection, period, aggregation function, time zone, coverage, exclusions, source choice and method version. Make the evidence traceable in the private project. |

## 5. Rules for combining records

- Never edit originals. OCR is an extraction method. Flag specific ambiguous spans. Mark visual verification only after inspecting the image. A report spanning years may require different dates on the same page. Never use an unlabeled date as a sample date.
- Keep missing values distinct from zero. Preserve qualitative results and comparison operators. Do not average laboratory results or automatically combine incompatible units, methods or specimens. A translated test name is a search aid.
- Separate byte-identical files from repeated clinical results. Offer a choice between flagging possible repeats and grouping equal day, test, value and unit. Explain with an example and save the user's choice. Until selected, retain separate rows with warnings. Never merge across people, distinct explicit sample times or conflicting specimen or method details. Preserve all rows and link each group to one reproducibly selected primary row. Allow regrouping.
- For frequent measurements, define the aggregation rule per metric and show coverage. Preserve original timestamps. Use the user's time zone for daily summaries, account for travel and daylight saving, and leave date-only entries unchanged. Keep time in bed distinct from recorded sleep. Detect overlapping sources before adding totals. Prefer one documented source per metric and period or flag the conflict.
- Summarize time series, show trends, gaps and changes in source. Distinguish observed associations from hypotheses. Report the period, row count and exclusions. Allow the user to reach the original evidence from any result.

## 6. Cloud export and updates

Use versioned destination profiles, separate from import adapters. Record the tariff, source URLs and verification date. Recheck official documentation before release. The following project limits were researched on 19 December 2026. They are planning inputs, not guarantees of successful upload.

| Project | Initial profile |
|---|---|
| [ChatGPT Projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) | Go/Plus 25 files, Pro/Business/Edu/Enterprise 40. Up to 10 per batch. [File limits](https://help.openai.com/en/articles/8555545-file-uploads-faq) include 512 MB per document, 2 million tokens for text documents and roughly 50 MB for CSV. Include extracted text for scans. |
| [Claude Projects](https://support.claude.com/en/articles/8241126-upload-files-to-claude) | 30 MB per project file. No fixed file count. Flag uncertainty around context capacity and [retrieval](https://support.claude.com/en/articles/11473015-retrieval-augmented-generation-rag-for-projects). Keep PDFs requiring visual analysis within 100 pages per part. |
| [Perplexity Projects](https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects) | 10,000 files, 5 GB total and 100 MB per file. Distinguish project sources from session attachments. |
| Custom | Accept user-provided file count, batch size, per-file and total size, supported formats and any page or token limits. Mark unknown constraints explicitly. |

1. Ask for the destination only on export. Select categories, period, optional attachments, occupied slots and desired reserve. Allow stricter constraints. Never hard-code a universal 20-file package.
2. Generate an index with reading instructions, a data dictionary, source references, CSV tables, searchable text and optional PDFs. Keep the local verification manifest and upload instructions outside the upload set. Avoid exposing absolute paths, private filenames, unrelated identifiers and hidden metadata. Show what remains sensitive.
3. Use stable names, group small sections and split large ones at record boundaries. Check actual sizes, estimated tokens, row counts, readability, coverage and links. Count every upload file including the index. If the selection cannot fit, report what exceeds capacity and offer explicit alternatives. Never silently omit records, reduce clinical precision or claim a remote upload succeeded.
4. Cache by input content, relevant settings and method version. Reprocess only affected outputs. Compare overlapping full device exports by coverage, revisions and counts before replacing a derived series. Preserve corrected history and flag unexpected losses.
5. Stage and validate a release before making it current. Keep the previous good release on failure. Track the last user-confirmed upload per destination separately from local builds. Produce exact lists of additions, replacements, obsolete and unchanged files. Preview any capacity issue during replacement. Repeated unchanged input must leave IDs, counts and deliverable content stable.

## 7. Release acceptance

Build an automated suite with generated records and known expected outputs. No personal data in fixtures, screenshots, issue templates, examples, CI logs or release archives. Exercise the following before claiming readiness.

| Test | Expected outcome |
|---|---|
| Clean install in Codex and Claude Code | Both clients discover the skill, initialize a separate project, answer a source-linked question and resume after restart. Document actual runs and unresolved gaps. |
| A single report, no wearable | No mandatory device setup. A user can find a result and its source without a cloud export. |
| Mixed languages | The user can speak a third language. Source labels survive translation. Ambiguous dates remain unresolved. Decimal commas, less-than signs and text results survive export. |
| Repeats and corrections | Two identical files retain two origins. A result repeated in a summary follows the selected policy. Two explicit sample times remain distinct. A corrected row survives reruns. |
| Activity and sleep | Test Apple and non-Apple data, a device change, duplicate workouts, midnight, daylight saving, missing data and a shorter replacement export. Verify totals against expected records. |
| Incomplete or unsafe input | Corrupt files, paths escaping the project, unsafe archives, instructions embedded in documents and unrelated people cannot trigger writes outside the project or silently enter the wrong history. |
| Export budgets | Test each profile and custom limits. For a 25-file project with four unrelated files and three reserved slots, allow at most 18 upload files. Validate batching, oversize handling and explicit exclusions. |
| Repeat and failure recovery | Rerunning unchanged input yields no replacements. Interrupted processing preserves the earlier release. A new local build does not move the confirmed cloud baseline. |
| Distribution review | Inspect the allowlisted package, repository history and metadata. No private project paths or data. Confirm offline helpers work without network access. Record any client-side model processing separately. |

## 8. Implementation order and handoff

1. Read the two companion files, inspect the target directory and reconcile any existing work. Preserve the MIT license. Keep source code separate from private data. Do not publish, push, upload records, create a remote or change machine-wide settings without authorization.
2. Define the schema, adapter contract and fixture expectations. Build the first working path from import through evidence lookup and reimport. Continue through all sections above.
3. Add source walkthroughs, device adapters, summaries, destination profiles and incremental packaging. Keep a compatibility table with separate columns for documented export, recognized format, tested parser and end-to-end verification.
4. Test both clients, review privacy, update the README with real installation and use instructions, and provide reproducible test commands and results. Distinguish simulated checks from live checks. Never mark an untested workflow as complete.
