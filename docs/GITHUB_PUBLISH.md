# Scrub your info and publish CAP to a free GitHub repository

Public repositories are free on GitHub. This guide is Windows-first and assumes you have never used git.
Do the steps in order. Nothing here needs a paid plan.

## Step 1. Protect the key BEFORE anything else
1. Your key lives only in `config/config.json` (already git-ignored). Never paste it into a chat, issue, screenshot or file you share.
2. If you ever pasted it anywhere public, delete it in AI Studio > Get API key and create a new one.

## Step 2. Scan the project
Open a terminal in the `CreatorAssetPipeline` folder:
```
py tools\scrub_check.py "Your Real Name" "Your Channel Name" "YourCity" "yourhandle"
```
It checks every file for API keys, email addresses, `C:\Users\<name>` paths, private IPs, and the personal words you list.
It exits with a failure and a list of file/line problems; fix them and rerun until it says **Scrub check passed**.
(I proved it catches a fake key, email, Windows user path and a listed name; it cannot know words you don't give it.)

Also check by hand:
- `sample_shots/` contains only generic text ("Example Channel"). Add nothing from real projects.
- Do not commit a `projects\` folder, real shot lists, sidecar files (`.meta.json` contain your full prompts), or exports. `.gitignore` already blocks them; keep real work outside the repo.
- Images, PDFs and Word files carry hidden metadata (author, GPS, software). The repo has none; if you add any, strip it first (Windows: right-click > Properties > Details > Remove Properties and Personal Information).

## Step 3. Create the GitHub account safely
1. Sign up at github.com. Choose a username that is not your legal name or channel if you want separation.
2. Settings > Emails: tick **Keep my email addresses private** and **Block command line pushes that expose my email**.
3. On that same page copy your no-reply address. It looks like `12345678+username@users.noreply.github.com`.
4. Settings > Public profile: leave name, location, company blank if you want.
5. Turn on two-factor authentication (Settings > Password and authentication).

## Step 4. Install git and set a private identity
Install Git for Windows (git-scm.com). Then, inside the project folder (NOT global, so it can't leak into other repos):
```
git init -b main
git config user.name "yourusername"
git config user.email "12345678+username@users.noreply.github.com"
```
Using the no-reply address matters: git permanently stamps the author email into every commit, and public commits are visible to everyone.

## Step 5. Create the empty repo on GitHub
github.com > New repository. Name: `CreatorAssetPipeline`. Public. Leave "Add README", ".gitignore" and "license" **unchecked** (you already have them). Create.

## Step 6. First commit and push
```
git add .
git status
```
Read the `git status` list. You must NOT see `config/config.json`, any `projects/` folder, `.meta.json` files, or `.exe` files.
```
py tools\scrub_check.py
git commit -m "Initial release v0.1.0"
git remote add origin https://github.com/yourusername/CreatorAssetPipeline.git
git push -u origin main
```
A browser window will ask you to sign in (Git Credential Manager stores the token outside the repo). Never put a token in a file.

## Step 7. Verify like a stranger
1. Open the repo in a private/incognito window.
2. Click a commit: the author should be your username, not an email or real name.
3. Use the GitHub search box on the repo for `AIza` and for your real name. Expect no results.
4. Settings > Code security: enable **secret scanning** and **push protection** (free for public repos).

## Step 6b. Optional: GitHub Release with the Windows exe
On Windows, in the project folder:
```
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --onefile --name cap --paths src --collect-all google.genai run_cap.py
mkdir release\config
copy config\config.example.json release\config\
copy config\project_style.json release\config\
copy config\approved_sources.json release\config\
copy config\visual_types.json release\config\
copy dist\cap.exe release\
xcopy sample_shots release\sample_shots\ /E /I
```
Zip the `release` folder, never `config.json`. Test it on a clean folder: copy your own `config.json` in, run `cap.exe parse sample_shots`.
Create the release at Releases > Draft a new release > tag `v0.1.0` > attach the zip. Add a SHA-256 for the zip:
`certutil -hashfile CreatorAssetPipeline-v0.1.0.zip SHA256`.
Caveats: unsigned exes can trigger Windows SmartScreen or antivirus warnings; say so in the release notes. I verified the PyInstaller
build and `parse` on Linux only; the Windows build is untested.

## If something leaks
| Leak | Do |
|---|---|
| API key | Delete the key in AI Studio first, create a new one. Removing it from the repo does NOT make the old key safe. |
| Personal email in commits | Simplest for a new repo: delete the GitHub repo, delete the local `.git` folder, redo steps 4 to 6. (For an established repo use `git filter-repo`; forks and caches may keep old copies.) |
| Real project text | Same as above; assume anything public was copied. |

## Ongoing habits
- Run `py tools\scrub_check.py` before every push.
- Keep real shot lists and outputs in a folder outside the repo.
- When asking for help in an issue, paste redacted errors (remove `C:\Users\...` paths and the key).
- README already states: no telemetry, local-only, text sent to Gemini leaves your machine.
