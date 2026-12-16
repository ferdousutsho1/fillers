# End-to-end and performance check — 2026-12-16

Machine: Windows 11, RTX 5060 Ti 16 GB, 32 GB RAM. Browser: the Claude app's built-in Chromium pane.
Dev data folder: `.dev-data` (via `TEXTCUT_DATA_DIR`), so the owner's real app data was not touched.

## Flow on the 5-minute sample (placeholder transcript)

| Step | Result |
|---|---|
| Open project from recents | ✅ |
| Filler panel: um/uh/hm/mm ticked by default, others listed unticked with counts | ✅ |
| Remove all (47) → words struck through, cut marks on waveform, one undo step | ✅ |
| Playback skips cuts (edited 0:02.92 while source 0:03.54) | ✅ |
| Select words + Delete → cut; Ctrl+Z → restored | ✅ |
| Double-click word → correct text ("law" → "Law") | ✅ (bug found: case-only change didn't offer replace-all → fixed with test) |
| Export WAV + FCPXML + SRT + TXT | ✅ WAV 280.468 s = in-app edited 4:40.47; source unchanged (313.08 s); SRT shows correction; FCPXML 48 clips |

## 94-minute file (sample looped 18×, 8 186 placeholder words)

| Check | Result | Target |
|---|---|---|
| Open project → transcript visible | 186 ms | — |
| Cut (select + Delete) until UI updated | 49 ms | < 100 ms |
| JS heap | 23 MB | < 400 MB tab |
| Words in the DOM at once | 339 | bounded |
| Scroll jump: render + layout | 5–10 ms | smooth |
| Backend idle | no background work (no polling unless a job runs) | ≈ 0 % CPU |

## Real transcription: CrisperWhisper 2.0 medium (local, RTX 5060 Ti)

| Step | Result |
|---|---|
| Transcribe the 5:13 sample | ✅ 23–26 s, 869 words, verbatim ("get started here um Well, Joe Green Wood, …"), sound tags as events |
| Fillers found | um 20 · uh 11 · hm 0 · mm 0 (plus repeated words 43, so 21, like 7 …) |
| Remove all um/uh/hm/mm | ✅ 31 cuts, 0 left live (after fix — first run left 5 partly audible, see below) |
| Replace all "Green Wood" → "Greenwood" | ✅ 1, comma kept (after fix) |
| Export | ✅ WAV 300.763 s = edited length; SRT and TXT read cleanly with fillers gone |

Bugs found and fixed during this run (each with a failing test first):
- A filler right after a word (gap < padding) kept its first 30 ms → cut now starts at the filler.
- Replace-all dropped punctuation ("Green Wood," → "Greenwood") → punctuation around the match is kept.
- CrisperWhisper "[laughter]." wasn't recognised as a sound tag → handled.
- Engine findings: the CrisperWhisper v1 faster-whisper conversion produced garbled text with upstream
  faster-whisper → switched to the official crisperwhisper 2.0 package (PyTorch, CUDA 12.8). Its forced
  aligner is incompatible with every published nyra-forced-aligner, so word timings use its built-in
  cross-attention alignment.

Not exercised: ElevenLabs Scribe v3 against the real API (no key yet — mocked in tests); importing the
exported SRT into Resolve (the FCPXML import was verified in the Resolve test below).

## Resolve

See `resolve-fcpxml-test.md`: frame-snapped FCPXML imports cleanly (audio-only); precise mode is not
supported by Resolve, so the cut WAV is the sample-accurate path.
