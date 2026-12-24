"""The installed app: the local server shown in its own window, with no console and no browser tab.

`python -m textcut.desktop`, or Fillers.exe once installed. `python -m textcut` still uses the browser.
"""
from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
from pathlib import Path

import httpx

from .config import default_data_dir, load_config

HOST = "127.0.0.1"
TITLE = "Fillers"
ASSETS = Path(__file__).parent / "assets"
SPLASH_SECONDS = 2.6  # the length of assets/startup.svg
MEDIA_TYPES = "Media (*.wav;*.mp3;*.m4a;*.aac;*.flac;*.ogg;*.mp4;*.mov;*.mkv;*.mxf;*.avi;*.webm)"
WORK = {"transcribe": "a transcription", "retime": "word timing", "export": "an export", "download": "a model download",
        "move": "moving your offline files", "update": "downloading an update"}
log = logging.getLogger(__name__)


def bundle_root() -> Path | None:
    """The install folder, or None when running from the source code. Set by Fillers.exe."""
    root = os.environ.get("FILLERS_ROOT")
    return Path(root) if root else None


def use_bundled_tools(root: Path) -> None:
    """Put the FFmpeg that came with the app ahead of any other on this PC."""
    os.environ["PATH"] = os.pathsep.join([str(root / "ffmpeg"), os.environ.get("PATH", "")])


def instance_state(port: int, timeout: float = 2.0) -> str:
    """Who has the port: "free", "fillers" (already running) or "busy" (some other program)."""
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((HOST, port))  # instant; connecting to an unused port takes Windows 2 s to refuse
            return "free"
        except OSError:
            pass
    try:
        r = httpx.get(f"http://{HOST}:{port}/api/app", timeout=timeout, trust_env=False)
        return "fillers" if r.json().get("name") == "fillers" else "busy"
    except (httpx.HTTPError, ValueError, AttributeError):
        return "busy"


def busy_jobs(jobs) -> list[str]:
    """What's still running, in words for the closing question."""
    names = [WORK.get(j.kind.split(":")[0], "some work") for j in jobs.running()]
    return list(dict.fromkeys(names))


class Splash:
    """The starting animation: ends when the clip has played, or at once when clicked."""

    def __init__(self, length: float):
        self.length = length
        self._end = time.monotonic() + length
        self._skipped = threading.Event()

    def begin(self) -> None:
        """The clip is on screen now, so count from here."""
        self._end = time.monotonic() + self.length

    def skip(self) -> None:
        self._skipped.set()

    def wait(self) -> None:
        while not self._skipped.is_set() and (left := self._end - time.monotonic()) > 0:
            self._skipped.wait(min(left, 0.05))


def splash_html() -> str:
    svg = (ASSETS / "startup.svg").read_text(encoding="utf-8")
    return f"""<!doctype html><meta charset="utf-8"><title>{TITLE}</title>
<style>html,body{{margin:0;height:100%;background:#000;overflow:hidden;cursor:default}}svg{{display:block}}</style>
{svg}
<script>
  const skip = () => window.pywebview?.api?.skip();
  addEventListener('pointerdown', skip);
  addEventListener('keydown', skip);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) addEventListener('pywebviewready', skip);
</script>"""


class SplashApi:
    """The only thing the page may ask of Python directly; everything else goes through the server."""

    def __init__(self, splash: Splash):
        self._splash = splash

    def skip(self) -> None:
        self._splash.skip()


class AppWindow:
    """What the server needs from the window: file pickers, and coming to the front."""

    def __init__(self):
        self.view = None
        self.closing_for_update = False

    def pick(self, kind: str):
        import webview
        if kind == "folder":
            got = self.view.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            got = self.view.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=kind == "files",
                                               file_types=(MEDIA_TYPES, "All files (*.*)"))
        got = (got,) if isinstance(got, str) else tuple(got or ())
        return got if kind == "files" else (got[0] if got else None)

    def focus(self) -> None:
        self.view.restore()
        self.view.show()
        self.view.on_top = True  # Windows only lets a background app come forward this way
        self.view.on_top = False

    def close(self) -> None:
        """Close without the question about running work; the caller has made sure there is none."""
        self.closing_for_update = True
        self.view.destroy()


def _message(text: str, ask: bool = False) -> bool:
    flags = (0x4 | 0x30 | 0x100) if ask else 0x40  # Yes/No with a warning sign and No preselected, or just OK
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags | 0x10000) == 6


def _setup_logging(data_dir: Path) -> Path:
    path = data_dir / "logs" / "fillers.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    # A windowed program has no console: give libraries that print somewhere harmless to do it.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    return path


def _only_instance() -> bool:
    """False when another Fillers window is open or still starting. The name is freed when this process ends."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "Fillers-app-window")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _show_running(port: int) -> bool:
    ctypes.windll.user32.AllowSetForegroundWindow(-1)
    try:
        r = httpx.post(f"http://{HOST}:{port}/api/window/focus", headers={"X-TextCut": "1"}, timeout=5, trust_env=False)
        return bool(r.json().get("focused"))
    except (httpx.HTTPError, ValueError):
        return False


def _start_server(app, port: int):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning", log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("the local server stopped while starting")
        time.sleep(0.02)
    return server, thread


def main() -> None:
    root = bundle_root()
    if root:
        use_bundled_tools(root)
    data = default_data_dir()
    log_path = _setup_logging(data)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Fillers")
    port = load_config().port

    first = _only_instance()
    state = instance_state(port)
    deadline = time.monotonic() + 20
    while not first and state == "free" and time.monotonic() < deadline:  # the other one is still starting
        time.sleep(0.2)
        state = instance_state(port)
    if state == "fillers":
        if not _show_running(port):
            _message("Fillers is already open in your browser. Close its black console window, then try again.")
        return
    if state == "busy":
        _message(f"Another program is using port {port}, which Fillers needs. Close that program and try again.")
        return

    import webview

    from .api import create_app
    window, splash = AppWindow(), Splash(SPLASH_SECONDS)
    animate = load_config().startup_animation
    if not animate:
        splash.skip()
    running: dict = {}

    def boot():
        try:
            app = create_app(window=window)
            app.state.updates.watch()
            running["jobs"] = app.state.textcut.jobs
            running["server"], running["thread"] = _start_server(app, port)
        except Exception:
            log.exception("could not start")
            _message(f"Fillers could not start. The details are in:\n{log_path}")
            window.view.destroy()
            return
        splash.wait()
        window.view.load_url(f"http://{HOST}:{port}/")

    def closing():
        work = busy_jobs(running["jobs"]) if "jobs" in running and not window.closing_for_update else []
        if work and not _message(f"Fillers is still working on {' and '.join(work)}.\n\n"
                                 "Close anyway? That work will be stopped.", ask=True):
            return False
        return None

    page = splash_html() if animate else "<body style='background:#000'>"
    window.view = webview.create_window(TITLE, html=page, js_api=SplashApi(splash), width=1440, height=900,
                                        min_size=(900, 600), maximized=True, background_color="#000000",
                                        text_select=True)
    window.view.events.closing += closing
    window.view.events.loaded += splash.begin
    icon = ASSETS / "fillers.ico"
    webview.start(boot, private_mode=False, storage_path=str(data / "webview"),
                  icon=str(icon) if icon.exists() else None)

    if "jobs" in running:
        for j in running["jobs"].running():
            running["jobs"].cancel(j.id)
    if "server" in running:
        running["server"].should_exit = True
        running["thread"].join(3)
    logging.shutdown()
    os._exit(0)  # a cancelled job may still be inside a long library call; don't linger for it


if __name__ == "__main__":
    main()
