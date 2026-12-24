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
  other occurrences. It stays highlighted on the timeline meanwhile. **Ctrl+H**: find & replace.
- **Hotkeys follow the active panel** (the one with the faint glow). Click a panel to make it active, or set
  Settings → Active panel to *Hover*. **Space** play/pause, **Esc** deselect and the Ctrl shortcuts (**Ctrl+S** saves a
  version) work everywhere.
  - Text: **J / L** ±5 s · **← / →** ±1 s · **K** pause · **Delete** cuts. Video: the same, without Delete.
  - Waveform: **← / →** move one frame at a time (set 1–30 frames with the slider at the bottom right), skipping over
    cuts; **J / K / L** and **Delete** as in the text. Audio-only projects use the frame rate from Settings.
  - Fillers: **↑ / ↓** previous/next match · **Delete** removes it.
- **Click a word** to select it: playback jumps there, and the timeline moves to it and frames it with its length.

## Layout

Text in the middle, video right, timeline below. The Fillers and Versions panel sits left of the text: drag it by its
title bar to float it as a window (resize it from any edge or corner), and drop it on the left edge to dock it again.
Drag any border to resize (double-click it to reset); sizes and places are remembered. **Alt+scroll** or **Ctrl+scroll** over the text makes it larger or smaller.

## Several projects at once

Open projects are tabs along the top. **+** opens more (choose several files at once to open each in its own tab), the
**F** logo goes to the main menu, and a middle click or × closes a tab. Tabs come back the next time you start the app.

**Transcribe All Projects** transcribes every open project that has no transcript yet. The gear beside it picks the model,
which projects to run (tick finished ones to transcribe them again) and shows the total price for ElevenLabs. Local models
run one project at a time; ElevenLabs uploads run together, up to four at once, and word timings are then lined up on
this PC one project at a time. You can keep editing meanwhile.

## Versions

- **Versions** in the toolbar (or **Ctrl+S**) saves the transcript and every edit as they are now. Click a version to
  go back to it; you stay at the same moment in the recording.
- Nothing is lost when switching: unsaved work is kept as its own version first.
- **Re-transcribe** with another model keeps both transcripts as versions, with their word and filler counts, so you
  can switch between them and keep the better one.

## Video

Open a video like any recording (mp4, mov, mkv, mxf, avi, webm). The picture plays to the right of the text and
follows every cut. **Scroll** over it to zoom, drag to move it, double-click to fit. Export **Cut video** for the finished file.

## Timeline

- Shows the **final edit** (cut parts gone), with every word as a box on a strip above the waveform.
- **Click** selects the word there (the nearest one in a pause) and moves the playhead; **drag on the words**
  selects whole words; **drag on the waveform** selects an exact range. **Delete** cuts the selection; a click
  on the timeline (or **Esc**) deselects it. Words selected in the text are highlighted on the timeline, and the other way round.
- **Bring back part of a cut**: drag from its red line in the waveform. Drag right to let the piece before it run on,
  or left to start the piece after it sooner. It snaps to each cut-out word, the picture shows the frame at the edge,
  and it stops when everything cut there is back. **Esc** while dragging cancels.
- Cutting neighbouring words one at a time leaves nothing behind: a leftover under 0.1 s between two cuts, with no kept
  word in it, is closed automatically.
- **Drag the playhead** by its line, or drag anywhere in the empty space above the waveform (the time
  ruler, and the word strip between words); the picture and text follow. Hold it past an
  end to keep going.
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

- **Cut video (.mp4)** — the finished video, picture and sound together, at the source's size and frame rate
  (H.264, or HEVC for 10-bit footage; uses the NVIDIA card when there is one). Picture stays within a frame of the sound.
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
