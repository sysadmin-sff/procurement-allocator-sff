"""GET /measurements/metrics/pdf and the PDF builder (ADR-0063)."""

from decimal import Decimal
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

    assert "Работа замерщиков" in text and "Октябрь 2026 | 1–31 октября" in text
    assert "01 / Сравнение показателей" in text and "03 / Проданные сделки" in text
    company = body["total"]["company"]
    assert f"Выезды {company['conducted']['total']}" in text
    # «Замеры и встречи»: the measurers' columns, then «Всего».
    columns = [m["conducted"]["total"] for m in body["total"]["measurers"]]
    columns.append(company["conducted"]["total"])
    assert "Замеры и встречи " + " ".join(map(str, columns)) in text
    days = [m["visit_days"] for m in body["total"]["measurers"]] + [company["visit_days"]]
    assert "Замерных дней " + " ".join(map(str, days)) in text
    assert "Продано сделок" in text and "Конверсия по количеству" in text
    for key in (NAZAR, MATT_KEY):
        assert report_pdf.measurer_title(key) in text
    assert "Structure Cost" in text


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
    assert f"5–20 октября 2026 | {report_pdf.measurer_title(NAZAR)}" in text
    assert "Цифры за 05.10–25.10.2026 (выровнено по неделям)" in text
    assert report_pdf.measurer_title(MATT_KEY) not in text
    assert "Всего" not in text


def test_pdf_of_an_empty_range_still_builds(api):  # noqa: F811
    response = api.get(PATH, params={"from": "2026-12-01", "to": "2026-12-31"})
    assert response.status_code == 200
    text = pdf_text(response.content)
    assert "Выезды 0 выездов нет" in text
    assert "Продаж по выездам периода нет." in text
    assert "синхронизации ещё не было" in text


@pytest.mark.parametrize(
    "date_from, date_to, expected",
    [
        ("2026-11-01", "2026-11-30", "Ноябрь 2026  |  1–30 ноября"),
        ("2026-11-03", "2026-11-16", "3–16 ноября 2026"),
        ("2026-10-27", "2026-11-02", "27 октября – 2 ноября 2026"),
        ("2025-12-29", "2026-01-04", "29 декабря 2025 – 4 января 2026"),
    ],
)
def test_range_title(date_from, date_to, expected):
    assert report_pdf.range_title(date_from, date_to) == expected


def test_formatting():
    assert report_pdf.money(Decimal("752121.5")) == "$752,122"
    assert report_pdf.money(Decimal(0)) == "$0"
    assert report_pdf.percent(Decimal("30.8")) == "30.8%"
    assert report_pdf.percent(None) == "—"
    assert report_pdf.deal_label("5172", 1) == "#5172"
    assert report_pdf.deal_label("#5172", 1) == "#5172"
    assert report_pdf.deal_label(None, 31) == "сделка amo 31"
    assert report_pdf.measurer_title("Matt Measurement") == "Мэтт"
    assert report_pdf.measurer_title("Newcomer") == "Newcomer"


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
