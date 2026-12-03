import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from fake_time import FakeTime, FakeWallClock
from lacis.collectors.bodacc import Bodacc
from lacis.collectors.company_register import (
    CompanyRegister,
    InvalidQueryError,
    NaturalPersonDirector,
)
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import DUPONT_SERVICES as DUPONT_SERVICES_COMPANY
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO, HOLDING_DUPONT
from lacis.collectors.fake_plumbers import SHARED_ADDRESS as SHARED_ADDRESS_OF_SCENARIO
from lacis.collectors.fictional_records import (
    FictionalCompany,
    FictionalEstablishment,
    FictionalNaturalPerson,
    FictionalNotice,
)
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.graph.expansion import (
    UNKNOWN_ENTITY_MESSAGE,
    ExpansionError,
    GraphChanges,
    GraphExpander,
    SearchedName,
    TruncatedSearch,
    current_time,
    truncated_search_of,
)
from lacis.graph.mapping import company_fragment
from lacis.storage.collection_log import CollectionLog
from lacis.storage.entities import (
    EntityKind,
    LinkKind,
    address_identifier,
    company_identifier,
    establishment_identifier,
    foreign_company_identifier,
    person_identifier,
)
from lacis.storage.graph_store import GraphStore
from lacis.storage.notices import NoticeFamily, NoticeRole, NoticeStore, OfficeTransfer
from lacis.storage.responses import ResponseStore

DUPONT_SERVICES = "company:222222222"
DUPONT_SERVICES_HEAD_OFFICE = establishment_identifier("22222222200015")
SHARED_ADDRESS = address_identifier("12 RUE DES LILAS 31000 TOULOUSE")
JEAN_DUPONT = person_identifier("DUPONT", "Jean", "1980-05", "222222222")
EXPANDED_AT = datetime(2026, 11, 5, 10, 30, tzinfo=UTC)


@pytest.fixture
def fake_api() -> FakeApi:
    return FakeApi(FAKE_PLUMBERS_SCENARIO)


@pytest.fixture
def wall_clock() -> FakeWallClock:
    return FakeWallClock(EXPANDED_AT)


@pytest.fixture
def http_client(
    fake_api: FakeApi,
    response_store: ResponseStore,
    collection_log: CollectionLog,
    wall_clock: FakeWallClock,
) -> Iterator[CollectorHttpClient]:
    fake_time = FakeTime()
    client = CollectorHttpClient(
        response_store,
        collection_log,
        httpx.MockTransport(fake_api),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            now=wall_clock.now,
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
def notice_store(investigation_connection: sqlite3.Connection) -> NoticeStore:
    return NoticeStore(investigation_connection)


@pytest.fixture
def graph_store(investigation_connection: sqlite3.Connection) -> GraphStore:
    return GraphStore(investigation_connection)


def test_a_company_is_added_from_a_search_result(
    company_register: CompanyRegister, expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    search_page = company_register.search("dupont services")
    [dupont_services] = search_page.companies

    # WHEN
    changes = expander.add_company(dupont_services, search_page.response)

    # THEN
    assert changes.new_entities == (DUPONT_SERVICES,)
    assert changes.new_links == ()
    entity = graph_store.require_entity(DUPONT_SERVICES)
    assert entity.label == "DUPONT SERVICES"
    assert entity.attributes["siren"] == "222222222"
    assert entity.attributes["is_active"] is False
    assert graph_store.sources_of_entity(DUPONT_SERVICES) == [search_page.response]


def test_adding_a_company_does_not_expand_it(
    company_register: CompanyRegister, expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    search_page = company_register.search("acme plomberie")

    # WHEN
    expander.add_company(search_page.companies[0], search_page.response)

    # THEN
    assert [entity.kind for entity in graph_store.entities()] == [EntityKind.COMPANY]
    assert graph_store.links() == []


def test_adding_a_company_twice_adds_nothing_new(
    company_register: CompanyRegister, expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    search_page = company_register.search("dupont services")
    expander.add_company(search_page.companies[0], search_page.response)

    # WHEN
    changes = expander.add_company(search_page.companies[0], search_page.response)

    # THEN
    assert changes == GraphChanges()
    assert len(graph_store.entities()) == 1


def test_a_saved_fragment_gives_its_new_entities_and_links(
    company_register: CompanyRegister, expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    search_page = company_register.search("acme plomberie")
    fragment = company_fragment(search_page.companies[0])

    # WHEN
    changes = expander.save_fragment(fragment, search_page.response)

    # THEN
    assert set(changes.new_entities) == {entity.identifier for entity in fragment.entities}
    assert set(changes.new_links) == {link.identifier for link in fragment.links}
    assert len(graph_store.links()) == len(fragment.links)


def test_a_fragment_saved_twice_adds_its_entities_and_links_once(
    company_register: CompanyRegister, expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    search_page = company_register.search("acme plomberie")
    fragment = company_fragment(search_page.companies[0])
    expander.save_fragment(fragment, search_page.response)

    # WHEN
    changes = expander.save_fragment(fragment, search_page.response)

    # THEN
    assert changes == GraphChanges()
    assert len(graph_store.links()) == len(fragment.links)


def test_expanding_dupont_services_gives_its_establishment_address_and_directors(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    changes = expander.expand_company("222 222 222")

    # THEN
    assert set(changes.new_entities) == {
        DUPONT_SERVICES,
        DUPONT_SERVICES_HEAD_OFFICE,
        SHARED_ADDRESS,
        JEAN_DUPONT,
    }
    assert {(link.source, link.kind, link.target) for link in graph_store.links()} == {
        (DUPONT_SERVICES_HEAD_OFFICE, LinkKind.ESTABLISHMENT_OF, DUPONT_SERVICES),
        (DUPONT_SERVICES_HEAD_OFFICE, LinkKind.LOCATED_AT, SHARED_ADDRESS),
        (DUPONT_SERVICES, LinkKind.REGISTERED_OFFICE, SHARED_ADDRESS),
        (JEAN_DUPONT, LinkKind.MANDATE, DUPONT_SERVICES),
    }
    assert len(changes.new_links) == 4


def test_an_expanded_company_records_when_it_was_expanded_and_from_which_response(
    expander: GraphExpander, graph_store: GraphStore, response_store: ResponseStore
) -> None:
    # WHEN
    expander.expand_company("222222222")

    # THEN
    company = graph_store.require_entity(DUPONT_SERVICES)
    assert company.attributes["expanded_at"] == EXPANDED_AT.isoformat()
    assert company.attributes["closing_date"] == "2023-01-15"
    detail_response, _ = response_store.summaries()
    assert graph_store.sources_of_entity(JEAN_DUPONT) == [detail_response]
    assert detail_response.parameters["q"] == "222222222"


def test_expanding_the_same_company_twice_adds_nothing_new(
    expander: GraphExpander, graph_store: GraphStore, fake_api: FakeApi
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    entities_after_first_expansion = graph_store.entities()
    requests_after_first_expansion = len(fake_api.requests)

    # WHEN
    changes = expander.expand_company("222222222")

    # THEN
    assert changes == GraphChanges()
    assert len(graph_store.entities()) == len(entities_after_first_expansion)
    assert len(fake_api.requests) == requests_after_first_expansion


def test_refreshing_an_expanded_company_adds_nothing_new(
    expander: GraphExpander, graph_store: GraphStore, fake_api: FakeApi
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    entities_after_first_expansion = graph_store.entities()

    # WHEN
    changes = expander.expand_company("222222222", refresh=True)

    # THEN
    assert changes == GraphChanges()
    assert len(graph_store.entities()) == len(entities_after_first_expansion)
    assert len(fake_api.requests) == 4


def test_expanding_a_company_added_from_a_search_keeps_it_and_adds_the_rest(
    company_register: CompanyRegister, expander: GraphExpander
) -> None:
    # GIVEN
    search_page = company_register.search("dupont services")
    expander.add_company(search_page.companies[0], search_page.response)

    # WHEN
    changes = expander.expand_company("222222222")

    # THEN
    assert DUPONT_SERVICES not in changes.new_entities
    assert JEAN_DUPONT in changes.new_entities


def test_a_second_company_at_the_same_address_shares_it(expander: GraphExpander) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    changes = expander.expand_company("222222222")

    # THEN
    assert SHARED_ADDRESS not in changes.new_entities
    assert DUPONT_SERVICES in changes.new_entities


def test_expanding_an_unknown_siren_reaches_the_caller_with_a_french_message(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    with pytest.raises(ExpansionError) as failure:
        expander.expand_company("123456780")

    # THEN
    assert str(failure.value) == (
        "Aucune entreprise ne porte le SIREN 123 456 780 dans le registre national."
    )
    assert graph_store.entities() == []


def test_expanding_requires_a_siren(expander: GraphExpander, fake_api: FakeApi) -> None:
    # WHEN
    with pytest.raises(InvalidQueryError):
        expander.expand_company("ACME")

    # THEN
    assert fake_api.requests == []


def test_expansions_are_dated_in_utc() -> None:
    # WHEN
    moment = current_time()

    # THEN
    assert moment.tzinfo is UTC


def test_expanding_dupont_services_fetches_its_bodacc_notices(
    expander: GraphExpander, notice_store: NoticeStore
) -> None:
    # WHEN
    changes = expander.expand_company("222222222")

    # THEN
    assert set(changes.new_notices) == {"B202300030001", "A202200030002", "A202200030003"}
    notices = notice_store.notices_of_company(DUPONT_SERVICES)
    assert {family: len(items) for family, items in notices.items()} == {
        NoticeFamily.REMOVAL: 1,
        NoticeFamily.INSOLVENCY: 2,
    }
    removal = notices[NoticeFamily.REMOVAL][0]
    assert removal.role is NoticeRole.SUBJECT
    assert removal.notice.court == "GREFFE DU TRIBUNAL DE COMMERCE DE TOULOUSE"


def test_expanding_a_company_keeps_the_transfer_of_its_office_abroad(
    expander: GraphExpander, notice_store: NoticeStore
) -> None:
    # WHEN
    expander.expand_company("333333333")

    # THEN
    notices = notice_store.notices_of_company(company_identifier("333333333"))
    transfers = [
        company_notice.notice.office_transfer
        for family_notices in notices.values()
        for company_notice in family_notices
        if company_notice.notice.office_transfer is not None
    ]
    assert transfers == [OfficeTransfer("Belgique", date(2025, 9, 1), effective_date_stated=True)]


def test_expanding_twice_adds_no_notice(expander: GraphExpander) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    changes = expander.expand_company("222222222", refresh=True)

    # THEN
    assert changes.new_notices == ()
    assert changes.withdrawn_notices == ()


def test_a_notice_is_only_linked_to_companies_of_the_investigation(
    expander: GraphExpander, fake_api: FakeApi, notice_store: NoticeStore
) -> None:
    # GIVEN
    sale = FictionalNotice(
        "A202400990001",
        DUPONT_SERVICES_COMPANY,
        "vente",
        "Ventes et cessions",
        "2024-03-01",
        "GREFFE DU TRIBUNAL DE COMMERCE DE TOULOUSE",
        {
            "listeprecedentexploitant": {
                "personne": {"numeroImmatriculation": {"numeroIdentification": "444 444 444"}}
            }
        },
    )
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, notices=(*FAKE_PLUMBERS_SCENARIO.notices, sale)
    )

    # WHEN
    expander.expand_company("222222222")

    # THEN
    sale_notices = notice_store.notices_of_company(DUPONT_SERVICES)[NoticeFamily.SALE]
    assert [item.notice.identifier for item in sale_notices] == ["A202400990001"]
    assert notice_store.notices_of_company("company:444444444") == {}


def test_a_notice_no_longer_returned_on_refresh_is_withdrawn(
    expander: GraphExpander,
    fake_api: FakeApi,
    wall_clock: FakeWallClock,
    notice_store: NoticeStore,
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO,
        notices=tuple(
            notice
            for notice in FAKE_PLUMBERS_SCENARIO.notices
            if notice.identifier != "A202200030003"
        ),
    )
    wall_clock.advance(timedelta(days=2))

    # WHEN
    changes = expander.expand_company("222222222")

    # THEN
    assert changes.withdrawn_notices == ("A202200030003",)
    withdrawn = notice_store.require_notice("A202200030003")
    assert withdrawn.is_withdrawn


def test_refreshing_the_notices_finds_new_and_withdrawn_ones(
    expander: GraphExpander,
    fake_api: FakeApi,
    wall_clock: FakeWallClock,
    notice_store: NoticeStore,
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO,
        notices=tuple(
            notice
            for notice in FAKE_PLUMBERS_SCENARIO.notices
            if notice.identifier != "A202200030003"
        ),
    )
    wall_clock.advance(timedelta(hours=1))

    # WHEN
    report = expander.refresh_notices(DUPONT_SERVICES)

    # THEN
    assert report.changes.withdrawn_notices == ("A202200030003",)
    assert report.changes.new_notices == ()
    assert report.changes.new_entities == ()
    assert notice_store.require_notice("A202200030003").is_withdrawn


def test_only_the_notices_of_a_known_company_are_refreshed(expander: GraphExpander) -> None:
    # WHEN
    with pytest.raises(ExpansionError) as refusal:
        expander.refresh_notices("company:222222222")

    # THEN
    assert str(refusal.value) == UNKNOWN_ENTITY_MESSAGE


@pytest.fixture
def one_notice_expander(
    investigation_connection: sqlite3.Connection,
    company_register: CompanyRegister,
    http_client: CollectorHttpClient,
) -> GraphExpander:
    bodacc = Bodacc(http_client, notices_per_page=1, maximum_pages=1)

    return GraphExpander(investigation_connection, company_register, bodacc)


def test_an_incomplete_notice_list_withdraws_nothing(
    expander: GraphExpander,
    one_notice_expander: GraphExpander,
    fake_api: FakeApi,
    wall_clock: FakeWallClock,
    notice_store: NoticeStore,
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO,
        notices=tuple(
            notice
            for notice in FAKE_PLUMBERS_SCENARIO.notices
            if notice.identifier != "A202200030003"
        ),
    )
    wall_clock.advance(timedelta(days=2))

    # WHEN
    changes = one_notice_expander.expand_company("222222222")

    # THEN
    assert changes.withdrawn_notices == ()
    assert not notice_store.require_notice("A202200030003").is_withdrawn


ACME = "company:111111111"
HOLDING = "company:333333333"
DUPONT_RENOVATION = "company:666666666"
JEAN_DUPONT_OF_HOLDING = person_identifier("DUPONT", "Jean", "1980-05", "333333333")
JEAN_PIERRE_DUPONT = person_identifier("DUPONT", "Jean Pierre", "1980-05", "111111111")
JEAN_MARC_DUPONT = person_identifier("DUPONT", "Jean Marc", "1980-05", "666666666")
BRANCH = FictionalCompany(
    siren="888888888",
    name="PLOMBERIE DU SUD",
    establishments=(
        HOLDING_DUPONT.establishments[0],
        FictionalEstablishment("00023", SHARED_ADDRESS_OF_SCENARIO, "2024-02-01"),
    ),
    directors=(FictionalNaturalPerson("ROUX", "Inès", "1991-04", "Présidente"),),
    creation_date="2018-01-01",
)
BRANCH_AT_SHARED_ADDRESS = establishment_identifier("88888888800023")


def mandates(graph_store: GraphStore) -> set[tuple[str, str, str]]:
    return {
        (link.source, link.target, link.role)
        for link in graph_store.links()
        if link.kind is LinkKind.MANDATE
    }


def test_expanding_jean_dupont_finds_the_companies_run_under_his_name(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    changes = expander.expand_person(JEAN_DUPONT)

    # THEN
    assert set(changes.new_entities) == {
        ACME,
        HOLDING,
        DUPONT_RENOVATION,
        JEAN_DUPONT_OF_HOLDING,
        JEAN_PIERRE_DUPONT,
        JEAN_MARC_DUPONT,
    }
    assert mandates(graph_store) == {
        (JEAN_DUPONT, DUPONT_SERVICES, "Président"),
        (JEAN_DUPONT_OF_HOLDING, HOLDING, "Président"),
        (JEAN_PIERRE_DUPONT, ACME, "Président"),
        (JEAN_MARC_DUPONT, DUPONT_RENOVATION, "Gérant"),
    }
    assert "company:444444444" not in {entity.identifier for entity in graph_store.entities()}


def is_expanded(graph_store: GraphStore, identifier: str) -> bool:
    return "expanded_at" in graph_store.require_entity(identifier).attributes


def test_namesakes_in_two_companies_are_two_people(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    namesakes = [
        entity.identifier
        for entity in graph_store.entities()
        if entity.kind is EntityKind.PERSON and entity.label == "Jean DUPONT"
    ]
    assert sorted(namesakes) == sorted([JEAN_DUPONT, JEAN_DUPONT_OF_HOLDING])


def test_the_people_found_by_a_complete_search_count_as_searched(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    for person in (JEAN_DUPONT_OF_HOLDING, JEAN_PIERRE_DUPONT, JEAN_MARC_DUPONT):
        assert is_expanded(graph_store, person)


def test_the_people_found_by_a_search_that_stopped_early_are_not_searched(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    fake_api: FakeApi,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    with_a_fifth_mandate_of_jean_dupont(fake_api)
    expander = one_result_per_page(investigation_connection, http_client)
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    assert not is_expanded(graph_store, JEAN_DUPONT_OF_HOLDING)


def test_a_person_expansion_adds_companies_without_expanding_them(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    acme = graph_store.require_entity(ACME)
    assert acme.label == "ACME PLOMBERIE"
    assert "expanded_at" not in acme.attributes
    assert graph_store.entity(establishment_identifier("11111111100015")) is None
    assert graph_store.entity(company_identifier("333333333")) is not None


def test_an_expanded_person_records_when_it_was_expanded(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    jean = graph_store.require_entity(JEAN_DUPONT)
    assert jean.attributes["expanded_at"] == EXPANDED_AT.isoformat()
    assert jean.attributes["birth_month"] == "1980-05"


def test_expanding_a_person_twice_adds_nothing_new(expander: GraphExpander) -> None:
    # GIVEN
    expander.expand_company("222222222")
    expander.expand_person(JEAN_DUPONT)

    # WHEN
    changes = expander.expand_person(JEAN_DUPONT)

    # THEN
    assert changes == GraphChanges()


def test_a_person_born_another_month_is_not_taken_for_the_one_expanded(
    expander: GraphExpander, fake_api: FakeApi, graph_store: GraphStore
) -> None:
    # GIVEN
    namesake = FictionalCompany(
        siren="888888888",
        name="DUPONT ELEC",
        establishments=HOLDING_DUPONT.establishments,
        directors=(FictionalNaturalPerson("DUPONT", "Jean", "1975-01", "Gérant"),),
        creation_date="2020-01-01",
    )
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, companies=(*FAKE_PLUMBERS_SCENARIO.companies, namesake)
    )
    expander.expand_company("222222222")

    # WHEN
    changes = expander.expand_person(JEAN_DUPONT)

    # THEN
    assert "company:888888888" not in changes.new_entities
    assert graph_store.entity("company:888888888") is None


def test_a_person_with_several_first_names_finds_only_their_companies(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    changes = expander.expand_person(JEAN_PIERRE_DUPONT)

    # THEN
    assert ACME not in changes.new_entities
    assert mandates(graph_store) == {
        (JEAN_PIERRE_DUPONT, ACME, "Président"),
        (HOLDING, ACME, "Directeur général"),
        (foreign_company_identifier("DUPONT INVEST LTD", ""), ACME, "Associé"),
    }


def test_a_person_expansion_reads_the_search_results_page_by_page(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    fake_api: FakeApi,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    expander = GraphExpander(
        investigation_connection,
        CompanyRegister(http_client, results_per_page=1),
        Bodacc(http_client),
    )
    expander.expand_company("222222222")

    # WHEN
    expander.expand_person(JEAN_DUPONT)

    # THEN
    director_searches = [
        request for request in fake_api.requests if "nom_personne" in request.url.params
    ]
    assert [request.url.params["page"] for request in director_searches] == ["1", "2", "3", "4"]
    assert graph_store.entity(DUPONT_RENOVATION) is not None


def one_result_per_page(
    connection: sqlite3.Connection, http_client: CollectorHttpClient
) -> GraphExpander:
    return GraphExpander(
        connection, CompanyRegister(http_client, results_per_page=1), Bodacc(http_client)
    )


def with_a_fifth_mandate_of_jean_dupont(fake_api: FakeApi) -> None:
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO,
        companies=(*FAKE_PLUMBERS_SCENARIO.companies, DUPONT_SERVICES_COMPANY),
    )


def test_a_person_expansion_stops_after_four_pages_and_says_how_many_were_read(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    fake_api: FakeApi,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    with_a_fifth_mandate_of_jean_dupont(fake_api)
    expander = one_result_per_page(investigation_connection, http_client)
    expander.expand_company("222222222")

    # WHEN
    report = expander.expand(JEAN_DUPONT)

    # THEN
    director_searches = [
        request for request in fake_api.requests if "nom_personne" in request.url.params
    ]
    assert len(director_searches) == 4
    truncated = TruncatedSearch("Jean DUPONT", 4, 5)
    assert report.truncated_searches == (truncated,)
    assert truncated_search_of(graph_store.require_entity(JEAN_DUPONT)) == truncated
    assert truncated.reason == "Seuls les 4 premiers résultats sur 5 ont été lus"


def test_an_expansion_that_reads_every_result_records_no_truncation(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    expander = one_result_per_page(investigation_connection, http_client)
    expander.expand_company("222222222")

    # WHEN
    report = expander.expand(JEAN_DUPONT)

    # THEN
    assert report.truncated_searches == ()
    assert truncated_search_of(graph_store.require_entity(JEAN_DUPONT)) is None


def test_reading_every_result_later_forgets_the_truncation(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    fake_api: FakeApi,
    expander: GraphExpander,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    with_a_fifth_mandate_of_jean_dupont(fake_api)
    one_result_per_page(investigation_connection, http_client).expand_company("222222222")
    one_result_per_page(investigation_connection, http_client).expand(JEAN_DUPONT)

    # WHEN
    expander.expand(JEAN_DUPONT)

    # THEN
    assert truncated_search_of(graph_store.require_entity(JEAN_DUPONT)) is None


def test_an_address_expansion_that_stops_after_four_pages_is_recorded(
    investigation_connection: sqlite3.Connection,
    http_client: CollectorHttpClient,
    fake_api: FakeApi,
    graph_store: GraphStore,
) -> None:
    # GIVEN
    neighbours = tuple(
        FictionalCompany(
            siren=f"98765432{digit}",
            name=f"VOISINE {digit}",
            establishments=(
                FictionalEstablishment("00011", SHARED_ADDRESS_OF_SCENARIO, "2020-03-02"),
            ),
            directors=(),
            creation_date="2020-03-02",
        )
        for digit in "1234"
    )
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, companies=(*FAKE_PLUMBERS_SCENARIO.companies, *neighbours)
    )
    expander = one_result_per_page(investigation_connection, http_client)
    expander.expand_company("222222222")

    # WHEN
    report = expander.expand(SHARED_ADDRESS)

    # THEN
    truncated = TruncatedSearch("12 RUE DES LILAS 31000 TOULOUSE", 4, 6)
    assert report.truncated_searches == (truncated,)
    assert truncated_search_of(graph_store.require_entity(SHARED_ADDRESS)) == truncated


@pytest.mark.parametrize("identifier", ["person:0000000000000000", DUPONT_SERVICES])
def test_only_a_person_of_the_investigation_can_be_expanded_as_a_person(
    expander: GraphExpander, identifier: str
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    with pytest.raises(ExpansionError) as failure:
        expander.expand_person(identifier)

    # THEN
    assert str(failure.value) == (
        "Cette entité n'est pas dans l'enquête ou ne peut pas être étendue."
    )


@pytest.mark.parametrize(
    ("director", "bears"),
    [
        (NaturalPersonDirector("Dupont", "jean", "1980-05", None, None), True),
        (NaturalPersonDirector("DUPONT", "Jean Pierre", None, None, None), True),
        (NaturalPersonDirector("DUPONT", "Jean", "1975-01", None, None), False),
        (NaturalPersonDirector("DUPONT", "Marie", "1980-05", None, None), False),
        (NaturalPersonDirector("DUPONTEL", "Jean", "1980-05", None, None), False),
        (NaturalPersonDirector(None, "Jean", "1980-05", None, None), False),
    ],
)
def test_a_director_bears_the_searched_name_when_names_and_birth_month_agree(
    director: NaturalPersonDirector, bears: bool
) -> None:
    # WHEN
    found = SearchedName("DUPONT", "Jean", "1980-05").bears(director)

    # THEN
    assert found is bears


@pytest.mark.parametrize(
    ("director", "bears"),
    [
        (NaturalPersonDirector("Dupont", "jean", "1980-05", None, None), True),
        (NaturalPersonDirector("DUPONT", "Jean Pierre", None, None, None), True),
        (NaturalPersonDirector("DUPONT", "Jean", "1975-01", None, None), True),
        (NaturalPersonDirector("DUPONT", "Marie", "1980-05", None, None), False),
        (NaturalPersonDirector("DUPONTEL", "Jean", "1980-05", None, None), False),
        (NaturalPersonDirector(None, "Jean", "1980-05", None, None), False),
    ],
)
def test_without_birth_month_a_director_bears_the_searched_name_when_names_agree(
    director: NaturalPersonDirector, bears: bool
) -> None:
    # WHEN
    found = SearchedName("DUPONT", "Jean", None).bears(director)

    # THEN
    assert found is bears


def registered_offices(graph_store: GraphStore) -> set[tuple[str, str]]:
    return {
        (link.source, link.target)
        for link in graph_store.links()
        if link.kind is LinkKind.REGISTERED_OFFICE
    }


def test_expanding_the_address_of_the_scenario_finds_the_companies_registered_there(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    changes = expander.expand_address(SHARED_ADDRESS)

    # THEN
    assert set(changes.new_entities) == {DUPONT_SERVICES, DUPONT_SERVICES_HEAD_OFFICE}
    assert registered_offices(graph_store) == {
        (ACME, SHARED_ADDRESS),
        (DUPONT_SERVICES, SHARED_ADDRESS),
    }
    assert (
        DUPONT_SERVICES_HEAD_OFFICE,
        LinkKind.LOCATED_AT,
        SHARED_ADDRESS,
    ) in {(link.source, link.kind, link.target) for link in graph_store.links()}


def test_an_address_expansion_leaves_out_other_cities_and_hidden_companies(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    expander.expand_address(SHARED_ADDRESS)

    # THEN
    identifiers = {entity.identifier for entity in graph_store.entities()}
    assert "company:555555555" not in identifiers
    assert "company:999999999" not in identifiers
    assert graph_store.entity(JEAN_DUPONT) is None


def test_an_establishment_at_the_address_is_found_without_a_registered_office(
    expander: GraphExpander, fake_api: FakeApi, graph_store: GraphStore
) -> None:
    # GIVEN
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, companies=(*FAKE_PLUMBERS_SCENARIO.companies, BRANCH)
    )
    expander.expand_company("111111111")

    # WHEN
    changes = expander.expand_address(SHARED_ADDRESS)

    # THEN
    branch_establishment = establishment_identifier("88888888800023")
    assert branch_establishment in changes.new_entities
    assert establishment_identifier("88888888800015") not in changes.new_entities
    assert ("company:888888888", SHARED_ADDRESS) not in registered_offices(graph_store)


def test_an_expanded_address_records_when_it_was_expanded(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    expander.expand_address(SHARED_ADDRESS)

    # THEN
    address = graph_store.require_entity(SHARED_ADDRESS)
    assert address.attributes["expanded_at"] == EXPANDED_AT.isoformat()
    assert address.attributes["text"] == "12 RUE DES LILAS 31000 TOULOUSE"


def test_expanding_an_address_twice_adds_nothing_new(expander: GraphExpander) -> None:
    # GIVEN
    expander.expand_company("111111111")
    expander.expand_address(SHARED_ADDRESS)

    # WHEN
    changes = expander.expand_address(SHARED_ADDRESS)

    # THEN
    assert changes == GraphChanges()


def test_only_an_address_of_the_investigation_can_be_expanded_as_an_address(
    expander: GraphExpander,
) -> None:
    # GIVEN
    expander.expand_company("111111111")

    # WHEN
    with pytest.raises(ExpansionError) as refusal:
        expander.expand_address(ACME)

    # THEN
    assert str(refusal.value) == UNKNOWN_ENTITY_MESSAGE


def test_a_company_found_by_the_search_at_another_address_is_left_out(
    expander: GraphExpander, fake_api: FakeApi, graph_store: GraphStore
) -> None:
    # GIVEN
    neighbour = FictionalCompany(
        siren="888888888",
        name="VOISIN DES LILAS",
        establishments=(
            FictionalEstablishment(
                "00015", replace(SHARED_ADDRESS_OF_SCENARIO, number="112"), "2021-01-01"
            ),
        ),
        directors=(),
        creation_date="2021-01-01",
    )
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, companies=(*FAKE_PLUMBERS_SCENARIO.companies, neighbour)
    )
    expander.expand_company("111111111")

    # WHEN
    expander.expand_address(SHARED_ADDRESS)

    # THEN
    assert graph_store.entity("company:888888888") is None


@pytest.fixture
def branch_found_at_the_address(expander: GraphExpander, fake_api: FakeApi) -> GraphExpander:
    fake_api.scenario = replace(
        FAKE_PLUMBERS_SCENARIO, companies=(*FAKE_PLUMBERS_SCENARIO.companies, BRANCH)
    )
    expander.expand_company("111111111")
    expander.expand_address(SHARED_ADDRESS)

    return expander


def test_expanding_an_establishment_expands_its_company(
    branch_found_at_the_address: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    changes = branch_found_at_the_address.expand_establishment(BRANCH_AT_SHARED_ADDRESS)

    # THEN
    head_office = establishment_identifier("88888888800015")
    marseille = address_identifier("5 AVENUE DU PORT 13002 MARSEILLE")
    assert {
        head_office,
        marseille,
        person_identifier("ROUX", "Inès", "1991-04", "888888888"),
    } <= set(changes.new_entities)
    assert BRANCH_AT_SHARED_ADDRESS not in changes.new_entities
    company = graph_store.require_entity("company:888888888")
    assert company.attributes["expanded_at"] == EXPANDED_AT.isoformat()
    branch = graph_store.require_entity(BRANCH_AT_SHARED_ADDRESS)
    assert branch.attributes["expanded_at"] == EXPANDED_AT.isoformat()
    assert (BRANCH_AT_SHARED_ADDRESS, LinkKind.ESTABLISHMENT_OF, "company:888888888") in {
        (link.source, link.kind, link.target) for link in graph_store.links()
    }


def test_expanding_an_establishment_twice_adds_nothing_new(
    branch_found_at_the_address: GraphExpander,
) -> None:
    # GIVEN
    branch_found_at_the_address.expand_establishment(BRANCH_AT_SHARED_ADDRESS)

    # WHEN
    changes = branch_found_at_the_address.expand_establishment(BRANCH_AT_SHARED_ADDRESS)

    # THEN
    assert changes == GraphChanges()


def test_an_establishment_whose_company_left_the_register_cannot_be_expanded(
    expander: GraphExpander, fake_api: FakeApi, wall_clock: FakeWallClock
) -> None:
    # GIVEN
    expander.expand_company("222222222")
    fake_api.scenario = replace(FAKE_PLUMBERS_SCENARIO, companies=())
    wall_clock.advance(timedelta(days=2))

    # WHEN
    with pytest.raises(ExpansionError) as failure:
        expander.expand_establishment(DUPONT_SERVICES_HEAD_OFFICE)

    # THEN
    assert str(failure.value) == (
        "Aucune entreprise ne porte le SIREN 222 222 222 dans le registre national."
    )


def test_only_an_establishment_of_the_investigation_can_be_expanded_as_one(
    expander: GraphExpander,
) -> None:
    # GIVEN
    expander.expand_company("222222222")

    # WHEN
    with pytest.raises(ExpansionError) as refusal:
        expander.expand_establishment(SHARED_ADDRESS)

    # THEN
    assert str(refusal.value) == UNKNOWN_ENTITY_MESSAGE


def test_dupont_invest_ltd_of_the_scenario_is_a_foreign_company(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    expander.expand_company("111111111")

    # THEN
    invest = graph_store.require_entity(foreign_company_identifier("DUPONT INVEST LTD", ""))
    assert invest.kind is EntityKind.FOREIGN_COMPANY
    assert invest.attributes["country"] == "Royaume-Uni"
    assert invest.attributes["country_source"] == "Forme juridique LTD"


def test_a_company_under_foreign_law_registered_in_france_is_marked_with_its_country(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    expander.expand_company("121212121")

    # THEN
    thames = graph_store.require_entity("company:121212121")
    assert thames.attributes["is_under_foreign_law"] is True
    assert thames.attributes["country"] == "Royaume-Uni"
    assert thames.attributes["country_source"] == "Adresse du siège"
    london = graph_store.require_entity(address_identifier("10 KING STREET LONDRES ROYAUME-UNI"))
    assert london.attributes["country"] == "ROYAUME-UNI"
    assert london.attributes["city"] == "LONDRES"
    french_branch = graph_store.require_entity(establishment_identifier("12121212100023"))
    assert french_branch.attributes["city"] == "MARSEILLE"


def test_a_french_company_of_the_scenario_is_not_under_foreign_law(
    expander: GraphExpander, graph_store: GraphStore
) -> None:
    # WHEN
    expander.expand_company("111111111")

    # THEN
    acme = graph_store.require_entity("company:111111111")
    assert acme.attributes["is_under_foreign_law"] is False
    assert acme.attributes["country"] is None
