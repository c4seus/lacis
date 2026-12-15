import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lacis.storage.entities import CollectedEntity, company_identifier
from lacis.storage.finances import CollectedFinances, FinanceStore, FinancialYear
from lacis.storage.graph_store import GraphStore
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.responses import (
    CollectedResponse,
    ResponseSource,
    ResponseStore,
    ResponseSummary,
)

FIRST_COLLECTION = datetime(2026, 11, 2, 23, 11, tzinfo=UTC)
SECOND_COLLECTION = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)
COMPANY = company_identifier("333333333")
FIRST_YEARS = (FinancialYear(2023, 395000, None), FinancialYear(2022, 410000, 12000))
SECOND_YEARS = (FinancialYear(2024, 380000, -25000), FinancialYear(2023, 395000, 8000))


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    library = InvestigationLibrary(tmp_path)
    library.create("chauffage-des-tilleuls", "")

    with library.open("chauffage-des-tilleuls") as opened:
        yield opened.connection


@pytest.fixture
def finance_store(connection: sqlite3.Connection) -> FinanceStore:
    GraphStore(connection).save_entity(
        CollectedEntity(COMPANY, "CHAUFFAGE DES TILLEULS"),
        register_response(connection, FIRST_COLLECTION),
    )

    return FinanceStore(connection)


def register_response(connection: sqlite3.Connection, collected_at: datetime) -> ResponseSummary:
    return ResponseStore(connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER,
            "https://recherche-entreprises.api.gouv.fr/search",
            collected_at.isoformat().encode(),
            collected_at,
            {"q": "333333333"},
        )
    )


def test_the_figures_of_a_company_are_stored_newest_year_first_with_their_response(
    connection: sqlite3.Connection, finance_store: FinanceStore
) -> None:
    # GIVEN
    response = register_response(connection, FIRST_COLLECTION)
    older_first = tuple(reversed(FIRST_YEARS))

    # WHEN
    finance_store.save(CollectedFinances(COMPANY, older_first), response)

    # THEN
    finances = finance_store.finances_of(COMPANY)
    assert finances is not None
    assert finances.years == FIRST_YEARS
    assert finances.response == response


def test_a_company_without_published_figures_is_stored_with_its_response(
    connection: sqlite3.Connection, finance_store: FinanceStore
) -> None:
    # GIVEN
    response = register_response(connection, FIRST_COLLECTION)

    # WHEN
    finance_store.save(CollectedFinances(COMPANY, ()), response)

    # THEN
    finances = finance_store.finances_of(COMPANY)
    assert finances is not None
    assert finances.years == ()
    assert finances.response == response


def test_a_company_never_read_from_the_register_has_no_finances(
    finance_store: FinanceStore,
) -> None:
    # WHEN
    finances = finance_store.finances_of(COMPANY)

    # THEN
    assert finances is None


def test_a_newer_response_replaces_every_figure_of_the_company(
    connection: sqlite3.Connection, finance_store: FinanceStore
) -> None:
    # GIVEN
    finance_store.save(
        CollectedFinances(COMPANY, FIRST_YEARS), register_response(connection, FIRST_COLLECTION)
    )
    newer = register_response(connection, SECOND_COLLECTION)

    # WHEN
    finance_store.save(CollectedFinances(COMPANY, SECOND_YEARS), newer)

    # THEN
    finances = finance_store.finances_of(COMPANY)
    assert finances is not None
    assert finances.years == SECOND_YEARS
    assert finances.response == newer


def test_an_older_response_never_replaces_newer_figures(
    connection: sqlite3.Connection, finance_store: FinanceStore
) -> None:
    # GIVEN
    newer = register_response(connection, SECOND_COLLECTION)
    finance_store.save(CollectedFinances(COMPANY, SECOND_YEARS), newer)

    # WHEN
    finance_store.save(
        CollectedFinances(COMPANY, FIRST_YEARS), register_response(connection, FIRST_COLLECTION)
    )

    # THEN
    finances = finance_store.finances_of(COMPANY)
    assert finances is not None
    assert finances.years == SECOND_YEARS
    assert finances.response == newer
