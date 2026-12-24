"""One fixed operation over the private PM volume. No credentials cross services."""

import json
import logging
import os
import socket
import time

from . import observer, store
from .report import day

log = logging.getLogger(__name__)
ADDRESS = str(store.DB.with_name("observe.sock"))


def portfolio():
    from .sync import crm_client

    packets = {}
    client = crm_client()
    try:
        try:
            rows = observer.collect(client, day(time.time()), packets)
        except ValueError as exc:
            if str(exc) != "Portfolio changed during read":
                raise
            packets.clear()
            rows = observer.collect(client, day(time.time()), packets)
    finally:
        client.close()
    return [(row, packets[row["id"]]) for row in rows]


def serve():
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as server:
                if os.path.exists(ADDRESS):
                    os.unlink(ADDRESS)
                server.bind(ADDRESS)
                os.chmod(ADDRESS, 0o660)
                server.listen(1)
                while True:
                    conn, _ = server.accept()
                    with conn:
                        try:
                            conn.settimeout(20)
                            if conn.recv(1) == b"1":
                                conn.sendall(json.dumps(portfolio(), ensure_ascii=False).encode())
                        except Exception as exc:
                            log.error("Observer read failed: %s", type(exc).__name__)
        except OSError as exc:
            log.error("PM socket unavailable: %s", type(exc).__name__)
            time.sleep(20)


def receive():
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(420)
        conn.connect(ADDRESS)
        conn.sendall(b"1")
        with conn.makefile("rb") as f:
            return json.load(f)
