"""Dev only: time CrisperWhisper 2.0 on a file, with and without the forced aligner.

  python backend/scripts/try_crisper.py <model_dir> <audio> [seconds]
"""
import sys
import time
from pathlib import Path

import soundfile as sf
import torch
from crisperwhisper import CrisperWhisperModel
from crisperwhisper.alignment import ForcedAligner

model_dir, audio = Path(sys.argv[1]), sys.argv[2]
seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 60
data, sr = sf.read(audio, frames=int(seconds * 48000))
clip = Path(audio).with_name("_clip.wav")
sf.write(clip, data, sr)

t = time.time()
m = CrisperWhisperModel(str(model_dir), backend="transformers", device="cuda",
                        forced_aligner=ForcedAligner(model=str(model_dir / "aligner"), device="cuda"))
print(f"load {time.time() - t:.1f}s  cuda={torch.cuda.is_available()}", flush=True)

t = time.time()
r = m.transcribe(str(clip), language="en", mode="verbatim", word_timestamps=True)
print(f"transcribe (cross-attn timings) {time.time() - t:.1f}s for {seconds:.0f}s audio", flush=True)
print(" ".join(w.word for w in r.words[:60]), flush=True)

t = time.time()
r = m.transcribe(str(clip), language="en", mode="verbatim", timing_method="forced_aligner")
print(f"transcribe + forced aligner {time.time() - t:.1f}s", flush=True)
print([(w.word, round(w.start, 2), round(w.end, 2), w.kind) for w in r.words[:25]], flush=True)
clip.unlink()
