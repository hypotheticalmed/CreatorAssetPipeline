# Dashboard (Electron)

A Windows desktop app around the Python engine in this project. You do not need the command line to use it.

Run it from the project folder (the one that contains `src\cap` and `desktop`):

```
npm run desktop          development window (needs Node.js; first run installs Electron). On Windows PowerShell blocked? Double-click Start-Dashboard.bat or use npm.cmd run desktop
npm run build:exe        builds dist\CreatorAssetPipeline.exe (builds the engine into cap.exe first; needs Python and Node)
npm run build:installer  same, as an installer
npm run desktop:test     the dashboard's automated tests
npm run check            checks the dashboard matches the engine
npm run which-engine     tells you which engine is in this folder
```

How it works: every button runs one engine command and shows its output.

| Button | Engine command |
|---|---|
| Check Files Only | `cap parse <input>` |
| Generate Assets | `cap scan <input> --out <output>` |
| Export Resolve Data | `cap meta <input> --out <output> --export-dir resolve_exports` |
| Import Resolve EDL | `cap feedback <input> <edl> --out <output>` |

Settings (the `Style context` card, API key, input and output folders, raster-image option) are passed to the engine as
environment variables (`GEMINI_API_KEY`, `CAP_BRAND_CONTEXT`, `CAP_BRAND_SERIES`, `CAP_IMAGE_GENERATION`).
Your key is stored encrypted by Windows and is never written to a file.

Installed exe: the engine is bundled as `cap.exe`; your settings, key and config copy live in `%APPDATA%\CreatorAssetPipeline`.
Edits made in the installed app's Settings change that copy, not the files in your project folder.

Using an npm backend instead of the Python engine: set `"engine": "npm"` in `desktop/desktop.config.json`.
