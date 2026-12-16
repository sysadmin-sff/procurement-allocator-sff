"""Lead → work items (design §6.1, spec §4.1, §5)."""

from datetime import date, datetime, timezone

import pytest

from app.gantt.rules import (
    DOP_STATUS,
    build_works,
    decode_html,
    extract_deal,
    norm_text,
    parse_days,
)
from tests.gantt.leads import FIELDS, make_lead

NO_CONCRETE = ["У клиента есть уже бетон (футинг)", "Клиент делает самостоятельно"]


def works(lead):
    return build_works(lead, FIELDS, NO_CONCRETE)


def only(lead, kind, seq=0):
    [work] = [w for w in works(lead) if w.kind == kind and w.seq == seq]
    return work


def test_mount_uses_fact_date_over_plan():
    lead = make_lead(
        crew=("Бригада 1 - Шамиль", 11),
        mount_plan=date(2026, 10, 1),
        mount_fact=date(2026, 10, 5),
        mount_days=6,
        mount_status=("Утвержден", 901),
    )
    work = only(lead, "mount")
    assert work.start_date == date(2026, 10, 5)
    assert work.days == 6
    assert work.crew_enum_id == 11
    assert work.crew_label == "Бригада 1 - Шамиль"
    assert work.crew_field_id == FIELDS.crew
    assert work.status_text == "Утвержден"
    assert work.flags == ()


def test_mount_falls_back_to_plan_date():
    lead = make_lead(mount_plan=date(2026, 10, 1), mount_days=2)
    assert only(lead, "mount").start_date == date(2026, 10, 1)


def test_mount_without_crew_has_no_crew_enum():
    work = only(make_lead(mount_plan=date(2026, 10, 1), mount_days=2), "mount")
    assert work.crew_enum_id is None
    assert work.crew_label is None


def test_mount_incomplete_when_date_without_days():
    work = only(make_lead(crew=("Бригада 1", 11), mount_plan=date(2026, 10, 1)), "mount")
    assert work.flags == ("incomplete",)
    assert work.days is None


def test_mount_incomplete_when_crew_without_date():
    work = only(make_lead(crew=("Бригада 1", 11), mount_days=3), "mount")
    assert work.flags == ("incomplete",)


def test_crew_alone_is_not_a_work():
    """A crew picked before any date is «not scheduled yet», not a problem
    (parity GANTT_SPEC §4.1: a work needs a date and days)."""
    lead = make_lead(
        crew=("Бригада 1", 11),
        concrete_partner=("Рори", 21),
        dop_crew_1=("Бригада 2", 12),
        dop_comment_1="Рескрин",
    )
    assert works(lead) == []


def test_zero_days_is_incomplete():
    work = only(make_lead(mount_plan=date(2026, 10, 1), mount_days=0), "mount")
    assert work.flags == ("incomplete",)


def test_no_work_when_block_empty():
    assert works(make_lead()) == []


def test_concrete_work():
    lead = make_lead(
        concrete_partner=("Рори", 21),
        concrete_start=date(2026, 10, 3),
        concrete_days=2,
        concrete_status=("Завершён", 902),
    )
    work = only(lead, "concrete")
    assert (work.start_date, work.days, work.crew_enum_id) == (date(2026, 10, 3), 2, 21)
    assert work.crew_field_id == FIELDS.concrete_partner
    assert work.status_text == "Завершён"


def test_concrete_skipped_for_no_concrete_partner():
    lead = make_lead(
        concrete_partner=("клиент  делает САМОСТОЯТЕЛЬНО", 22),
        concrete_start=date(2026, 10, 3),
        concrete_days=2,
    )
    assert [w for w in works(lead) if w.kind == "concrete"] == []


def test_concrete_without_partner_but_dates_is_plan_row():
    work = only(make_lead(concrete_start=date(2026, 10, 3), concrete_days=2), "concrete")
    assert work.crew_enum_id is None
    assert work.flags == ()


def test_dop_mount_seq_and_status():
    lead = make_lead(
        dop_crew_2=("Бригада 1 - Шамиль", 31),
        dop_date_2=date(2026, 11, 2),
        dop_days_2="2",
        dop_comment_2="Рескрин кейджа",
        mount_status=("Утвержден", 901),
    )
    [work] = works(lead)
    assert (work.kind, work.seq) == ("dop_mount", 2)
    assert work.status_text == DOP_STATUS == "Доп работы"
    assert work.comment == "Рескрин кейджа"
    assert work.crew_field_id == FIELDS.dop_crew[1]
    assert work.days == 2


@pytest.mark.parametrize("raw", ["3", " 3 ", "3 дн", "3.0", 3, "3 дней"])
def test_dop_text_days_parsed(raw):
    work = only(make_lead(dop_date_1=date(2026, 11, 2), dop_days_1=raw), "dop_mount", 1)
    assert work.days == 3
    assert work.flags == ()


def test_dop_invalid_days_flagged():
    work = only(make_lead(dop_date_1=date(2026, 11, 2), dop_days_1="три"), "dop_mount", 1)
    assert work.flags == ("invalid_days",)
    assert work.days is None


def test_dop_concrete_uses_own_fields_and_comment():
    lead = make_lead(
        dop_concrete_partner=("Рори", 21),
        dop_concrete_date=date(2026, 11, 5),
        dop_concrete_days=1,
        dop_concrete_comment="Подлив",
    )
    work = only(lead, "dop_concrete")
    assert (work.start_date, work.days, work.comment) == (date(2026, 11, 5), 1, "Подлив")
    assert work.crew_field_id == FIELDS.dop_concrete_partner
    assert work.status_text == DOP_STATUS


def test_dop_concrete_skipped_for_no_concrete_partner():
    lead = make_lead(
        dop_concrete_partner=("Клиент делает самостоятельно", 22),
        dop_concrete_date=date(2026, 11, 5),
        dop_concrete_days=1,
    )
    assert works(lead) == []


def test_order_of_works():
    lead = make_lead(
        mount_plan=date(2026, 10, 1),
        mount_days=1,
        concrete_start=date(2026, 9, 1),
        concrete_days=1,
        dop_date_3=date(2026, 12, 1),
        dop_days_3="1",
        dop_date_1=date(2026, 12, 1),
        dop_days_1="1",
        dop_concrete_date=date(2026, 12, 1),
        dop_concrete_days=1,
    )
    assert [(w.kind, w.seq) for w in works(lead)] == [
        ("mount", 0),
        ("concrete", 0),
        ("dop_mount", 1),
        ("dop_mount", 3),
        ("dop_concrete", 0),
    ]


def test_html_entities_decoded():
    lead = make_lead(
        concrete_partner=("Хесус (Cast&amp;Pour)", 23),
        concrete_start=date(2026, 10, 3),
        concrete_days=2,
    )
    assert only(lead, "concrete").crew_label == "Хесус (Cast&Pour)"
    assert (
        decode_html("A&nbsp;&lt;b&gt; &#39;c&#39; &quot;d&quot; &apos;e&apos;")
        == "A <b> 'c' \"d\" 'e'"
    )


def test_date_is_new_york_day():
    # 2026-10-05T04:00:00Z is midnight in New York (EDT).
    ts = int(datetime(2026, 10, 5, 4, 0, tzinfo=timezone.utc).timestamp())
    lead = make_lead(mount_plan=date(2026, 1, 1), mount_days=1)
    lead["custom_fields_values"][0]["values"][0]["value"] = ts
    assert only(lead, "mount").start_date == date(2026, 10, 5)


def test_status_normalization():
    assert norm_text("  Утверждён ") == norm_text("утвержден") == "утвержден"
    assert norm_text("Пермит​  одобрен") == "пермит одобрен"
    assert norm_text(None) == ""


@pytest.mark.parametrize("raw", [0, -1, "", None, "abc", "0", "1.5"])
def test_parse_days_rejects(raw):
    assert parse_days(raw) is None


def test_extract_deal_fields():
    lead = make_lead(
        77,
        name="Smith &amp; Co",
        updated_at=1_790_000_123,
        deal_number="#20432 - B2B",
        region=("2 - North - Port Charlotte", 41),
        materials_status=("Заказано", 51),
        mount_status=("Утвержден", 901),
        concrete_status=("Не делаем", 902),
    )
    deal = extract_deal(lead, FIELDS)
    assert deal.lead_id == 77
    assert deal.name == "Smith & Co"
    assert deal.deal_number == "#20432 - B2B"
    assert deal.pipeline_id == 8740506
    assert deal.region == "2 - North - Port Charlotte"
    assert deal.materials_status == "Заказано"
    assert (deal.mount_status, deal.mount_status_enum_id) == ("Утвержден", 901)
    assert (deal.concrete_status, deal.concrete_status_enum_id) == ("Не делаем", 902)
    assert deal.amo_updated_at == datetime.fromtimestamp(1_790_000_123, timezone.utc)


def test_extract_deal_empty_number_is_none():
    assert extract_deal(make_lead(deal_number="  "), FIELDS).deal_number is None
