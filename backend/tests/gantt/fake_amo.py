"""An in-memory amo for the gantt sync, behind httpx.MockTransport."""

import copy
from collections.abc import Callable

import httpx
from pydantic import SecretStr

from app.amo.client import AmoClient

BASE_URL = "https://example.amocrm.com"
TOKEN = SecretStr("test-token-not-a-real-secret")


class FakeAmo:
    def __init__(self):
        self.leads: dict[int, dict] = {}
        self.custom_fields: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.fail_when: Callable[[httpx.Request], httpx.Response | None] | None = None
        self.page_size = 250

    def add(self, lead: dict) -> None:
        self.leads[lead["id"]] = lead

    def client(self) -> AmoClient:
        return AmoClient(
            BASE_URL, TOKEN, transport=httpx.MockTransport(self._handle), sleep=lambda s: None
        )

    def calls_to(self, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == f"/api/v4{path}"]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_when is not None:
            failure = self.fail_when(request)
            if failure is not None:
                return failure
        path = request.url.path.removeprefix("/api/v4")
        params = request.url.params
        if path == "/leads":
            ids = {int(v) for v in params.get_list("filter[id][]")}
            pipelines = {int(v) for v in params.get_list("filter[pipeline_id][]")}
            since = int(params.get("filter[updated_at][from]", 0))
            found = [
                lead
                for lead in self.leads.values()
                if (not ids or lead["id"] in ids)
                and (not pipelines or lead["pipeline_id"] in pipelines)
                and lead["updated_at"] >= since
            ]
            return self._paged("leads", found, request)
        if path == "/leads/custom_fields":
            return self._paged("custom_fields", self.custom_fields, request)
        raise AssertionError(f"unexpected amo call: {request.url}")

    def _paged(self, key: str, rows: list[dict], request: httpx.Request) -> httpx.Response:
        if not rows:
            return httpx.Response(204)
        number = int(request.url.params.get("page", 1))
        start = (number - 1) * self.page_size
        links: dict = {}
        if start + self.page_size < len(rows):
            query = request.url.params.set("page", str(number + 1))
            links["next"] = {"href": f"{BASE_URL}{request.url.path}?{query}"}
        body = {
            "_links": links,
            "_embedded": {key: copy.deepcopy(rows[start : start + self.page_size])},
        }
        return httpx.Response(200, json=body)
