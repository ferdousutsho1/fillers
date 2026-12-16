# 𝙵̶ Fillers

A local, transcript-based rough-cut tool: open a recording, transcribe it, strike out fillers and anything
else by editing the text, then hand DaVinci Resolve a clean cut. Runs on this PC; nothing is uploaded except
the audio you send to ElevenLabs (if you use it).

## Start

1. Double-click **`start.bat`**. The first run sets everything up (Python environment + interface build).
2. Your browser opens at `http://127.0.0.1:8765`. Close the black console window to quit.

Optional, for offline transcription on your GPU: run **`setup_local_models.bat`** once (~4 GB of
libraries), restart Fillers, then download a model on the **Models** page.

## Transcription engines

| Engine | Where | Fillers | Speakers | Cost |
|---|---|---|---|---|
| ElevenLabs Scribe v3 | API (add your key in Settings) | best | yes | ~$0.20 per hour of audio |
| CrisperWhisper 2.0 large / medium | local GPU | yes (verbatim) | no | free (non-commercial licence) |
| Whisper large-v3 | local GPU | some | no | free |

## Editing

- **Select words → Delete** cuts them (select deleted words → Delete restores). **Ctrl+Z / Ctrl+Shift+Z** undo/redo.
- **Open a file** with the button, by pasting its path, or by dragging it from Explorer onto the start screen. A dropped file is found on your drives by name, size and date and opened in place; if it can't be found, Fillers offers to copy it into its own folder.
- **Fillers** panel: um / uh / hm / mm ticked by default; tick others, step through with ▲▼, Remove or Remove all.
- **Double-click a word** to fix its text (subtitles only, audio untouched); Fillers offers to replace the
  other occurrences. **Ctrl+H**: find & replace.
- **Waveform**: scroll to zoom (down to 0.5 ms per pixel), drag a cut's red edges to fine-trim to the sample.
- **Space** play/pause · **J / L** ±5 s · **← / →** ±1 s · click a word to jump there.

## Export (Ctrl+E)

- **Cut audio (.wav)** — sample-accurate, exactly what you hear. The precise way into Resolve.
- **Resolve timeline (.fcpxml)** — editable clips on your original file (File → Import → Timeline).
  Resolve snaps cuts to frames, so this one is frame-accurate (see `docs/superpowers/notes/resolve-fcpxml-test.md`).
- **Subtitles (.srt)** — from the corrected transcript, timed to the edit; words per caption (1 = word by word).
- **Transcript (.txt)**.

Exports go next to the original file as `<name> - Fillers Removed.<ext>`. The original file is never modified.

## Where things are kept

- Settings and API key: `%APPDATA%\TextCut\config.json` (the key never leaves this PC except to ElevenLabs).
- Projects: `%APPDATA%\TextCut\projects\`. Local models: `%APPDATA%\TextCut\models\`.
(The folder keeps its original name, TextCut, so existing settings and projects carry over.)

## Development

- Backend tests: `backend\.venv\Scripts\python -m pytest -q backend`
- Frontend tests / build: `npm --prefix frontend test`, `npm --prefix frontend run build`
- Design and plan: `docs/superpowers/`
