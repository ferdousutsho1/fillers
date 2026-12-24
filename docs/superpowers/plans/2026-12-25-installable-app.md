# Installable Fillers: build plan

> Execute with superpowers:executing-plans, one stage at a time. Spec: `docs/superpowers/specs/2026-12-25-installable-app-design.md`.

**Goal:** a Windows installer for Fillers with its own window, offline packs, updates and feedback.

**Architecture:** `Fillers.exe` (small Rust launcher) loads the bundled Python in-process and runs `textcut.desktop`, which starts the existing FastAPI server on a thread and shows it in a pywebview (WebView2) window. Inno Setup packs it.

## Global constraints

- Installed layout: `{app}\Fillers.exe`, `{app}\python\`, `{app}\ffmpeg\`, `{app}\app\backend\textcut\`, `{app}\app\frontend\dist\` (keeps `FRONTEND_DIST` valid).
- User data stays in `%APPDATA%\TextCut`. Port 8765. `start.bat` keeps working.
- Python 3.12, per-user install, no admin. Logs never contain the API key or transcript text.
- Downloads used by the build are pinned by address and SHA-256.

## Review focus

- Windowed app has no stdout: nothing may print or log to it. - Install path with spaces and non-English letters.
- Closing the window in the middle of a job. - Port taken by another program. - Second launch while the first is starting.

## Stage 1: window and installer

1. **`textcut/desktop.py`**. Produces `bundle_root() -> Path | None`, `use_bundled_tools()`, `instance_state(port) -> "free"|"fillers"|"busy"`, `busy_jobs(jobs) -> list[str]`, `main()`. Tests `test_desktop.py`: bundled FFmpeg goes first on PATH; free, Fillers and foreign ports are told apart; jobs are named in the closing question.
2. **API**: `GET /api/app -> {name, version, windowed}`, `POST /api/window/focus -> {focused}`; `create_app(..., window=None)`, with pickers using the window's dialogs when there is one and tkinter otherwise. Tests: both routes, and pickers with a fake window.
3. **Start animation**: `startup_animation: bool = True` in config; the window opens on the SVG and moves on when the server is ready and the clip ended or was clicked. Switch in Settings.
4. **Logo**: black tile icon for exe, installer, page icon and home button.
5. **`packaging/`**: `launcher/` (Rust), `fillers.iss`, `requirements.lock`, `build.py` (one command from source to `FillersSetup-<version>.exe`).
6. **Check**: silent install to a folder with spaces, start without system Python or FFmpeg on PATH, open a file, export, close, uninstall; user data untouched.

## Stage 2: packs

1. `textcut/packs.py`: pinned library sets `whisper` and `verbatim`, installed with pip `--target` into the chosen folder, loaded onto `sys.path`; free space, cancel, version stamp.
2. `local_dir` config, used by `models_root`; moving files; SSD or hard drive detection with the advice text.
3. Licence labels and acceptance; `paid_work` config that hides CrisperWhisper and makes `align.available()` false for every path (transcribe, retime, auto-sharpen).
4. First-start screens. Correct the medium model's size.

## Stage 3: updates

1. `CHANGELOG.md` parser and version comparison. 2. `textcut/updates.py`: check, notes for every version in between, download, checksum, hand over to the installer. 3. Update button, notes before, What's new after, full changelog in Settings. 4. GitHub Actions release on a version tag.

## Stage 4: feedback and publishing

1. Report and request forms, pre-filled GitHub issue, issue templates. 2. LICENSE, CONTRIBUTING, third-party list, download page. 3. History scan and email decision, then publish **only on the owner's yes**.
