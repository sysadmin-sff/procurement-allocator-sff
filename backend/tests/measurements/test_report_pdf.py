"""GET /measurements/metrics/pdf and the PDF builder (ADR-0063)."""

from io import BytesIO
from urllib.parse import unquote

import pytest
from pypdf import PdfReader

from app.auth.cookies import SESSION_COOKIE
from app.core.database import SessionLocal
from app.measurements import report_pdf
from app.measurements.router import get_now
from tests.measurements.test_metrics import MATT_KEY, NAZAR, NOW, Seed, seed_reference
from tests.measurements.test_metrics_api import api  # noqa: F401  (fixture)

PATH = "/measurements/metrics/pdf"


@pytest.fixture
def seeded(api):  # noqa: F811
    with SessionLocal() as db:
        seed_reference(Seed(db))
    return api


def pdf_text(content: bytes) -> str:
    """All pages' text, whitespace collapsed: table cells come out one per line."""
    text = " ".join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)
    return " ".join(text.split())


def test_pdf_is_a_download_named_after_the_requested_range(seeded):
    response = seeded.get(PATH, params={"from": "2026-10-01", "to": "2026-10-31"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="measurements_2026-10-01_2026-10-31.pdf"')
    assert unquote(disposition.split("filename*=UTF-8''")[1]) == "Замеры 01.10–31.10.2026.pdf"
    assert response.content.startswith(b"%PDF")


def test_pdf_carries_the_numbers_of_the_metrics_response(seeded):
    params = {"from": "2026-10-01", "to": "2026-10-31"}
    body = seeded.get("/measurements/metrics", params=params).json()
    text = pdf_text(seeded.get(PATH, params=params).content)

    assert "Замеры за 01.10–31.10.2026" in text
    assert "Сводка" in text and "По периодам (по месяцам)" in text
    company = body["total"]["company"]
    # Company row of the summary: label, M1 and its breakdown, as in the API.
    conducted = company["conducted"]
    assert (
        f"Компания {conducted['total']} {conducted['primary']} {conducted['additional']} "
        f"{conducted['legacy']} {company['sales']}"
    ) in text
    assert company["per_visit_day"] in text and company["per_week_avg"] in text
    for key in (NAZAR, MATT_KEY):
        assert key in text
    assert "Октябрь 2026" in text and "Итого" in text


def test_pdf_follows_the_filter_and_says_how_the_range_was_aligned(seeded):
    text = pdf_text(
        seeded.get(
            PATH,
            params={
                "from": "2026-10-05",
                "to": "2026-10-20",
                "group_by": "week",
                "measurer": NAZAR,
            },
        ).content
    )
    assert "Замеры за 05.10–20.10.2026" in text
    assert "Группировка по неделям" in text
    assert "показано 05.10–25.10.2026 (выровнено по неделям)" in text
    assert f"замерщик: {NAZAR}" in text
    assert f"Компания (фильтр: {NAZAR})" in text
    assert MATT_KEY not in text
    assert "05.10–11.10.2026" in text


def test_pdf_of_an_empty_range_still_builds(api):  # noqa: F811
    response = api.get(PATH, params={"from": "2026-12-01", "to": "2026-12-31"})
    assert response.status_code == 200
    text = pdf_text(response.content)
    assert "Компания 0 0 0 0 0" in text
    assert "синхронизации ещё не было" in text


def test_invalid_range_is_422(api):  # noqa: F811
    response = api.get(PATH, params={"from": "2026-11-10", "to": "2026-11-01"})
    assert response.status_code == 422


def test_missing_font_is_503(api, monkeypatch):  # noqa: F811
    def missing(*_args, **_kwargs):
        raise report_pdf.PdfFontMissing("no font")

    monkeypatch.setattr(report_pdf, "build_metrics_pdf", missing)
    response = api.get(PATH)
    assert response.status_code == 503
    assert "шрифта" in response.json()["detail"]


def test_pdf_needs_module_access(client, enabled_app, make_user, make_session, sync_tables_clean):
    enabled_app.dependency_overrides[get_now] = lambda: NOW
    client.cookies.set(SESSION_COOKIE, str(make_session(make_user(role="employee")).id))
    assert client.get(PATH).status_code in (403, 404)


def test_font_candidates_start_with_the_image_package():
    assert report_pdf.FONT_CANDIDATES[0][0] == "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


@pytest.mark.parametrize(
    "date_from, date_to, expected",
    [
        ("2026-11-01", "2026-11-30", "Замеры 01.11–30.11.2026.pdf"),
        ("2025-12-29", "2026-01-04", "Замеры 29.12.2025–04.01.2026.pdf"),
    ],
)
def test_filename(date_from, date_to, expected):
    assert report_pdf.filename(date_from, date_to) == expected
