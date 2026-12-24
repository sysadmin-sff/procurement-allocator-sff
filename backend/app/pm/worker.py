"""Long-running PM sync loop: python -m app.pm.worker (compose profile pm)."""

import logging
import os
import signal
import threading
import time
from pathlib import Path

from .analysis_reader import serve
from .observer import observe
from .sync import sync_once

INTERVAL = int(os.environ.get("PM_SYNC_SECONDS", "900"))
HEARTBEAT = Path(os.environ.get("PM_HEARTBEAT", "/tmp/pm-heartbeat"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    HEARTBEAT.touch()
    threading.Thread(target=serve, daemon=True, name="pm-reader").start()
    while not stop.is_set():
        began = time.monotonic()
        sync_once()
        observe()
        HEARTBEAT.touch()
        stop.wait(max(60, INTERVAL - (time.monotonic() - began)))


if __name__ == "__main__":
    main()
