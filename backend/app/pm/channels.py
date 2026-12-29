"""One-shot aggregate reader inside a read-only server container."""

import json
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

ET = ZoneInfo("America/New_York")
USERS = globals().get("PILOT_USERS", {})
SECRETS = Path(os.environ.get("PM_SECRETS_DIR", "/run/secrets"))


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def request(url, headers, params):
    for _ in range(3):
        r = requests.get(url, params=params, headers=headers, timeout=25, allow_redirects=False)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
        time.sleep(min(90, int(r.headers.get("Retry-After", 65))))
    raise RuntimeError("Rate limit")


def classify(channel, event, bucket, numbers):
    def count_number(target):
        phone = target.get("phoneNumber")
        if phone:
            index = numbers.setdefault(phone, len(numbers))
            bucket.setdefault("peers", set()).add(index)

    if channel == "call":
        if event["direction"] == "Inbound":
            status = {"Accepted": "accepted", "Missed": "missed", "Voicemail": "voicemail"}.get(
                event.get("result"), "otherInbound"
            )
        else:
            target = event.get("to") or {}
            if target.get("extensionNumber"):
                status = "internal"
            elif target.get("phoneNumber"):
                status = "external"
                count_number(target)
            else:
                status = "unknown"
            if event.get("result") == "Call connected":
                bucket["connected"] += 1
    elif event["direction"] == "Outbound":
        for target in event.get("to") or []:
            count_number(target)
        status = {
            "Delivered": "delivered",
            "DeliveryFailed": "failed",
            "SendingFailed": "failed",
        }.get(event.get("messageStatus"), "unconfirmed")
    else:
        return
    bucket[status] += 1


def ring(start, end, users):
    data = json.loads((SECRETS / "ringcentral.json").read_text())
    root = "https://platform.ringcentral.com/restapi/"
    r = requests.post(
        root + "oauth/token",
        auth=(data["RC_CLIENT_ID"], data["RC_CLIENT_SECRET"]),
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": data["RC_JWT"],
        },
        timeout=20,
        allow_redirects=False,
    )
    r.raise_for_status()
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}

    def pages(path, **params):
        for page in range(1, 101):
            response = request(
                root + "v1.0/account/~/extension" + path,
                headers,
                dict(params, page=page, perPage=250),
            )
            yield from response["records"]
            if not response.get("navigation", {}).get("nextPage"):
                return
            time.sleep(1.5)
        raise ValueError("Page limit")

    numbers = {}
    lines = list(pages(""))
    for uid, mail in users.items():
        (line,) = [
            x
            for x in lines
            if x.get("contact", {}).get("email", "").lower() == mail.lower()
            and x["status"] == "Enabled"
            and x["type"] == "User"
        ]
        for channel in ("call", "sms"):
            params = dict(dateFrom=iso(start), dateTo=iso(end - 1))
            if channel == "call":
                path = "call-log"
                params["view"] = "Simple"
            else:
                path = "message-store"
                params["messageType"] = "SMS"
            seen = set()
            counts = Counter()
            daily = defaultdict(Counter)
            for event in pages("/" + str(line["id"]) + "/" + path, **params):
                if event["id"] in seen:
                    continue
                if event["direction"] not in ("Inbound", "Outbound"):
                    raise ValueError("Direction unknown")
                when = datetime.fromisoformat(
                    event["startTime" if channel == "call" else "creationTime"].replace(
                        "Z", "+00:00"
                    )
                )
                if not start <= when.timestamp() < end:
                    continue
                bucket = daily[when.astimezone(ET).date().isoformat()]
                bucket["total"] += 1
                bucket["incoming" if event["direction"] == "Inbound" else "outgoing"] += 1
                classify(channel, event, bucket, numbers)
                seen.add(event["id"])
                counts[event["direction"]] += 1
            for bucket in daily.values():
                bucket["peers"] = sorted(bucket.get("peers", ()))
            yield (
                uid,
                channel,
                dict(
                    daily=daily,
                    detailed=True,
                    total=len(seen),
                    incoming=counts["Inbound"],
                    outgoing=counts["Outbound"],
                ),
            )


class GoogleOnly(Request):
    def __call__(self, url, **kwargs):
        if url != "https://oauth2.googleapis.com/token":
            raise ValueError("OAuth endpoint")
        return super().__call__(url, **kwargs)


def google_headers(mail, scope):
    creds = service_account.Credentials.from_service_account_file(
        str(SECRETS / "google-workspace.json"),
        scopes=["https://www.googleapis.com/auth/" + scope],
        subject=mail,
    )
    creds.refresh(GoogleOnly())
    return {"Authorization": "Bearer " + creds.token}


def google(mail, start, end):
    headers = google_headers(mail, "calendar.events.owned.readonly")
    params = dict(
        timeMin=iso(start),
        timeMax=iso(end),
        singleEvents="true",
        showDeleted="false",
        maxResults=2500,
        fields="nextPageToken,items(id,status,start)",
    )
    ids = set()
    daily = defaultdict(Counter)
    while True:
        page = request(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events", headers, params
        )
        for x in page.get("items", []):
            if x["status"] == "cancelled" or x["id"] in ids:
                continue
            event = x["start"]
            when = (
                datetime.fromisoformat(event["dateTime"].replace("Z", "+00:00"))
                if "dateTime" in event
                else datetime.fromisoformat(event["date"]).replace(tzinfo=ET)
            )
            if start <= when.timestamp() < end:
                ids.add(x["id"])
                daily[when.astimezone(ET).date().isoformat()]["total"] += 1
        if not page.get("nextPageToken"):
            return {"total": len(ids), "daily": daily}
        params["pageToken"] = page["nextPageToken"]


_mail_cache = {}


def gmail(mail, start, end):
    headers = google_headers(mail, "gmail.metadata")
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    params = {
        "fields": "nextPageToken,messages(id)",
        "includeSpamTrash": "false",
        "maxResults": 100,
    }
    previous = _mail_cache.setdefault(mail, {})
    current = {}
    seen = set()
    daily = defaultdict(Counter)
    counts = Counter(total=0, incoming=0, outgoing=0)
    deadline = time.monotonic() + 240

    def metadata(mid):
        if mid in previous:
            return previous[mid]
        if time.monotonic() >= deadline:
            raise TimeoutError("Gmail sync")
        data = request(
            f"{url}/{mid}", headers, {"format": "metadata", "fields": "internalDate,labelIds"}
        )
        labels = set(data.get("labelIds", []))
        direction = "outgoing" if "SENT" in labels else "incoming"
        if labels.intersection({"DRAFT", "SPAM", "TRASH"}):
            direction = None
        return int(data["internalDate"]) // 1000, direction

    # gmail.metadata does not allow a date query. Stop after a full older page.
    with ThreadPoolExecutor(max_workers=5) as pool:
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("Gmail sync")
            page = request(url, headers, params)
            ids = list(dict.fromkeys(x["id"] for x in page.get("messages", [])))
            fresh = [mid for mid in ids if mid not in seen]
            seen.update(fresh)
            older = bool(fresh) and len(fresh) == len(ids)
            for mid, (stamp, direction) in zip(fresh, pool.map(metadata, fresh), strict=True):
                if direction is not None:
                    # Keep progress across timeouts, but never publish partial counts.
                    previous[mid] = current[mid] = (stamp, direction)
                if stamp < start:
                    continue
                older = False
                if direction is None or stamp >= end:
                    continue
                bucket = daily[datetime.fromtimestamp(stamp, ET).date().isoformat()]
                for key in ("total", direction):
                    counts[key] += 1
                    bucket[key] += 1
            if older or not page.get("nextPageToken"):
                break
            params["pageToken"] = page["nextPageToken"]
    _mail_cache[mail] = current
    return {**counts, "daily": daily}


def collect(start, end, users=None):
    users = {str(k): v for k, v in (USERS if users is None else users).items()}
    if set(users) != {"10219178", "10640566"}:
        raise ValueError("Pilot only")
    out = {uid: {"daily": {}} for uid in users}
    try:
        for uid, k, v in ring(start, end, users):
            out[uid]["daily"][k] = v.pop("daily")
            out[uid][k] = v
    except Exception:
        # An unavailable source is omitted, never replaced with zero.
        pass
    for uid, mail in users.items():
        for key, reader in (("calendar", google), ("gmail", gmail)):
            try:
                v = reader(mail, start, end)
                out[uid]["daily"][key] = v.pop("daily")
                out[uid][key] = v
            except Exception:
                continue
    return out


if __name__ == "__main__":
    print(json.dumps(collect(int(sys.argv[1]), int(sys.argv[2]))))
