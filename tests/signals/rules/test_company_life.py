import sqlite3
from datetime import date

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.rules.company_life import (
    closing_date,
    insolvency_notices,
    lifetime_months,
    mentions_liquidation,
    months_between,
    shown_months,
)
from lacis.storage.notices import NoticeFamily


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


def test_an_active_company_has_no_closing_date(builder: InvestigationBuilder) -> None:
    # GIVEN
    active = builder.company("ACTIVE", date(2024, 1, 10))

    # WHEN
    closed_on = closing_date(builder.context().entities[active])

    # THEN
    assert closed_on is None


def test_a_closed_company_gives_its_closing_date(builder: InvestigationBuilder) -> None:
    # GIVEN
    closed = builder.company("FERMEE", date(2024, 1, 10), closing_date=date(2024, 5, 10))

    # WHEN
    closed_on = closing_date(builder.context().entities[closed])

    # THEN
    assert closed_on == date(2024, 5, 10)


def test_the_lifetime_runs_from_creation_to_closing(builder: InvestigationBuilder) -> None:
    # GIVEN
    closed = builder.company("FERMEE", date(2024, 1, 10), closing_date=date(2025, 1, 10))

    # WHEN
    lifetime = lifetime_months(builder.context().entities[closed])

    # THEN
    assert lifetime == pytest.approx(366 / 30.4375)


def test_months_are_counted_between_two_dates_in_any_order() -> None:
    # WHEN
    months = months_between(date(2023, 1, 15), date(2022, 11, 10))

    # THEN
    assert months == pytest.approx(66 / 30.4375)


def test_months_are_shown_rounded_down() -> None:
    # WHEN
    shown = shown_months(2.17)

    # THEN
    assert shown == "2 mois"


def test_insolvency_notices_are_found(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("FERMEE", date(2024, 1, 10), closing_date=date(2025, 1, 10))
    builder.notice(company, NoticeFamily.REMOVAL, date(2025, 1, 20), "Radiation.")
    builder.notice(
        company, NoticeFamily.INSOLVENCY, date(2024, 6, 3), "Jugement de redressement judiciaire"
    )

    # WHEN
    notices = insolvency_notices(builder.context(), builder.context().entities[company])

    # THEN
    assert len(notices) == 1
    assert not mentions_liquidation(notices)


def test_a_liquidation_is_found_among_the_insolvency_notices(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    company = builder.company("FERMEE", date(2024, 1, 10), closing_date=date(2025, 1, 10))
    builder.notice(
        company, NoticeFamily.INSOLVENCY, date(2024, 6, 3), "Jugement de redressement judiciaire"
    )
    builder.notice(
        company,
        NoticeFamily.INSOLVENCY,
        date(2024, 9, 3),
        "Jugement de conversion en liquidation judiciaire",
    )
    notices = insolvency_notices(builder.context(), builder.context().entities[company])

    # WHEN
    liquidated = mentions_liquidation(notices)

    # THEN
    assert liquidated
