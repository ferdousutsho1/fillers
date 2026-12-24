"""Builds the installer: python packaging/build.py [--fast]

Needs Node, Rust (MSVC) and Inno Setup 6. Everything that goes inside is downloaded once into
packaging/.cache and checked against the SHA-256 below. --fast compresses less, for trying things out.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

import licences

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE, OUT = HERE / ".cache", HERE / "dist"
STAGE = CACHE / "stage"

PYTHON = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
          "cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
          "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da")
# Only the last build of a month is kept for long; the daily ones disappear after two weeks.
FFMPEG = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/"
          "ffmpeg-n8.1.3-1018-g945159fc5b-win64-gpl-shared-8.1.zip",
          "c857d67074b27ebbe31f22aaffea840dbf471d199c141b7fa89f1f18c28c4022")
WEBVIEW = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"  # always the newest, so its signature is checked


def run(*args, **kw) -> None:
    print(">", *[str(a) for a in args][:6], flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def fetch(url: str, sha: str) -> Path:
    path = CACHE / sha[:16]
    if not path.exists():
        print("downloading", url.rsplit("/", 1)[-1], flush=True)
        part = path.with_suffix(".part")
        urllib.request.urlretrieve(url, part)
        got = hashlib.sha256(part.read_bytes()).hexdigest()
        if got != sha:
            raise SystemExit(f"Checksum mismatch for {url}\n  expected {sha}\n  got      {got}")
        part.rename(path)
    return path


def webview() -> Path:
    path = CACHE / "MicrosoftEdgeWebview2Setup.exe"
    if not path.exists():
        urllib.request.urlretrieve(WEBVIEW, path)
    check = (f"$s = Get-AuthenticodeSignature -LiteralPath '{path}'; "
             "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { exit 1 }")
    # PowerShell 7 hands down its own module folder, which stops Windows PowerShell from finding this command.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    run("powershell", "-NoProfile", "-Command", check, env=env)
    return path


def version() -> str:
    text = (ROOT / "backend" / "textcut" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text)[1]


def stage() -> None:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    with tarfile.open(fetch(*PYTHON)) as t:
        t.extractall(STAGE, filter="data")
    py = STAGE / "python"
    run(py / "python.exe", "-I", "-m", "pip", "install", "--no-deps", "--no-warn-script-location",
        "--disable-pip-version-check", "-r", HERE / "requirements.lock")
    for extra in ("include", "libs", "tcl", "Scripts", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo", "Lib/ensurepip"):
        shutil.rmtree(py / extra, ignore_errors=True)

    with zipfile.ZipFile(fetch(*FFMPEG)) as z:
        (STAGE / "ffmpeg").mkdir()
        for name in z.namelist():
            base = name.rsplit("/", 1)[-1]
            if ("/bin/" in name and base and base != "ffplay.exe") or base == "LICENSE.txt":
                (STAGE / "ffmpeg" / base).write_bytes(z.read(name))
    (STAGE / "ffmpeg" / "SOURCE.txt").write_text(
        f"FFmpeg is a separate program under the GPL (see LICENSE.txt).\nThis build: {FFMPEG[0]}\n"
        "Source code: https://github.com/FFmpeg/FFmpeg and https://github.com/BtbN/FFmpeg-Builds\n", encoding="utf-8")

    app = STAGE / "app"
    shutil.copytree(ROOT / "backend" / "textcut", app / "backend" / "textcut",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "CHANGELOG.md", app / "backend" / "CHANGELOG.md")
    npm = shutil.which("npm")
    if not (ROOT / "frontend" / "node_modules").exists():
        run(npm, "ci", cwd=ROOT / "frontend")
    run(npm, "run", "build", cwd=ROOT / "frontend", stdout=subprocess.DEVNULL)
    shutil.copytree(ROOT / "frontend" / "dist", app / "frontend" / "dist")
    run(py / "python.exe", "-I", "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash",
        py / "Lib", app / "backend")

    shutil.copy2(ROOT / "LICENSE", app / "backend" / "LICENSE")
    shutil.copy2(ROOT / "LICENSE", STAGE / "LICENSE.txt")
    licences.write(STAGE, app / "backend" / "licences.json")

    env = {**os.environ, "FILLERS_VERSION": version(), "CARGO_TARGET_DIR": str(CACHE / "cargo")}
    run("cargo", "build", "--release", "--quiet", cwd=HERE / "launcher", env=env)
    shutil.copy2(CACHE / "cargo" / "release" / "Fillers.exe", STAGE / "Fillers.exe")


def iscc() -> str:
    places = [shutil.which("iscc")] + [
        str(Path(os.environ[v]) / sub / "Inno Setup 6" / "ISCC.exe")
        for v, sub in (("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""), ("ProgramFiles", "")) if v in os.environ]
    found = next((p for p in places if p and Path(p).exists()), None)
    if not found:
        raise SystemExit("Inno Setup 6 is not installed: https://jrsoftware.org/isdl.php")
    return found


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--fast", action="store_true")
    fast = a.parse_args().fast
    CACHE.mkdir(exist_ok=True)
    stage()
    run(iscc(), "/Qp", f"/DVersion={version()}", f"/DStage={STAGE}", f"/DOut={OUT}", f"/DWebView={webview()}",
        f"/DCompression={'lzma2/fast' if fast else 'lzma2/max'}", HERE / "fillers.iss")
    exe = OUT / f"FillersSetup-{version()}.exe"
    print(f"{exe}  {exe.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
