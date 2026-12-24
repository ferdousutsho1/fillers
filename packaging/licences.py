"""Collects the licences of everything inside the installer, for Help > Licences. Called by build.py."""
from __future__ import annotations

import json
from email.parser import HeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTICES = Path(__file__).resolve().parent / "notices"  # texts their packages leave out
UNSAID = {"clr_loader": "MIT"}  # says so only in its licence file
WORDS = ("licen", "copying", "notice")


def _texts(folder: Path) -> str:
    files = sorted(p for p in folder.rglob("*") if p.is_file() and any(w in p.name.lower() for w in WORDS))
    return "\n\n".join(p.read_text(encoding="utf-8", errors="replace").strip() for p in files)


def _python_package(info: Path) -> dict:
    meta = HeaderParser().parsestr((info / "METADATA").read_text(encoding="utf-8"))
    name = meta.get("License-Expression") or ""
    if not name:
        kinds = [c.rsplit("::", 1)[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
        name = ", ".join(kinds) or (meta.get("License") or UNSAID.get(meta["Name"], "")).strip()
    links = [u.split(",", 1)[1].strip() for u in meta.get_all("Project-URL") or []]
    return {"name": meta["Name"], "version": meta["Version"], "licence": name,
            "url": meta.get("Home-page") or (links[0] if links else f"https://pypi.org/project/{meta['Name']}/"),
            "text": _texts(info)}


def _npm_package(name: str) -> dict:
    folder = ROOT / "frontend" / "node_modules" / name
    meta = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    text = "\n\n".join(p.read_text(encoding="utf-8").strip() for p in sorted(folder.glob("LICENSE*")))
    return {"name": name, "version": meta["version"], "licence": meta["license"],
            "url": f"https://www.npmjs.com/package/{name}", "text": text}


def collect(stage: Path) -> list[dict]:
    site = stage / "python" / "Lib" / "site-packages"
    ffmpeg = stage / "ffmpeg"
    parts = [
        {"name": "FFmpeg", "version": "", "licence": "GPL-3.0-or-later (a separate program)", "url": "https://ffmpeg.org",
         "text": (ffmpeg / "SOURCE.txt").read_text(encoding="utf-8") + "\n"
         + (ffmpeg / "LICENSE.txt").read_text(encoding="utf-8", errors="replace")},
        {"name": "Python", "version": "3.12", "licence": "PSF-2.0", "url": "https://www.python.org",
         "text": (stage / "python" / "LICENSE.txt").read_text(encoding="utf-8", errors="replace")},
        {"name": "libsndfile", "version": "", "licence": "LGPL-2.1-or-later", "url": "https://libsndfile.github.io/libsndfile/",
         "text": (site / "_soundfile_data" / "COPYING").read_text(encoding="utf-8", errors="replace")},
        {"name": "Microsoft WebView2 SDK", "version": "", "licence": "BSD-3-Clause",
         "url": "https://www.nuget.org/packages/Microsoft.Web.WebView2",
         "text": (NOTICES / "webview2.txt").read_text(encoding="utf-8", errors="replace")},
        {"name": "Rust standard library", "version": "", "licence": "MIT OR Apache-2.0", "url": "https://www.rust-lang.org",
         "text": (NOTICES / "rust.txt").read_text(encoding="utf-8")},
        _npm_package("svelte"),
        *[_npm_package(f"@fontsource/{f}") for f in ("instrument-sans", "jetbrains-mono", "newsreader")],
        *[_python_package(d) for d in sorted(site.glob("*.dist-info"), key=lambda d: d.name.lower())],
    ]
    unclear = [p["name"] for p in parts if not p["licence"]]
    if unclear:
        raise SystemExit(f"No licence found for {', '.join(unclear)}")
    return parts


def write(stage: Path, to: Path) -> None:
    to.write_text(json.dumps(collect(stage), ensure_ascii=False), encoding="utf-8")
