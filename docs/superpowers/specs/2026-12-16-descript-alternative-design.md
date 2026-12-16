# Descript Alternative — Design

Date: 2026-12-16
Status: draft, awaiting approval. Nothing gets built until the owner gives the go.

## 1. Intent

A local, transcript-based rough-cut tool that replaces the part of Descript the owner actually uses:
load one audio (or video+audio) file, transcribe it, remove filler words and other unwanted bits by
editing the text, then hand the cut to DaVinci Resolve for the real edit.

Why: Descript costs a subscription and runs in the cloud. Its transcription is ElevenLabs Scribe v3
(confirmed in Descript's settings), which the owner can call directly with their own API key for about
$0.20 per hour of audio. Local models give a free, offline option.

Who uses it: one person (the owner), a podcast/video editor, on their own Windows PC. Not shared, not hosted.

What success looks like: for a 20–90 minute interview, the owner can transcribe, step through and remove
"um / uh / hm / mm", fix transcript typos, and import a ready-cut timeline plus subtitles into Resolve,
faster than doing it in Descript.

## 2. Goals

1. Load one media file per project: audio-only (e.g. WAV) or video with audio.
2. Transcribe with word-level timestamps and speaker labels, using either:
   - ElevenLabs Scribe v3 via the owner's API key (default, best filler accuracy), or
   - a local model the owner chooses and downloads from inside the app.
3. Show the transcript as editable text, synced to playback (current word highlighted, click a word to seek).
4. Delete any word, sentence or range by selecting text. Deleted parts are skipped during playback
   immediately, with no re-render. Every deletion can be undone/restored.
5. Filler removal panel (modelled on Descript's, see §6).
6. Correct transcript text (typos, misheard names) without affecting audio, plus "fix all in project".
7. Export:
   - the cut audio as a sample-accurate WAV (the guaranteed-precise path into Resolve);
   - a Resolve timeline (FCPXML) that references the **original** media file with the cuts applied
     (precise if Resolve keeps sub-frame cuts, otherwise frame-snapped);
   - a subtitle file (SRT) from the corrected transcript, re-timed to the cut timeline.

## 3. Non-goals

- No final video rendering, effects, colour, music, titles or styled/animated captions. Resolve does those.
- No publishing or uploading anywhere.
- No multi-camera or multi-track projects. One file per project.
- No languages other than English for now (keep language a setting so it can be added later).
- No AI judgement of whether "like / so / you know" is a filler. Detection is word matching; the owner reviews.
- No accounts, cloud sync or collaboration.

## 4. Anti-goals (would make it a failure even if it "works")

- Cuts that sound clipped or chop real words.
- Playback that stutters or drifts out of sync with the highlighted text on 90-minute files.
- Exported timeline or subtitles that do not line up in Resolve.
- Anything that modifies or re-encodes the owner's original media file.
- The API key leaving the PC other than in requests to ElevenLabs.

## 5. Constraints

- Windows 11 PC: Python 3.10, Node 25, FFmpeg 8.1 already installed; NVIDIA RTX 5060 Ti (16 GB VRAM,
  Blackwell — needs a PyTorch build with CUDA 12.8+); 32 GB RAM.
- Typical files are 20–90 minutes. Sample: `Test File/sample.wav`
  (5:13, PCM 16-bit, 48 kHz, stereo, audio only).
- Resolve Studio 21.1 is the destination. Its edit page snaps cuts and subtitle timings to whole frames
  (40 ms at 25 fps); whether it keeps sub-frame audio cuts from an imported FCPXML is unknown and is tested
  first (§7.4). The owner wants Descript-level, sample-accurate audio cuts, so the rendered WAV export is the
  guaranteed path.

## 6. Features in detail

### 6.1 Projects
- "New project" → pick a media file. The app stores a project file (JSON) next to its own data, holding:
  media path, transcript, edits (deletions, text corrections), settings. Autosaved; undo/redo for all edits.
- Recent projects list on the start screen.
- The original media file is never touched. A preview copy is made only when needed (§7.3).

### 6.2 Transcription
- Engine picker per project: **ElevenLabs Scribe v3** (default) or any installed local model.
- ElevenLabs: send a compressed copy of the audio (made with FFmpeg) to keep uploads small; request
  word timestamps, speaker diarization and audio-event tags. API key entered in Settings, stored in a local
  config file only.
- Local models: a "Models" screen lists available models with size and notes, with Download / Delete buttons.
  Initial list (builder may adjust after testing):
  - **CrisperWhisper** — verbatim, keeps fillers, accurate word timings. (Licence is non-commercial; fine for
    the owner's own use.)
  - **faster-whisper large-v3** — fast, accurate, but tends to drop fillers; useful when fillers don't matter.
- Speaker labels: shown when the engine provides them (Scribe does). Speakers can be renamed
  ("Speaker 1" → "Joe"); names appear in the transcript and optionally in subtitles. Local speaker detection
  is not in v1.
- Long-running jobs show progress and can be cancelled.

### 6.3 Transcript editor
- Paragraphs grouped by speaker turn, with the speaker name at the start.
- Current word highlighted during playback; click any word to jump there.
- Select text → Delete (or Backspace): the range is marked deleted (struck through / dimmed, toggle to hide)
  and skipped in playback. Select a deleted range → Restore.
- Gaps/silences between words are part of the timeline too: deleting across words removes the gap between them.
- Cut padding: each cut keeps a small margin either side (default ~30 ms, adjustable in Settings) so words are
  not clipped.
- **Precision:** all editing inside the app is sample-accurate (no frame snapping), like Descript. Cut points
  are stored in samples/seconds, never frames.
- **Fine trim:** a zoomable waveform strip under the transcript shows each cut; its edges can be dragged to
  adjust exactly where the cut starts and ends, down to the millisecond, with instant playback of the result.

### 6.4 Filler removal panel
Modelled on Descript's panel:
- Search bar showing the selected filler types, a match counter ("3 / 189") and up/down buttons to step
  through matches one by one (each match is highlighted and played/selected).
- Dropdown list of filler types with counts and checkboxes:
  - ticked by default: **um, uh, hm, mm** (matched by sound, so "umm", "uhh", "hmm", "mmm" count too);
  - listed but unticked: you know, so, like, I mean, well, right, sort of, kind of, mm-hmm, repeated words
    (stutters such as "here, here"), and any others the owner adds.
- The filler list is editable in Settings (add/remove words, change defaults).
- Actions: **Remove** (current match) and **Remove all** (all matches of the ticked types). Removed fillers are
  ordinary deletions: visible, restorable, and plain cuts in the exported timeline.

### 6.5 Text correction
- Double-click/edit a word or phrase to correct its text. Corrections change only the text (subtitles and
  transcript export), never the timing or audio.
- **Fix all in project**: after correcting a word, offer "Replace all N occurrences"; plus a Find & Replace
  box for the whole transcript.
  (Builder's reading of "a button to fix all in the project" — confirm.)

### 6.6 Playback
- Play/pause, scrub bar, keyboard shortcuts (space, arrow keys, J/K/L).
- Playback skips deleted ranges seamlessly, in real time.
- Video projects show the picture above the transcript; audio projects show a waveform.

### 6.7 Export
- **Cut audio (WAV) — primary, guaranteed-precise export**: the edited audio rendered by the app at the
  source's sample rate and bit depth, with tiny crossfades at each cut to avoid clicks. Sounds exactly like
  playback in the app. Dropped into Resolve as one file. To change a cut: adjust in the app and re-export.
- **Resolve timeline (FCPXML) — editable export**: one timeline, clips cut from the original media file.
  Two modes:
  - *Precise*: exact (sample-accurate) cut times written into the FCPXML. Offered only if the early test
    (§7.4) proves Resolve 21.1 keeps sub-frame audio cut points on import.
  - *Frame-snapped*: cut points rounded outward to whole frames. Always available as a fallback.
  Frame rate: taken from the video for video files; for audio-only files a setting (default 25 fps,
  remembered). Import in Resolve via File → Import → Timeline.
- **Video projects**: picture must cut on frames. Each kept segment is given a whole-frame length for the
  picture while its audio cut stays exact, so audio/picture offset stays within half a frame (~20 ms at 25 fps)
  and never builds up across cuts.
- **Subtitles (SRT)**: built from the corrected, non-deleted words, re-timed to the cut timeline.
  Settings: words per caption (1 = word by word), max characters per line, include speaker names on/off.
  Drop onto Resolve's subtitle track.
- **Transcript (TXT)**: plain text with speaker names, optional.

### 6.8 Look and feel
- Clean, minimal interface in the spirit of Descript; built with the owner's UI/UX skills
  (frontend-design, impeccable / ui-ux-pro-max) during the build.
- **Two themes: black (dark) and white (light)**, switchable in one click, remembered; follows the system
  setting by default.
- **Responsive**: usable from a half-screen window up to a full ultrawide; panels (filler panel, settings,
  waveform) collapse or stack on narrow windows.
- **Light on the PC**:
  - small, fast frontend (Svelte rather than a heavy framework); only the visible part of a 90-minute
    transcript is drawn at any time;
  - waveform drawn from a pre-computed overview, not the raw audio;
  - local models load only while transcribing and are unloaded from GPU/RAM afterwards;
  - backend sits idle at near-zero CPU when nothing is happening; no background services.

## 7. Approaches

### 7.1 Considered
1. **Local web app (chosen).** Python engine running on the PC, interface in a browser tab, launched from a
   desktop shortcut. Python is where the local models live; browsers handle rich text editing and media well.
   Trade-off: opens as a browser tab rather than its own window; can be wrapped into a desktop window later
   without a rewrite.
2. **Electron desktop app + Python worker.** Feels most like Descript (own window, installer), but two runtimes
   to maintain, larger install, more setup. Rejected for v1.
3. **Tauri (Rust).** Smallest and fastest, but driving local AI models from Rust is much harder. Rejected.

The owner picked option 1.

### 7.2 Handoff to Resolve
Exporting files (FCPXML + SRT) was chosen because it works whether Resolve is running or not.
A later "Send to Resolve" button using Resolve Studio's scripting API is a possible add-on, not v1.

### 7.3 Builder's calls (stack and internals — owner handed these over)
- Backend: Python (FastAPI) in its own virtual environment; FFmpeg for audio extraction, previews, export.
- Frontend: TypeScript + Svelte (Vite), served by the backend; opens at `http://localhost:<port>`.
  (Svelte chosen over React for a smaller, lighter app — see §6.8.)
- Launch: a `start.bat` / desktop shortcut that starts the backend and opens the browser.
- The edit model is a list of kept time ranges derived from word timings + deletions; playback, FCPXML,
  SRT and WAV export all read from that one source so they always agree.
- Seamless skipping: for audio, schedule kept ranges with the Web Audio API; for video, play a browser-friendly
  preview copy (made with FFmpeg only when the original codec won't play in the browser) and jump over deleted
  ranges. Builder to prove this works smoothly on a 90-minute file early on.
- Data: projects and app settings in a local folder (`%APPDATA%` or inside the app folder); API key in a local
  config file, never logged.

### 7.4 Builder's calls from the review pass
- Audio-event tags from Scribe (e.g. "(laughter)") show in the transcript as greyed tags, can be deleted like
  words, and are left out of subtitles.
- When cut points are rounded to frames, kept ranges are rounded **outward** (keep slightly more), so rounding
  never clips a word.
- FCPXML references the original file by absolute path; if the file moves, Resolve's relink handles it.
- Re-transcribing a project with another engine starts a new transcript; the app warns that existing edits
  will be lost (or keeps them as a separate version).
- **First job of the build (owner's choice):** with the sample file, export a test FCPXML containing
  sub-frame cut points and import it into Resolve 21.1 (the DaVinci Resolve connector can script and inspect
  this). Check (a) an audio-only FCPXML imports cleanly and (b) whether the exact cut times survive.
  Result decides whether the *Precise* FCPXML mode ships. Fallback if audio-only FCPXML fails entirely:
  EDL or OpenTimelineIO export.

## 8. Left to the builder
- Exact UI layout and styling (clean, dark, Descript-like).
- Which local models make the final list after testing filler accuracy against the sample file.
- How waveform drawing, undo history and autosave are implemented.
- Test plan, using the sample file as the main fixture.

## 9. Open questions for the owner
- §6.5: is "fix all in project" = replace every occurrence of a corrected word (plus Find & Replace)? Assumed yes.
- §6.7: for the frame-snapped timeline fallback, is 25 fps the right default for audio-only projects?
  (It's a setting either way.)

## 10. Decisions log
- Precision: the owner wants Descript-level, sample-accurate cuts. Chosen: rendered cut WAV as the guaranteed
  export, plus a precise FCPXML if Resolve passes the early test; frame-snapped FCPXML as fallback.
- Look and feel: black and white themes, responsive, light on the PC; built with the owner's UI/UX skills.
