# Working on Fillers

## Your changes and the licence

Fillers is under [MIT with the Commons Clause](LICENSE). By sending a change you agree that it's yours to give, that it's
published under that same licence, and that the owner may also include it in commercial licences of Fillers. You keep the
copyright to your work.

For anything larger than a fix, open an issue first so nobody builds something that won't fit.

## Running from source

You need Windows, Python 3.10, Node, and FFmpeg on your PATH.

1. Run `start.bat`. The first run sets everything up, then your browser opens at `http://127.0.0.1:8765`. Close the
   black console window to quit.
2. For offline transcription, run `setup_local_models.bat` once (about 4 GB of libraries), restart, and download a model
   on the Models page.

The code calls itself TextCut, the project's first name. The backend is Python (`backend/textcut`), the interface is
Svelte (`frontend/src`), and the installed app's window is `backend/textcut/desktop.py`.

## Tests

- Backend: `backend\.venv\Scripts\python -m pytest -q backend`
- Interface: `npm --prefix frontend test` and `npm --prefix frontend run check`

## Building the installer

`python packaging/build.py` makes `packaging/dist/FillersSetup-<version>.exe`. It needs Python 3.12 or newer, Node, Rust and
Inno Setup 6. `--fast` is quicker and makes a larger file.

What the app downloads for offline transcription is pinned in `backend/textcut/assets/offline.json`, written by
`packaging/lock_offline.py`. Nothing under the GPL goes inside the installer except FFmpeg, which is a separate program.

### Releasing a version

1. Set the version in `backend/textcut/__init__.py` and add its notes at the top of `CHANGELOG.md`.
2. Commit, then push a tag: `git tag v1.2.0` and `git push origin v1.2.0`.

GitHub (`.github/workflows/release.yml`) runs the tests, builds the installer and publishes it with those notes. Installed
copies look for new releases once a day, show the notes for every version in between, check the download against
GitHub's checksum, and update when no work is running. The code is `backend/textcut/updates.py`.
