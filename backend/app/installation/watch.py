"""Watch one local export. Only reimport a complete, changed workbook."""

import argparse
import hashlib
import io
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import httpx

from app.core.database import SessionLocal
from app.installation.months import ZONE, ensure_months
from app.installation.snapshot import parse, save


def download(link, client):
    """Only HTTPS Google Sheets and its signed export redirect, no browser credentials."""
    match = re.fullmatch(r"https://docs\.google\.com/spreadsheets/d/([\w-]+)/edit(?:[?#].*)?", link)
    if not match:
        raise ValueError("Expected a Google Sheets edit link")
    url = httpx.URL(f"https://docs.google.com/spreadsheets/d/{match[1]}/export?format=xlsx")
    for _ in range(4):
        if url.scheme != "https" or not (
            url.host == "docs.google.com" or url.host.endswith(".googleusercontent.com")
        ):
            raise ValueError("Unexpected redirect or Google sign-in required")
        with client.stream("GET", url, follow_redirects=False) as result:
            if result.is_redirect:
                url = url.join(result.headers["location"])
                continue
            result.raise_for_status()
            data = bytearray()
            for block in result.iter_bytes():
                data.extend(block)
                if len(data) > 32 * 1024 * 1024:
                    raise ValueError("Export too large")
            if not data.startswith(b"PK"):
                raise ValueError("Expected an XLSX workbook")
            return bytes(data)
    raise ValueError("Too many redirects")


def refresh(db, path, previous, link=None):
    if db.get_bind().url.host not in ("localhost", "127.0.0.1"):
        raise ValueError("Local database required")
    ensure_months(db, datetime.now(ZONE).date())
    if link:
        with httpx.Client(timeout=45, trust_env=False) as client:
            data = download(link, client)
    else:
        data = path.read_bytes()
    checksum = hashlib.sha256(data).digest()
    if checksum != previous:
        snapshot = parse(io.BytesIO(data))
        save(db, *snapshot)
        logging.info(
            "Imported %d rows, %d unlinked IDs", len(snapshot[0]), len(snapshot[-1]["unlinked"])
        )
    return checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path)
    source.add_argument("--sheet")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    checksum = None
    while True:
        try:
            with SessionLocal() as db:
                checksum = refresh(db, args.file, checksum, args.sheet)
        except Exception as exc:
            logging.error("Import skipped (%s). Will retry in one minute.", type(exc).__name__)
        time.sleep(60)
