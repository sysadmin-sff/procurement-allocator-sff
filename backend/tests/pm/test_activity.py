import json
from collections import Counter
from datetime import date

from app.pm.channels import classify
from app.pm.report import activity, midnight


def test_call_breakdown():
    bucket = Counter()
    numbers = {}
    for target in [{"phoneNumber": "123"}, {"extensionNumber": "01", "phoneNumber": "345"}, {}]:
        classify(
            "call", dict(direction="Outbound", to=target, result="Call connected"), bucket, numbers
        )
    for result in ["Accepted", "Missed", "Voicemail", "Unknown"]:
        classify("call", dict(direction="Inbound", result=result), bucket, numbers)
    assert bucket == dict(
        peers={0},
        external=1,
        internal=1,
        unknown=1,
        connected=3,
        accepted=1,
        missed=1,
        voicemail=1,
        otherInbound=1,
    )


def test_unique_numbers_across_users_and_days_and_no_numbers_in_response():
    numbers = {}

    def user(day, status, phone):
        bucket = Counter(total=1, outgoing=1)
        classify(
            "sms",
            dict(direction="Outbound", to=[{"phoneNumber": phone}], messageStatus=status),
            bucket,
            numbers,
        )
        bucket["peers"] = list(bucket["peers"])
        return {"sms": {"detailed": True}, "daily": {"sms": {day: bucket}}}

    a = user("2026-12-22", "Delivered", "5551234")
    b = user("2026-12-22", "DeliveryFailed", "5551234")
    a["daily"]["sms"].update(user("2026-12-23", "Sent", "5555678")["daily"]["sms"])
    start = midnight(date(2026, 12, 22))
    assert "555" not in json.dumps([a, b])
    assert activity([a, b], "sms", start, start + 86400, True) == dict(
        total=2, outgoing=2, incoming=0, delivered=1, failed=1, unconfirmed=0, uniqueNumbers=1
    )
    counts = activity([a, b], "sms", start, start + 172800, False)
    assert counts["uniqueNumbers"] == 2 and counts["unconfirmed"] == 1
    assert activity([a, {}], "sms", start, start + 86400, True) is None
    del b["sms"]["detailed"]
    assert "delivered" not in activity([a, b], "sms", start, start + 86400, True)
