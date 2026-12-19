# Health Data Skill

### Русский

Health Data Skill — проект скилла для Codex и Claude Code. Он поможет собрать анализы, выписки и данные о сне и активности в личный архив. Можно будет посмотреть, как менялся показатель, и открыть страницу с исходным результатом. Начать можно с одного документа, без часов или фитнес-приложения.

Работайте с архивом на своём компьютере или подготовьте выбранные данные для облачного ИИ-проекта. Общайтесь со скиллом на удобном вам языке, даже если документы составлены на других языках. Скилл пока в разработке.

### English

Health Data Skill is a planned skill for Codex and Claude Code. It will bring lab reports, clinical notes, sleep records and activity data into a personal archive. You’ll be able to follow a measurement over time and open the page where it was reported. You can start with one document, without a wearable or fitness app.

Work with the archive on your computer or prepare selected records for a cloud AI project. Use your preferred language, even when your records are in other languages. The skill is still in development.

## What you’ll be able to ask

- “I use an Android phone and a watch. Help me find where my workouts are stored and how to export them.”
- “Show my lab results by date. Keep the original units and link each result to the report.”
- “I changed phones last year. Which months have sleep data, and where do the two exports overlap?”
- “Prepare an activity summary for my cloud project. Leave out the original scans.”

## How it will work

1. **Choose your sources.** Start with documents, app exports or both. If you already have files, skip the export walkthrough. See the [guide to getting your data](references/get-your-data.md).
2. **Build a private project.** Keep original files separate from the skill. Extract tables and text from PDFs, scans and photos. Review uncertain dates, unclear values and possible duplicates.
3. **Explore your records.** Keep individual lab results intact. Summarize frequent measurements by day or hour in your chosen time zone. Trace each summary back to the records it used.
4. **Update or share selectively.** Add new files without rebuilding the entire archive. Optionally prepare a package for ChatGPT Projects (Go or higher), Claude Projects, Perplexity Projects or a custom destination. Review the file list and upload it yourself.

## Privacy

Keep personal files out of this repository, issues and pull requests. Use synthetic examples when reporting problems. Storing files locally does not guarantee offline processing. Check what your AI client sends to its model provider before opening sensitive records.

## Project status

The export guide is available now. Importers and installation instructions are still pending. The planned skill will organize records and support review with a clinician. It will not diagnose conditions or prescribe treatment.

## License

[MIT](LICENSE)
