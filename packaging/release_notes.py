"""python packaging/release_notes.py v1.2.0 > notes.md

Prints that version's part of CHANGELOG.md. Stops the release when the tag, the app's version and the changelog
don't agree.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def notes(tag: str) -> str:
    app = re.search(r'__version__ = "([^"]+)"', (ROOT / "backend/textcut/__init__.py").read_text(encoding="utf-8"))[1]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise SystemExit(f"{tag} isn't a version tag like v1.2.0")
    if tag != f"v{app}":
        raise SystemExit(f"The tag is {tag}, but backend/textcut/__init__.py says {app}")
    blocks = re.split(r"(?m)^## ", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))[1:]
    if not blocks or blocks[0].split(" - ")[0].strip() != app:
        raise SystemExit(f"The newest entry in CHANGELOG.md should be {app}")
    text = blocks[0].partition("\n")[2].strip()
    if not text:
        raise SystemExit(f"CHANGELOG.md says nothing about {app}")
    return text


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(notes(sys.argv[1]))
