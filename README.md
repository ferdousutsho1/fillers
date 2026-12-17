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

## Word timing (why cuts land on the words)

Speech models guess where each word is from their own attention, which drifts 50–300 ms, enough to
chop a word's end or leave half an "um" behind. So after transcribing, Fillers force-aligns the
transcript to the audio (nyra-forced-aligner, English): every word, um and uh is placed on its actual
sounds, to 10 ms. A 5-minute file takes about 5 s, a 90-minute one about 25 s on the GPU.

Each cut edge is then moved to the quietest moment nearby, so a word's tail, a breath or the start of
the next word is never clipped. Stutters ("I I") are split at the dip between the two.

Projects transcribed before this sharpen their timings automatically the first time they're opened
(**Sharpen timings** in the toolbar does it by hand); their word cuts move to match, and cuts you
shaped by hand stay where they are. The timing model (~1.2 GB) downloads once, the first time it's
needed, into the models folder.

## Editing

- **Select words → Delete** cuts them (select deleted words → Delete restores). **Ctrl+Z / Ctrl+Shift+Z** undo/redo.
- **Fillers** panel: um / uh / hm / mm ticked by default; tick others, step through with ▲▼, Remove or Remove all.
  Only the filler is removed — any pause after it stays. Fillers and repeated words are underlined in the text.
- **Double-click a word** to fix its text (subtitles only, audio untouched); Fillers offers to replace the
  other occurrences. **Ctrl+H**: find & replace.
- **Space** play/pause · **J / L** ±5 s · **← / →** ±1 s · click a word to jump there (the timeline follows).

## Timeline

- Shows the **final edit** (cut parts gone), with every word as a box on a strip above the waveform.
- **Click** selects the word there (the nearest one in a pause) and moves the playhead; **drag on the words**
  selects whole words; **drag on the waveform** selects an exact range. **Delete** cuts the selection. Words
  selected in the text are highlighted on the timeline, and the other way round.
- **Scroll** or **Ctrl+scroll** moves through time · **Alt+scroll** zooms (down to 0.5 ms per pixel) ·
  **Shift+scroll** makes it taller or shorter (or drag its top edge). The height is remembered.
- **Original** (top right) shows the whole recording with cuts shaded: drag a cut's red edges to trim it to the sample.

## Cut styles

Every cut is a plain cut unless you choose otherwise. Click a cut's marker (▼ in the ruler) to change it,
or pick **Remove as** in the Fillers panel before removing:

- **Plain cut** — removed completely.
- **Silence** — keeps its length, muted (video keeps its picture).
- **Gap** — a shorter muted pause (never longer than what it replaces).
- **Crossfade** (5–100 ms, default 20) — the two sides fade into each other. Use it where a cut sounds harsh.

The WAV has every style baked in. The Resolve timeline mutes silence and gaps (−96 dB on the clip) and
writes crossfades as plain cuts — add your own in Resolve, or use the WAV. Default gap and crossfade
lengths are in Settings.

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
