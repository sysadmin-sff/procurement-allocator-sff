"""Sent to the existing measurements container via stdin."""

import json
import os
import sys

from pydantic import SecretStr

from app.amo.client import AmoClient


def collect(c, start, end):
    if c.get_object("/account")["id"] != 32002014:
        raise ValueError("Unexpected account")
    people = {10219178, 10640566}

    def fetch(path, params):
        return [x for batch in c.iter_pages("/" + path, path, params) for x in batch]

    types = {
        x["id"]: x["name"]
        for x in c.get_object("/account?with=task_types")["_embedded"]["task_types"]
    }
    users = {
        u["id"]: u["email"]
        for u in fetch("users", [])
        if u["id"] in people and u["rights"]["is_active"]
    }
    if set(users) != people or any(
        not m.lower().endswith("@screen-factory-florida.com") for m in users.values()
    ):
        raise ValueError("Unexpected user")
    tasks = {}
    for params in [
        [("filter[complete_till][from]", start), ("filter[complete_till][to]", end - 1)],
        [("filter[updated_at][from]", start - 86400)],
        [("filter[is_completed]", 0)] + [("filter[responsible_user_id][]", i) for i in people],
    ]:
        tasks.update({x["id"]: x for x in fetch("tasks", params)})
    events = {}
    for group in [
        ("task_deadline_changed", "entity_responsible_changed"),
        ("task_completed", "task_result_added", "task_deleted"),
    ]:
        for x in fetch(
            "events",
            [("filter[entity]", "task"), ("filter[created_at][from]", start)]
            + [("filter[type][]", t) for t in group],
        ):
            events[x["id"]] = x

    def compact(x):
        key = "task_deadline" if x["type"] == "task_deadline_changed" else "responsible_user"

        def val(side):
            for v in x[side]:
                if key in v:
                    return v[key].get("timestamp", v[key].get("id"))
            return None

        return [
            x["type"],
            x["created_at"],
            x["created_by"],
            val("value_before"),
            val("value_after"),
        ]

    keep = {i for i, x in tasks.items() if x["responsible_user_id"] in people}
    for x in events.values():
        if x["type"] == "entity_responsible_changed" and people.intersection(compact(x)[3:]):
            keep.add(x["entity_id"])
    old = [i for i in keep if i in tasks and tasks[i]["created_at"] < start]
    for off in range(0, len(old), 10):
        batch = old[off : off + 10]
        for x in fetch(
            "events", [("filter[entity]", "task")] + [("filter[entity_id][]", i) for i in batch]
        ):
            if x["entity_id"] not in batch:
                raise ValueError("Invalid history filter")
            if x["created_at"] < start and x["type"] in (
                "task_completed",
                "task_result_added",
                "task_deadline_changed",
                "entity_responsible_changed",
                "task_added",
            ):
                events[x["id"]] = x
    history = {i: [] for i in keep}
    for x in events.values():
        if x["entity_id"] in history:
            history[x["entity_id"]].append(compact(x))
    rows = []
    for i in sorted(keep.intersection(tasks)):
        t = tasks[i]
        if t["created_at"] >= end:
            continue
        rows.append(
            dict(
                id=i,
                owner=t["responsible_user_id"],
                due=t["complete_till"],
                created=t["created_at"],
                closed=t["is_completed"],
                result=bool(((t.get("result") or {}).get("text") or "").strip()),
                kind=types.get(t["task_type_id"], "Задача"),
                entity=t["entity_type"],
                entity_id=t["entity_id"],
                history=sorted(history[i], key=lambda v: v[1]),
            )
        )
    return dict(users=users, rows=rows, missing=len(keep.difference(tasks)))


if __name__ == "__main__":
    client = AmoClient(
        os.environ["MEASUREMENTS_AMO_BASE_URL"],
        SecretStr(os.environ["MEASUREMENTS_AMO_ACCESS_TOKEN"]),
    )
    try:
        print(json.dumps(collect(client, int(sys.argv[1]), int(sys.argv[2]))))
    finally:
        client.close()
