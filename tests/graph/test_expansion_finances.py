import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest

from fake_time import FakeTime, FakeWallClock
from lacis.collectors.bodacc import Bodacc
from lacis.collectors.company_register import CompanyRegister
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import (
    ACME_PLOMBERIE,
    AUTRE_SOCIETE,
    DUPONT_SERVICES,
    FAKE_PLUMBERS_SCENARIO,
    HOLDING_DUPONT,
)
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.graph.expansion import GraphExpander
from lacis.storage.collection_log import CollectionLog
from lacis.storage.entities import address_identifier, company_identifier, person_identifier
from lacis.storage.finances import FinanceStore, FinancialYear
from lacis.storage.graph_store import GraphStore
from lacis.storage.responses import ResponseStore

EXPANDED_AT = datetime(2026, 11, 5, 10, 30, tzinfo=UTC)
ACME = company_identifier(ACME_PLOMBERIE.siren)
SERVICES = company_identifier(DUPONT_SERVICES.siren)
HOLDING = company_identifier(HOLDING_DUPONT.siren)
JEAN_DUPONT = person_identifier("DUPONT", "Jean", "1980-05", DUPONT_SERVICES.siren)
SHARED_ADDRESS = address_identifier("12 RUE DES LILAS 31000 TOULOUSE")
OTHER = company_identifier(AUTRE_SOCIETE.siren)
ACME_YEARS = (FinancialYear(2024, 412000, 18500), FinancialYear(2023, 236000, 4200))


@pytest.fixture
def http_client(
    response_store: ResponseStore, collection_log: CollectionLog
) -> Iterator[CollectorHttpClient]:
    fake_time = FakeTime()
    client = CollectorHttpClient(
        response_store,
        collection_log,
        httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            now=FakeWallClock(EXPANDED_AT).now,
            monotonic=fake_time.clock,
        ),
    )
    yield client
    client.close()


@pytest.fixture
def company_register(http_client: CollectorHttpClient) -> CompanyRegister:
    return CompanyRegister(http_client)


@pytest.fixture
def expander(
    investigation_connection: sqlite3.Connection,
    company_register: CompanyRegister,
    http_client: CollectorHttpClient,
) -> GraphExpander:
    return GraphExpander(
        investigation_connection, company_register, Bodacc(http_client), now=lambda: EXPANDED_AT
    )


@pytest.fixture
def finance_store(investigation_connection: sqlite3.Connection) -> FinanceStore:
    return FinanceStore(investigation_connection)


def test_a_company_added_from_a_search_keeps_the_figures_of_that_search(
    company_register: CompanyRegister, expander: GraphExpander, finance_store: FinanceStore
) -> None:
    # GIVEN
    search_page = company_register.search("dupont services")

    # WHEN
    expander.add_company(search_page.companies[0], search_page.response)

    # THEN
    finances = finance_store.finances_of(SERVICES)
    assert finances is not None
    assert finances.years == (
        FinancialYear(2021, 98000, -36000),
        FinancialYear(2020, 254000, -8100),
        FinancialYear(2019, 171000, -2300),
    )
    assert finances.response == search_page.response


def test_an_expanded_company_keeps_the_figures_of_the_response_it_was_read_from(
    expander: GraphExpander, finance_store: FinanceStore, graph_store: GraphStore
) -> None:
    # WHEN
    expander.expand_company(ACME_PLOMBERIE.siren)

    # THEN
    finances = finance_store.finances_of(ACME)
    assert finances is not None
    assert finances.years == ACME_YEARS
    assert finances.response == graph_store.sources_of_entity(ACME)[-1]


def test_a_company_without_figures_is_known_to_publish_none(
    expander: GraphExpander, finance_store: FinanceStore
) -> None:
    # WHEN
    expander.expand_company(AUTRE_SOCIETE.siren)

    # THEN
    finances = finance_store.finances_of(OTHER)
    assert finances is not None
    assert finances.years == ()


def test_a_company_known_only_as_a_director_has_no_finances_yet(
    expander: GraphExpander, finance_store: FinanceStore, graph_store: GraphStore
) -> None:
    # WHEN
    expander.expand_company(ACME_PLOMBERIE.siren)

    # THEN
    assert graph_store.entity(HOLDING) is not None
    assert finance_store.finances_of(HOLDING) is None


def test_companies_found_from_a_person_or_an_address_keep_their_figures(
    expander: GraphExpander, finance_store: FinanceStore
) -> None:
    # GIVEN
    expander.expand_company(DUPONT_SERVICES.siren)

    # WHEN
    expander.expand_person(JEAN_DUPONT)
    expander.expand_address(SHARED_ADDRESS)

    # THEN
    holding = finance_store.finances_of(HOLDING)
    acme = finance_store.finances_of(ACME)
    assert holding is not None
    assert holding.years == (FinancialYear(2024, 60000, None),)
    assert acme is not None
    assert acme.years == ACME_YEARS


def test_a_company_left_out_by_the_cap_keeps_no_figures(
    investigation_connection: sqlite3.Connection,
    company_register: CompanyRegister,
    http_client: CollectorHttpClient,
    finance_store: FinanceStore,
) -> None:
    # GIVEN
    GraphExpander(
        investigation_connection, company_register, Bodacc(http_client), now=lambda: EXPANDED_AT
    ).expand_company(DUPONT_SERVICES.siren)
    capped = GraphExpander(
        investigation_connection,
        company_register,
        Bodacc(http_client),
        now=lambda: EXPANDED_AT,
        maximum_new_entities=0,
    )

    # WHEN
    capped.expand(SHARED_ADDRESS, 1)

    # THEN
    assert GraphStore(investigation_connection).entity(ACME) is None
    assert finance_store.finances_of(ACME) is None


@pytest.fixture
def graph_store(investigation_connection: sqlite3.Connection) -> GraphStore:
    return GraphStore(investigation_connection)
