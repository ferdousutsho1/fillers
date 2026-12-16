"""Dev only: create a demo project with a placeholder transcript (words are NOT real speech).

  TEXTCUT_DATA_DIR=.dev-data python backend/scripts/seed_demo.py <media file>
"""
import random
import sys
from pathlib import Path

from textcut.config import default_data_dir
from textcut.models import Transcript, Word
from textcut.project_store import ProjectStore

TEXT = ("So um I was going to say uh you know the thing about the law is that um it changes "
        "and uh I mean you have to keep up with it right so sort of every day kind of hmm "
        "here here was my process for for getting there um and the the rest is history mm-hmm")


def main(media: str) -> None:
    store = ProjectStore(default_data_dir() / "projects")
    p = store.create(Path(media))
    rng = random.Random(4)
    words, t, i = [], 0.4, 0
    toks = TEXT.split()
    spk = "speaker_0"
    while t < p.media.duration - 1:
        tok = toks[i % len(toks)]
        dur = 0.18 + 0.05 * len(tok) + rng.random() * 0.1
        if i % 37 == 0 and i:
            spk = "speaker_1" if spk == "speaker_0" else "speaker_0"
        if i % 53 == 17:
            words.append(Word(id=len(words), text="(laughs)", start=t, end=t + 0.6, speaker=spk, kind="event"))
            t += 0.8
        words.append(Word(id=len(words), text=tok, start=t, end=min(t + dur, p.media.duration), speaker=spk))
        t += dur + rng.choice([0.05, 0.08, 0.12, 0.3, 0.9])
        i += 1
    tr = Transcript(engine="demo", model="placeholder", words=words,
                    speakers={"speaker_0": "Speaker 1", "speaker_1": "Speaker 2"})
    store.save(p.model_copy(update={"transcript": tr, "name": p.name + " (demo transcript)"}))
    print(p.id, len(words), "words")


if __name__ == "__main__":
    main(sys.argv[1])
