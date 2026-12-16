"""Entry point: `python -m textcut` starts the local server and opens the browser."""
from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

from .api import create_app
from .config import load_config

HOST = "127.0.0.1"  # localhost only, never exposed to the network


def main() -> None:
    port = load_config().port
    app = create_app()
    url = f"http://{HOST}:{port}/"

    def open_browser():
        time.sleep(1.2)
        webbrowser.open(url)

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"TextCut running at {url}  (close this window to quit)")
    uvicorn.run(app, host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
