"""Writes backend/textcut/assets/offline.json: every file the offline downloads fetch, with size and SHA-256.

python packaging/lock_offline.py   (Python 3.12, with httpx and pip). Run it after changing a version below or in
requirements.lock. A changed pack is a new download for everyone who uses it, so change them rarely.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "backend" / "textcut" / "assets" / "offline.json"
sys.path.insert(0, str(HERE.parent / "backend"))
from textcut.packs import wanted  # noqa: E402  what to leave out of the libraries

PACKS = {
    "whisper": ["faster-whisper==1.2.1", "ctranslate2==4.9.3", "av==17.1.0", "onnxruntime==1.23.2",
                "tokenizers==0.23.3", "nvidia-cublas-cu12==12.9.2.10", "nvidia-cudnn-cu12==9.29.0.40",
                "nvidia-cuda-nvrtc-cu12==12.9.86"],
    "verbatim": ["torch==2.11.0+cu128", "crisperwhisper[transformers]==2.2.0", "transformers==5.20.2",
                 "tokenizers==0.23.3", "nyra-forced-aligner==0.3.1", "phonemizer==3.6.0", "espeakng-loader==0.2.4",
                 "soxr==1.2.0", "numba==0.68.1", "llvmlite==0.50.0"],
}
MODELS = {  # id: (repo, revision)
    "crisperwhisper": ("nyralabs/CrisperWhisper2.0_large", "f4334f6e8193f2691212d49b20fa12d370e13896"),
    "crisperwhisper-medium": ("nyralabs/CrisperWhisper2.0_medium", "f011e4a7869860de1ce596391d53c18bf8853e77"),
    "faster-whisper-large-v3": ("Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478"),
    "nyra-aligner-en": ("nyralabs/nyra_forced_aligner_en", None),
}
web = httpx.Client(follow_redirects=True, timeout=60)


class Remote(io.RawIOBase):
    """Just enough of a file over HTTP to read a zip's table of contents without downloading it."""

    def __init__(self, url: str):
        self.url, self.pos = url, 0
        self.size = int(web.head(url).raise_for_status().headers["content-length"])

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, n, whence=0):
        self.pos = n + (0, self.pos, self.size)[whence]
        return self.pos

    def readinto(self, b):
        end = min(self.size, self.pos + len(b))
        if end <= self.pos:
            return 0
        data = web.get(self.url, headers={"Range": f"bytes={self.pos}-{end - 1}"}).raise_for_status().content
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def pack(name: str, reqs: list[str], base: set[str]) -> dict:
    with tempfile.TemporaryDirectory() as t:
        report = Path(t) / "r.json"
        subprocess.run([sys.executable, "-m", "pip", "install", "--dry-run", "-q", "--ignore-installed",
                        "--report", str(report), "-c", str(HERE / "requirements.lock"),
                        "--extra-index-url", "https://download.pytorch.org/whl/cu128", *reqs], check=True)
        items = json.loads(report.read_text(encoding="utf-8"))["install"]
    files, unpacked, longest = [], 0, 0
    for i in sorted(items, key=lambda i: i["metadata"]["name"].lower()):
        if re.sub(r"[-_.]+", "-", i["metadata"]["name"]).lower() in base:
            continue
        info = i["download_info"]
        url = info["url"].split("#")[0]
        assert url.endswith(".whl"), url
        remote = Remote(url)
        sha = (info.get("archive_info", {}).get("hashes") or {}).get("sha256")
        if not sha:
            sha = hashlib.sha256(web.get(url).raise_for_status().content).hexdigest()
        with zipfile.ZipFile(io.BufferedReader(remote, 1 << 18)) as z:
            kept = [e for e in z.infolist() if wanted(e.filename)]
        unpacked += sum(e.file_size for e in kept)
        longest = max([longest, *(len(e.filename) for e in kept)])
        files.append({"url": url, "size": remote.size, "sha256": sha})
    version = hashlib.sha256("".join(f["sha256"] for f in files).encode()).hexdigest()[:8]
    return {"version": version, "unpacked": unpacked, "longest_path": longest, "files": files}


def model(repo: str, rev: str | None) -> dict:
    info = web.get(f"https://huggingface.co/api/models/{repo}" + (f"/revision/{rev}" if rev else ""),
                   params={"blobs": "true"}).raise_for_status().json()
    files = []
    for s in info["siblings"]:
        path = s["rfilename"]
        if path == ".gitattributes" or path.startswith("docs/"):
            continue
        url = f"https://huggingface.co/{repo}/resolve/{info['sha']}/{path}"
        sha = (s.get("lfs") or {}).get("sha256") or hashlib.sha256(web.get(url).raise_for_status().content).hexdigest()
        files.append({"path": path, "url": url, "size": s["size"], "sha256": sha})
    return {"repo": repo, "files": files}


def main() -> None:
    base = {re.sub(r"[-_.]+", "-", line.split("==")[0]).lower()
            for line in (HERE / "requirements.lock").read_text().splitlines() if "==" in line}
    out = {"python": "3.12", "packs": {n: pack(n, r, base) for n, r in PACKS.items()},
           "models": {n: model(*m) for n, m in MODELS.items()}}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for kind in ("packs", "models"):
        for n, d in out[kind].items():
            print(f"{n}: {len(d['files'])} files, {sum(f['size'] for f in d['files']) / 1e9:.2f} GB",
                  f"-> {d['unpacked'] / 1e9:.2f} GB, longest path {d['longest_path']}" if kind == "packs" else "")


if __name__ == "__main__":
    main()
