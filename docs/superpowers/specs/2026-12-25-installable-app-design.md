# Fillers as an installable, self-updating app: design

Status: waiting for approval. Items marked **(call)** are my proposals, not the owner's words.

## Why

Fillers is a niche editing tool. The owner wants friends, and anyone else who finds it useful, to download it, install it and stay up to date without touching Python or a console.

## Goals

- One downloadable installer `.exe`; choose the install folder.
- Choose where local models are stored, with advice to use an SSD.
- Updates from GitHub, with the changelog shown before downloading and after updating.
- Report a bug and request a feature from inside the app.
- Whisper large-v3 downloadable and clearly labelled as fine for commercial use.
- Public code: free to use, edit and redistribute. Commercial products made from it need the owner's permission or a paid licence.
- A logo and a starting animation, both made by the owner and added when he sends them.

## Non-goals

Mac or Linux builds, accounts, telemetry, taking payments, a Microsoft Store listing, paid code signing for now.

## What would make this a failure

- An update that loses projects, settings, the API key or downloaded models.
- Someone doing paid work without knowing a model forbids it.
- A 6 GB download just to try the app, or again on every update.

## Constraints found

- Offline libraries take about 6 GB (PyTorch 4.2, NVIDIA 2.0). GitHub release files must be under 2 GB.
- CrisperWhisper 2.0 and the word-timing model are under Nyra's non-commercial research licence. Whisper large-v3 (Systran conversion) is MIT.
- The word-timing model is applied to every English transcript when installed, including ElevenLabs and Whisper ones.
- `phonemizer` (needed by word timing) is GPLv3, so it is never put inside our installer.
- FFmpeg must be included; today it comes from the owner's PATH. Video export and previews use x264 and x265, so it has to be a GPL build, shipped as a separate program with its licence and a link to its source.
- File pickers use tkinter; the page's saved layout and tabs belong to the address `127.0.0.1:8765`.
- Projects, settings and the API key are in `%APPDATA%\TextCut`, outside the program folder.

## Approaches

1. **Installer + add-ons (chosen).** Inno Setup installer with its own Python, a WebView2 window, and offline libraries downloaded in the app. Small updates, keeps the current code. We write the updater.
2. **Tauri shell.** Ready-made updater, but a second language and build system, and Python still has to be bundled.
3. **Everything in one exe.** Rejected: over GitHub's size limit, and every update would be huge.

The owner was shown these with 1 recommended, replied "okay" and added requirements. Approving this document confirms 1.

## Design

### 1. The app window

- Opens in its own window (pywebview on WebView2). No console, no browser tab. `start.bat` keeps working for development.
- Opening Fillers twice brings the running window forward. The port stays 8765 so saved tabs and layout survive **(call)**. If another program holds the port, say so clearly.
- Closing during a transcription, export or download asks first.
- File and folder pickers use the window's own dialogs instead of tkinter.
- Logs go to `%APPDATA%\TextCut\logs`, never containing the API key or transcript text.

### 2. Installer

- Installs for the current user, no admin rights. Default `%LOCALAPPDATA%\Programs\Fillers`, changeable.
- Contains Python, base libraries, the built interface and FFmpeg (shared build, to save space). Installs WebView2 if missing.
- Python 3.12 **(call)**: 3.10, used today, stopped getting security fixes in October 2026. All tests and both offline packs must pass on it first.
- Start menu entry, optional desktop icon, uninstaller. Uninstalling keeps projects and settings, and asks whether to delete models and offline libraries.
- Unsigned, so Windows shows an "unknown publisher" warning. The download page explains it.

### 3. Offline transcription and models folder

Two packs, so nobody downloads what they can't use:

| Pack | Libraries | Model | Label |
|---|---|---|---|
| Whisper large-v3 | 1.4 GB | 3.1 GB | **Commercial use allowed** |
| CrisperWhisper + word timing | 2.8 GB | 1.5 GB (medium) or 3.1 GB (large), plus 1.3 GB timing | **Non-commercial use only** |

- One folder holds libraries and models, chosen on first start and changeable in Settings. Changing it offers to move the files. Existing models in `%APPDATA%\TextCut\models` are used where they are.
- Text beside the folder: "Choose a folder on an SSD if you can. Models load much faster from it than from a hard drive." If Windows reports a hard drive, a warning appears. It does not promise faster transcription itself, which mostly depends on the graphics card.
- Checks free space first; downloads resume and can be cancelled. Without an NVIDIA card, it says offline transcription will be very slow and suggests ElevenLabs.
- *(Corrected while building: the medium model really is 1.5 GB. The rest was left over from an interrupted download.)*
- **Find models I already have** (asked for on 25 December 2026): pick a folder, and models in it are recognised by their exact files and used in place. Fillers never copies, changes or deletes them.
- The owner's own installed copy downloads its libraries once: the ones in the development folder can't be shared. His models are reused.
- Library versions are pinned. If an app update needs newer libraries, it says how large the download is and asks.
- The non-commercial label must be accepted before that pack downloads or a found copy is used. The licence covers the transcripts too, and the question says so.
- **"I use Fillers for paid work" setting (call):** hides CrisperWhisper and switches word timing off everywhere, including automatic sharpening of old projects. Whisper and ElevenLabs stay. A note says cuts will be a little less exact. Off by default; asked on first start.

### 4. First start

Owner's animation → paid work or not → ElevenLabs key and/or offline models with their folder, on one screen → main menu. Every step can be skipped and changed later in Settings.

### 5. Updates and changelog

- Checks the latest GitHub release at start and once a day; can be turned off. **Check for updates** is in Settings. Failing to check is silent.
- A small "1.2 is available" button, never a popup over work. It opens the changelog for every version since the installed one, the download size, **Update** and **Later**.
- Update waits until no job is running, saves work, downloads the installer, checks it against the checksum GitHub publishes, installs it into the same folder and reopens Fillers.
- On the first start afterwards, "You're now on 1.2" shows what changed. The full changelog is always in Settings.
- If a download or check fails, the installed version is left untouched.
- `CHANGELOG.md` is the single source. Pushing a version tag makes GitHub run the tests, build the installer and publish the release with that version's notes.

### 6. Bug reports and feature requests

- **Help** menu: Report a bug, Request a feature. A short form in the app, then a pre-filled GitHub issue opens in the browser to review and submit. Needs a free GitHub account.
- Bug reports add the app version, Windows version, graphics card and engine. All of it is visible before sending. Never the API key, transcripts, file names or logs; a button opens the log folder for people who want to attach one.

### 7. Logo and starting animation

- Built with a plain placeholder; the owner's files replace it without code changes.
- Logo: SVG, or PNG at 1024 x 1024 with a transparent background. Used for the exe, taskbar, installer and home button.
- Animation: MP4 or WebM, up to about 2 seconds. Plays while the app starts, never makes startup longer than the clip, a click skips it, and it can be turned off.

### 8. Licence

- **MIT with the Commons Clause (call)**: use, edit and share freely, but selling the app, or a product or service built mainly on it, needs the owner's permission.
- A plain note states that using Fillers on paid editing jobs is allowed, and how to ask for a commercial licence.
- Described as "free and source-available", because "open source" by definition allows selling.
- Contributions are accepted on terms that let the owner include them in commercial licences.
- Third-party licences are listed in the app. This is not legal advice.

### 9. GitHub

- Public repository `fillers` on the owner's account **(call)**, so anyone can get updates without signing in.
- Before publishing: scan the whole history for keys, client names and media, and deal with the personal email address recorded on every commit (hide it by rewriting the history, or publish as it is). The owner decides, and nothing goes public without his yes.

## Build order

1. Window, bundled FFmpeg, installer.
2. Packs, models folder, labels, paid-work setting, first start.
3. Updates and changelog.
4. Reports, licence, download page, publishing.

Each stage ends with something that runs. The logo and animation slot in at any point.

## Checking it

- Existing 217 backend and 101 frontend tests keep passing, with new tests for version comparison, changelog ranges, folder moves, paid-work mode and report contents (no key, no file names).
- Install, update from an older version, and uninstall on a clean Windows without Python or FFmpeg, confirming projects, settings and models survive.
- An interrupted update and a full disk leave the app working.
- Paid-work mode never loads the word-timing model, proven by a test.

## Left to the builder

Module layout, exact wording and screen styling (following the current look), the FFmpeg build, and how library folders are loaded.
