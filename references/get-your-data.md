# Get your health and activity data

Start with the app where you can see your history. A watch may send the same workout to several apps. If you already have an export, keep the original file and note which app produced it. You can also start with lab reports or discharge letters alone.

These are instructions for obtaining files. See [tested input shapes](method.md) before choosing an export. Menu names below are in English.

## Lab reports and clinical portals

Start with one report you can identify. In your patient portal or lab account, open the individual result and look for a download or print option. Save the original PDF and any separate CSV offered. Keep all pages, units, reference intervals and headings. If only a paper copy exists, photograph each page straight on in good light. Use PNG or JPEG and keep the original image. Do not send login details to the assistant.

EMIAS and INVITRO are examples of possible sources. The skill handles documents by layout. Provider-specific formats need a header check and review. For a table with unfamiliar column names, use the [mapping options](commands.md). For multiple people, select one person's files at a time and verify the owner of every page.

## Samsung Health

1. Open Samsung Health and tap **More options** (three dots) → **Settings**.
2. Choose **Download personal data** → **Download**. Complete any sign-in on your device.
3. Look in **My Files** → **Downloads** → **Samsung Health**. Keep the downloaded files together.

Samsung-specific activity parsing is unverified. Look for an export from the app that originally captured the activity if the files cannot be interpreted.

See [Samsung’s download instructions](https://www.samsung.com/us/support/answer/ANS10001379/).

## Health Connect on Android

On Android 14 or later, [Google’s scheduled export](https://support.google.com/android/answer/15323271?hl=en) creates a ZIP in a cloud storage account you choose. This feature excludes medical records. Obtain those separately from your provider.

If you prefer to keep the export off cloud storage, check the original app for a direct download first. If you choose scheduled export, open Health Connect → **Manage data** → **Backup and restore** → **Scheduled export**. Choose the frequency and destination. After a successful export, download the ZIP to your private folder. Turn off the schedule if you only wanted one copy.

This ZIP is designed for restoring Health Connect data. Its contents must be checked before using it for analysis.

## Google Health and Fitbit

With a Google account, open [Google Takeout](https://takeout.google.com/), deselect unrelated products, choose **Google Health** and request a one-time export. Download the archive when it is ready. If you still use a separate Fitbit login, follow the account archive instructions in [Google’s export guide](https://support.google.com/googlehealth/answer/14236615?hl=en).

Look for a folder such as Physical Activity with steps-YYYY-MM-DD.json files. Check whether timestamps carry offsets or use a known source zone. Keep the original ZIP. The daily steps adapter does not cover every Google Health format.

## Apple Health on iPhone

1. Open **Health** and select **Summary** or, if it is missing, **Browse**.
2. Tap your profile photo or initials, then **Export All Health Data**.
3. Choose how to transfer the export to your computer. Keep the original export in your private folder. The export can include far more than the metric you want to explore.

See [Apple’s instructions for exporting XML](https://support.apple.com/guide/iphone/share-your-health-data-iph5ede58c3d/ios).

Keep the ZIP intact. Select the ZIP or a standalone export.xml. Review unsupported record types, time offsets and overlapping sources after import. A replacement full export may cover a shorter period.

## Other apps, devices and services

Look for **Export**, **Download my data** or **Privacy** in the app or account portal. If you cannot find the option, share the app name, device model and interface language. Keep login details private. If you have files already, the file extensions and column headings are useful clues. Avoid sharing personal filenames and real values.

For multiple exports, keep each one in its own folder. Record the date range and source if known. Check for overlapping measurements before adding totals across apps.
