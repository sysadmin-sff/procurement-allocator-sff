"""Exit 1 when the PM sync loop has not completed an attempt for too long."""

import sys
import time

from .worker import HEARTBEAT, INTERVAL

try:
    age = time.time() - HEARTBEAT.stat().st_mtime
except OSError:
    sys.exit(1)
sys.exit(0 if age < 2 * INTERVAL + 1200 else 1)
