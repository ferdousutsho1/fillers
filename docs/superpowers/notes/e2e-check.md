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

## Resolve

See `resolve-fcpxml-test.md`: frame-snapped FCPXML imports cleanly (audio-only); precise mode is not
supported by Resolve, so the cut WAV is the sample-accurate path.
