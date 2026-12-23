# Data model and compatibility

The SQLite [schema](../scripts/health_data/schema.sql) is version 1. The private root contains health.sqlite3, incoming/, originals/, releases/ and RESUME.md. Move the entire folder with commands closed. All evidence links use relative paths. No private project belongs in the code repository.

## Adapter contract

1. Register a format candidate in intake.detect and an adapter in intake.ADAPTERS. A suffix indicates a candidate only. Inspect actual headers, container or record shape before claiming support. Distinguish a readable file from a normalized record.
2. A parser receives a context and the verified original path. Use ctx.add with kind, stable local locator, raw fragment, normalized fields, issue list and method. Record every unsupported item with ctx.skip. Apply ctx.belongs to explicit identity fields before indexing. Keep person identifiers out of derived fields. Reject unsafe paths, external XML references and unsupported encrypted inputs. Never execute embedded content.
3. Bump the relevant method version on behavior changes and include all extraction settings in cache_key. Use generated fixtures with known counts, raw evidence and error cases. Check unchanged reimport, corrected rows and new format variants before widening support.

| Entity | Meaning |
| --- | --- |
| documents and origins | SHA-256 of original bytes is the stable document ID. Record byte length and all distinct batch, receipt date, source and relative name occurrences. A replay of the same batch is idempotent. Exact copies share processing. |
| records | Stable ID from document, locator and kind. Preserve original text or a serialized fragment, extraction method and version, raw values, normalized fields and issue list. CSV row numbers are the last physical line of each logical record. ZIP member numbers and XML child positions start at one. |
| clinical | test, result, unit, range, flag, specimen, method, comment and optional translation. Original strings survive parsing. Numeric, operator, dates, day and basis are separate. A missing result stays missing. |
| event | event, scope, assertion and dates. Use source_fact, prescription, reported_use, user_statement or hypothesis. No inference of a separate visit per page. |
| dates | Sample, study, visit, report and unlabelled dates are distinct. Prefer row values and explicit corrections, then table headings. Within each scope use the first present role in that order. An ambiguous chosen date stays blank. Date-only values are never shifted. |
| edits | Prior values, change, reason, time and original fragment fingerprint. Corrections overlay raw evidence. Acknowledgements and undo events append to the same record history. |
| past_records | Created on the first changed extraction after ownership screening. Preserves the older evidence by extraction fingerprint and record ID. |
| device | Original type, value, unit, start, end, source and device, offsets, normalized UTC instants, source key, revision and identity where available. Unknown metrics remain searchable. |
| derived data | Summary selection, zone, period, metric, source, aggregation rule, count, duplicates, exclusions and method version. Trace current inputs through summary. Release manifests and instructions remain local. |
| targets and history | Current and user-confirmed release IDs are independent per provider and project alias. Compare checksums by stable filename. Stage and read back output before switching the current pointer. |

An original with changed bytes, the same source alias and the same relative name requires a version decision for reports. Keep the earlier record active. The candidate is searchable with a warning and excluded from timelines and packages. For full device series compare source coverage separately. Replacement retains the old documents in the private project. A decision checkpoint protects later edits from being overwritten on undo.

Refresh first stages parsing in a database savepoint. Missing OCR languages, loss of readable page text, a lower structured record count or displaced current corrections block promotion. Counts cannot detect every transcription error. Inspect labels and values manually. When upgrading older unscreened data, exclusions for a different or uncertain owner take precedence. Historical releases are immutable and require separate review. RC4 updates the report parser independently of the device adapters. Run refresh if needs_reindex is positive.

## Tested shapes and limits

- UTF-8 or UTF-8 BOM CSV/TSV accepts comma, tab, semicolon or pipe. Header detection examines up to 25 lines. Quoting and multiline cells are supported. English and Russian aliases are defined in [clinical.py](../scripts/health_data/clinical.py). Use Test and Result, or Event. An alternative layout has Test and two or more dated result columns. Each nonempty cell gets a row and column locator with the unlabelled date role. Custom maps use canonical keys. Separate events can share one document. Unknown layouts retain searchable text.
- A heading such as `Collected: 2024-09-20` applies only to the next table on the same page. `date_sources` stores the label, value and heading locator. Conflicting values for the same role or uncertain OCR on that heading leave its date unresolved. A later report date cannot silently replace an unresolved sample date. Check the original before correcting. Headers are never carried over to an unlabelled continuation page.
- Repeated headers can change the column order. Fixed-width tables can retain blank cells where nonempty data aligns with column starts. Inspect wrapped text, footnotes, and tables whose columns do not line up.
- TXT uses form feeds for pages. PDF text uses layout extraction per page. Tables in text need explicit headers and tabs, semicolons, pipes or two or more spaces between columns. OCR processes empty or selected pages, marking low-confidence word locations. Review complex layouts, sparse embedded text and ambiguous spans. A scan is not automatically unreliable. A recognized text page does not guarantee complete table extraction.
- Apple Health export.xml can be standalone or within a ZIP. The [XML record shape](https://blog.gwlab.page/how-to-parse-xml-file-exported-from-apple-ios-health-app-and-make-a-sleep-schedule-plot-using-60c652697c81) and [sleep stage examples](https://zenn.dev/m_porun/articles/408427d00c182f) inform the generated fixtures. The parser streams direct Record and Workout elements. It skips unrelated elements and archive members with counts. It does not interpret routes, ECG or nested workout statistics.
- Fitbit supports [daily steps arrays](https://simonaubury.com/posts/202306_duckdb_fitbit/) in steps-YYYY-MM-DD.json, standalone or under a single folder in a ZIP. Each item needs dateTime and value. US two-digit year timestamps or ISO timestamps are supported. Confirm the wall-clock convention before using offset-free records. No broad support for arbitrary Takeout ZIPs is assumed.
- ZIP limits are 50,000 members and 8 GiB expanded, with a compression-ratio guard. Daily JSON is limited to 8 MiB. CSV, TXT and images are limited to 64 MiB per file, unknown text to 4 MiB, PDF to 10,000 pages. Larger unsupported inputs remain local originals. Split at source record boundaries if needed. Avoid processing untrusted files on systems without updated native tools.

## Combining records

Default flag keeps all rows. Grouping uses exact day, test, result, unit, method, specimen and explicit collection time. Missing method, specimen or time does not match an explicit value. Unresolved dates and missing test or result do not group. The first stable ID in sorted order is primary. A translation never establishes equivalence.

Count steps, walking distance and active energy by sum within each unit. Assign point quantities, interval totals and workout counts to the start bucket. Heart rate uses the arithmetic mean of observed samples with min and max. Split recorded sleep, in-bed and awake durations into seconds across local bucket boundaries using UTC elapsed time. Each is a separate metric. A day without records remains missing. The trend is the mean of observed daily summaries, compared with the previous observed month in the same unit.

Resolve revisions by source and record identity across all active device records before date filtering. Prefer the highest numeric revision when ordering is unambiguous. Conflicting top revisions or incomparable revisions with different values or times block the affected totals. Keep the original records accessible. Suppress obsolete and conflicting revisions in raw device packages and report their counts.

Collapse exact repeated interval signatures for summaries. Distinct identities remain distinct. Check intersections on the UTC timeline before restricting the requested period, including across midnight. For sums, durations and workout counts, overlapping intervals suppress affected totals. Heart rate uses samples. Multiple source keys within a bucket and unit also suppress its result. Investigate and rerun with a chosen source. An offset-free ambiguous or missing daylight-saving hour requires review. Zone choice is global for reporting. Original offsets remain in evidence during travel.

## Privacy and release checks

Explicit owner fields are checked against one exact subject key. Known header variants and suspicious owner labels are defined in [identity.py](../scripts/health_data/identity.py). An uncertain header requires mapping. Missing keys in a labelled table, mixed pages and unrecognized profiles require review. These checks cannot reliably separate arbitrary family reports. Check unlabelled content before importing. The full original stays local.

Upload tables omit private paths, intake labels, raw fragments of structured rows, user keys and device strings. Some recognizable identifiers in text are masked. This does not anonymize health records. File fingerprints can link copies. Narrative text, patient labels, comments and rendered PDF pages may identify someone. Check every upload file.

A release uses named tables split between records, an index and optional raster-only PDF parts. Budget validation counts the index and checks bytes, conservative text estimates, row or page counts, readability and hashes. The local manifest records missing constraints, exclusions and changes. Inspect the reported batch plan before touching cloud files.

Preview records actual input counts, flagged rows, dates and page numbers by document and category while staging. It discards temporary files and database changes. A guarded build verifies the proposed manifest ID before publishing the local folder. Usage and verification details stay outside upload/. A released trace.jsonl maps summary selections to contributing record IDs. Use trace with the release and selection IDs, then evidence --release for each input. This replays the recorded extraction, parsing preferences and edit sequence as of that release. RC1 lacks these historical markers.

Table reuse depends on content fingerprints, adapter settings, builder version, correction sequence, selection and applicable output limits. A new copy of an existing document adds provenance without changing its table content.
