from datetime import UTC, date, datetime

import pytest

from lacis.signals.facts import (
    activity,
    counted,
    creation_date,
    french_date,
    parsed_date,
    written_amount,
    written_share,
    years_before,
)
from lacis.storage.entities import Entity, EntityKind

COLLECTED_AT = datetime(2026, 11, 2, tzinfo=UTC)


def company_with(attributes: dict[str, str | None]) -> Entity:
    return Entity(
        "company:100000001",
        EntityKind.COMPANY,
        "SOCIETE",
        dict(attributes),
        COLLECTED_AT,
        COLLECTED_AT,
    )


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("2022-11-10", date(2022, 11, 10)),
        ("2022-11-10T08:00:00+00:00", date(2022, 11, 10)),
        (None, None),
        ("", None),
        ("bientôt", None),
    ],
)
def test_dates_are_read_from_iso_texts(text: str | None, parsed: date | None) -> None:
    # WHEN
    found = parsed_date(text)

    # THEN
    assert found == parsed


@pytest.mark.parametrize(
    ("day", "years", "earlier"),
    [(date(2026, 11, 10), 2, date(2024, 11, 10)), (date(2024, 2, 29), 1, date(2023, 2, 28))],
    ids=["same day", "end of february"],
)
def test_years_before_keep_the_day_or_fall_back_at_the_end_of_february(
    day: date, years: int, earlier: date
) -> None:
    # WHEN
    found = years_before(day, years)

    # THEN
    assert found == earlier


def test_dates_are_written_the_french_way() -> None:
    # WHEN
    written = french_date(date(2025, 9, 1))

    # THEN
    assert written == "01/09/2025"


@pytest.mark.parametrize(
    ("count", "singular", "plural", "text"),
    [
        (0, "entreprise", "entreprises", "0 entreprise"),
        (1, "an", "ans", "1 an"),
        (2, "an", "ans", "2 ans"),
    ],
)
def test_counts_are_plural_from_two(count: int, singular: str, plural: str, text: str) -> None:
    # WHEN
    written = counted(count, singular, plural)

    # THEN
    assert written == text


@pytest.mark.parametrize(
    ("attributes", "created_on", "found_activity"),
    [
        ({"creation_date": "2022-11-10", "activity": "43.22A"}, date(2022, 11, 10), "43.22A"),
        ({"activity": None}, None, None),
    ],
    ids=["known", "unknown"],
)
def test_a_company_gives_its_creation_date_and_activity(
    attributes: dict[str, str | None], created_on: date | None, found_activity: str | None
) -> None:
    # GIVEN
    company = company_with(attributes)

    # WHEN
    facts = (creation_date(company), activity(company))

    # THEN
    assert facts == (created_on, found_activity)


@pytest.mark.parametrize(
    ("amount", "written"),
    [
        (380000, "380\u202f000\u00a0€"),
        (1250000, "1\u202f250\u202f000\u00a0€"),
        (-25000, "\u221225\u202f000\u00a0€"),
        (0, "0\u00a0€"),
        (None, "Non publié"),
    ],
)
def test_an_amount_is_written_in_euros_with_thin_spaces(amount: int | None, written: str) -> None:
    # WHEN
    text = written_amount(amount)

    # THEN
    assert text == written


@pytest.mark.parametrize(
    ("share", "written"), [(0.5, "50\u00a0%"), (0.614, "61\u00a0%"), (1.0, "100\u00a0%")]
)
def test_a_share_is_written_as_a_whole_percentage(share: float, written: str) -> None:
    # WHEN
    text = written_share(share)

    # THEN
    assert text == written
