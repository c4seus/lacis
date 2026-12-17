import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from fake_time import FakeTime
from freeze_registers import PUBLISHED_AT, listed_company
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import COLLECTED_AT, COURT, InvestigationBuilder
from lacis.collectors.bodacc import Bodacc
from lacis.collectors.company_register import CompanyRegister
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.fictional_records import FictionalFreeze
from lacis.collectors.freeze_records import FrozenRecord, frozen_record
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.details import (
    Badge,
    BadgeTone,
    EntityDetails,
    FinancialYearLine,
    NoticeLine,
    Reference,
    entity_details,
    raw_response,
    written_day,
    written_month,
)
from lacis.graph.expansion import GraphExpander
from lacis.signals.signal import Severity
from lacis.storage.collection_log import CollectionLog
from lacis.storage.entities import (
    CollectedEntity,
    EntityKind,
    company_identifier,
    mandate_link,
)
from lacis.storage.errors import TamperedResponseError
from lacis.storage.finances import FinancialYear
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.graph_store import GraphStore
from lacis.storage.homonym_decisions import HomonymDecision, HomonymDecisionStore
from lacis.storage.notices import NoticeFamily, NoticeRole
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


def details_of(
    builder: InvestigationBuilder, identifier: str, scenario: PlumbersScenario | None = None
) -> EntityDetails:
    report = phoenix_report(scenario) if scenario is not None else None
    details = entity_details(builder.connection, identifier, report)
    assert details is not None

    return details


def siren_of(identifier: str) -> str:
    return identifier.removeprefix("company:")


def spaced(siren: str) -> str:
    return f"{siren[:3]} {siren[3:6]} {siren[6:]}"


def test_a_closed_company_shows_its_status_identifiers_and_dates(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    siren = siren_of(scenario.dupont_services)

    # WHEN
    details = details_of(builder, scenario.dupont_services, scenario)

    # THEN
    assert (details.kind_label, details.name) == ("Entreprise", "DUPONT SERVICES")
    assert details.badges == (Badge("Fermée", BadgeTone.CLOSED),)
    assert details.facts == (
        f"SIREN {spaced(siren)}",
        "Créée le 01/06/2019",
        "Fermée le 15/01/2023",
    )
    assert (details.copy_label, details.copy_value) == ("Copier le SIREN", siren)
    assert details.directory_url == f"https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}"
    assert details.expandable
    assert not details.expanded
    assert details.expanded_on == ""


def test_an_active_company_says_so(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    acme = details_of(builder, scenario.acme)

    # THEN
    assert acme.badges == (Badge("Active", BadgeTone.ACTIVE),)
    assert "NAF" not in " ".join(acme.facts)


def test_an_active_company_known_only_as_director_says_so(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    holding = details_of(builder, scenario.holding)

    # THEN
    assert holding.badges == (
        Badge("Active", BadgeTone.ACTIVE),
        Badge("Connue comme dirigeante seulement", BadgeTone.OUTLINE),
    )


def test_a_company_shows_its_activity(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE", date(2021, 3, 1), "43.22A")

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "NAF 43.22A"


@pytest.mark.parametrize(
    ("count", "fact"),
    [(1, "1 dirigeant non diffusible"), (2, "2 dirigeants non diffusibles")],
)
def test_a_company_shows_the_number_of_its_withheld_directors(
    builder: InvestigationBuilder, count: int, fact: str
) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE", date(2021, 3, 1), "43.22A")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "ACME PLOMBERIE", {"hidden_director_count": count}),
        builder.response,
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-2:] == ("NAF 43.22A", fact)


@pytest.mark.parametrize("count", [0, None])
def test_a_company_without_withheld_directors_says_nothing_about_them(
    builder: InvestigationBuilder, count: int | None
) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE", date(2021, 3, 1), "43.22A")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "ACME PLOMBERIE", {"hidden_director_count": count}),
        builder.response,
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "NAF 43.22A"


def collect_withheld_directors(
    builder: InvestigationBuilder, company: str, count: int, collected_at: datetime
) -> None:
    response = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER, "https://register.example", b"{}", collected_at, {}
        )
    )
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "ACME PLOMBERIE", {"hidden_director_count": count}), response
    )


def test_the_number_of_withheld_directors_follows_the_latest_collection(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE", date(2021, 3, 1), "43.22A")
    collect_withheld_directors(builder, company, 1, COLLECTED_AT)
    collect_withheld_directors(builder, company, 0, COLLECTED_AT + timedelta(days=30))

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "NAF 43.22A"


def test_an_older_collection_leaves_the_number_of_withheld_directors_alone(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE", date(2021, 3, 1), "43.22A")
    collect_withheld_directors(builder, company, 1, COLLECTED_AT)
    collect_withheld_directors(builder, company, 2, COLLECTED_AT - timedelta(days=30))

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "1 dirigeant non diffusible"


def test_an_establishment_shows_its_siret_and_status(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    siret = scenario.dupont_office.removeprefix("establishment:")

    # WHEN
    closed = details_of(builder, scenario.dupont_office)

    # THEN
    assert closed.kind_label == "Établissement"
    assert closed.badges == (
        Badge("Siège", BadgeTone.OUTLINE),
        Badge("Fermé", BadgeTone.CLOSED),
    )
    assert closed.facts == (
        f"SIRET {spaced(siret[:9])} {siret[9:]}",
        "Fermé le 15/01/2023",
    )
    assert (closed.copy_label, closed.copy_value) == ("Copier le SIRET", siret)
    assert closed.directory_url.endswith(f"/etablissement/{siret}")
    assert not closed.expandable


def test_an_open_establishment_says_so(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE")
    address = builder.address("12 RUE DES LILAS 31000 TOULOUSE", postcode="31000")
    office = builder.establishment(company, address)
    GraphStore(builder.connection).save_entity(
        CollectedEntity(
            office,
            "Siège — TOULOUSE",
            {"is_open": True, "creation_date": "2021-03-01", "activity": "43.22A"},
        ),
        builder.response,
    )

    # WHEN
    details = details_of(builder, office)

    # THEN
    assert Badge("Ouvert", BadgeTone.ACTIVE) in details.badges
    assert details.facts[-2:] == ("Créé le 01/03/2021", "NAF 43.22A")


def test_a_person_shows_birth_and_nationality(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    GraphStore(builder.connection).save_entity(
        CollectedEntity(scenario.jean, "Jean DUPONT", {"nationality": "Française"}),
        builder.response,
    )

    # WHEN
    details = details_of(builder, scenario.jean, scenario)

    # THEN
    assert (details.kind_label, details.badges) == ("Personne", ())
    assert details.facts == ("Né en 05/1980", "Nationalité Française")
    assert (details.copy_label, details.copy_value) == ("Copier le nom", "Jean DUPONT")
    assert details.directory_url.endswith("/rechercher?terme=Jean%20DUPONT")


def test_an_address_shows_its_postcode_and_town(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    GraphStore(builder.connection).save_entity(
        CollectedEntity(scenario.address, "12 RUE DES LILAS 31000 TOULOUSE", {"city": "TOULOUSE"}),
        builder.response,
    )

    # WHEN
    details = details_of(builder, scenario.address)

    # THEN
    assert details.facts == ("Code postal 31000", "Commune TOULOUSE")
    assert details.copy_label == "Copier l'adresse"
    assert details.directory_url.startswith("https://annuaire-entreprises.data.gouv.fr/rechercher")


def test_a_foreign_company_shows_its_country_without_directory(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    details = details_of(builder, scenario.invest)

    # THEN
    assert details.kind_label == "Entreprise étrangère"
    assert details.facts == ("Pays Royaume-Uni",)
    assert details.directory_url == ""
    assert not details.expandable


@pytest.fixture
def demo_expander(builder: InvestigationBuilder) -> Iterator[GraphExpander]:
    fake_time = FakeTime()
    client = CollectorHttpClient(
        ResponseStore(builder.connection),
        CollectionLog(builder.connection),
        httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            monotonic=fake_time.clock,
        ),
    )
    yield GraphExpander(builder.connection, CompanyRegister(client), Bodacc(client))
    client.close()


def test_a_company_under_foreign_law_shows_it_with_its_country(
    builder: InvestigationBuilder, demo_expander: GraphExpander
) -> None:
    # GIVEN
    demo_expander.expand_company("121212121")

    # WHEN
    details = details_of(builder, company_identifier("121212121"))

    # THEN
    assert Badge("Droit étranger", BadgeTone.OUTLINE) in details.badges
    assert "Pays Royaume-Uni (adresse du siège)" in details.facts


def test_a_french_company_shows_neither_foreign_law_nor_a_country(
    builder: InvestigationBuilder, demo_expander: GraphExpander
) -> None:
    # GIVEN
    demo_expander.expand_company("111111111")

    # WHEN
    details = details_of(builder, company_identifier("111111111"))

    # THEN
    assert Badge("Droit étranger", BadgeTone.OUTLINE) not in details.badges
    assert not [fact for fact in details.facts if fact.startswith("Pays")]


def test_the_country_found_in_the_legal_form_names_it(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("THAMES TRADING LIMITED")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(
            company,
            "THAMES TRADING LIMITED",
            {
                "is_under_foreign_law": True,
                "country": "Royaume-Uni",
                "country_source": "Forme juridique LIMITED",
            },
        ),
        builder.response,
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "Pays Royaume-Uni (forme juridique LIMITED)"


def test_a_country_without_its_source_is_shown_alone(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("THAMES TRADING LIMITED")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "THAMES TRADING LIMITED", {"country": "Royaume-Uni"}),
        builder.response,
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.facts[-1] == "Pays Royaume-Uni"


def test_a_person_lists_the_homonym_decisions_that_concern_them(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [line] = details_of(builder, scenario.jean).decisions

    # THEN
    assert line.text == "Même personne que"
    assert (line.person.identifier, line.other.identifier) == (scenario.jean, scenario.jean_pierre)
    assert (line.person.label, line.other.label) == ("Jean DUPONT", "Jean Pierre DUPONT")
    assert line.written_date.startswith("le ")
    assert (
        line.spoken == f"même personne que Jean Pierre DUPONT, décision prise {line.written_date}"
    )


def test_the_latest_decisions_come_first(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    marie = builder.person("Marie", "DUPONT")
    later = HomonymDecisionStore(builder.connection, now=lambda: datetime(2099, 1, 1, tzinfo=UTC))
    later.record(marie, scenario.jean_pierre, HomonymDecision.DIFFERENT_PERSON)

    # WHEN
    lines = details_of(builder, scenario.jean_pierre).decisions

    # THEN
    assert [(line.text, line.other.label) for line in lines] == [
        ("Personne différente de", "Marie DUPONT"),
        ("Même personne que", "Jean DUPONT"),
    ]
    assert details_of(builder, scenario.acme).decisions == ()


def test_a_link_shows_the_response_it_comes_from(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [line] = [
        line for line in details_of(builder, scenario.acme).links if line.role == "Président"
    ]

    # THEN
    [source] = line.sources
    assert source.source_name == "Recherche d'entreprises"
    assert line.provenance == "1 réponse"
    assert line.short_provenance == "1 réponse"
    assert line.decided_on == ""


def test_a_link_collected_twice_shows_both_responses_newest_first(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    later = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER,
            "https://recherche-entreprises.api.gouv.fr/search?q=acme",
            b"{}",
            COLLECTED_AT + timedelta(days=1),
        )
    )
    GraphStore(builder.connection).save_link(
        mandate_link(scenario.jean_pierre, scenario.acme, "Président"), later
    )

    # WHEN
    [line] = [
        line for line in details_of(builder, scenario.acme).links if line.role == "Président"
    ]

    # THEN
    assert [source.response_identifier for source in line.sources] == [
        later.identifier,
        builder.response.identifier,
    ]
    assert line.provenance == "2 réponses"


def test_a_same_person_link_shows_the_decision_and_its_date(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [line] = [
        line for line in details_of(builder, scenario.jean).links if line.role == "Même personne"
    ]

    # THEN
    assert line.sources == ()
    assert line.decided_on.startswith("Décision de l'enquêteur, le ")
    assert line.provenance == "Décision de l'enquêteur"
    assert line.short_provenance == "Décision"


def test_every_link_of_the_demo_investigation_shows_its_provenance(
    builder: InvestigationBuilder, demo_expander: GraphExpander
) -> None:
    # GIVEN
    for siren in ("111111111", "222222222", "121212121"):
        demo_expander.expand_company(siren)
    entities = GraphStore(builder.connection).entities()

    # WHEN
    lines = [line for entity in entities for line in details_of(builder, entity.identifier).links]

    # THEN
    assert lines
    assert all(line.sources or line.decided_on for line in lines)


def test_a_company_without_siren_copies_its_name(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "ACME PLOMBERIE", {"siren": None}), builder.response
    )
    builder.connection.execute(
        "UPDATE entity SET attributes = '{}' WHERE identifier = ?", (company,)
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert (details.copy_label, details.directory_url, details.facts) == (
        "Copier le nom",
        "",
        (),
    )


def test_an_expanded_entity_tells_when(builder: InvestigationBuilder) -> None:
    # GIVEN
    person = builder.person("Jean", "DUPONT", expanded=True)

    # WHEN
    details = details_of(builder, person)

    # THEN
    moment = COLLECTED_AT.astimezone().strftime("%d/%m/%Y à %H:%M")
    assert details.expanded
    assert details.expanded_on == f"Étendue le {moment}"


def test_the_signals_of_an_entity_name_the_other_entities(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [card] = details_of(builder, scenario.dupont_services, scenario).signals

    # THEN
    assert (card.title, card.severity, card.written_score) == (
        "Schéma phénix",
        Severity.HIGH,
        "score 0,85",
    )
    assert card.references == (
        Reference(scenario.acme, EntityKind.COMPANY, "ACME PLOMBERIE"),
        Reference(scenario.jean, EntityKind.PERSON, "Jean DUPONT"),
        Reference(scenario.jean_pierre, EntityKind.PERSON, "Jean Pierre DUPONT"),
    )


def test_an_entity_named_by_a_signal_shows_it_with_the_other_entities(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [evidence] = details_of(builder, scenario.jean, scenario).signals

    # THEN
    assert [reference.identifier for reference in evidence.references] == [
        scenario.dupont_services,
        scenario.acme,
        scenario.jean_pierre,
    ]


def test_an_entity_that_no_signal_names_shows_none(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    signals = details_of(builder, scenario.holding, scenario).signals

    # THEN
    assert signals == ()


def test_an_entity_shows_no_signal_before_they_are_computed(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    signals = details_of(builder, scenario.jean).signals

    # THEN
    assert signals == ()


def test_the_links_of_a_company_name_their_role(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    company = details_of(builder, scenario.dupont_services)

    # THEN
    assert [(line.role, line.reference.label, line.closed) for line in company.links] == [
        ("Président", "Jean DUPONT", False),
        ("Siège social", "12 RUE DES LILAS 31000 TOULOUSE", False),
        ("Établissement", "Siège — TOULOUSE", True),
    ]


def test_the_links_of_a_person_name_their_role(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    person = details_of(builder, scenario.jean)

    # THEN
    assert [(line.role, line.reference.label) for line in person.links] == [
        ("Même personne", "Jean Pierre DUPONT"),
        ("Président de", "DUPONT SERVICES"),
    ]


def test_the_links_of_an_establishment_name_their_role(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    office = details_of(builder, scenario.acme_office)

    # THEN
    assert [line.role for line in office.links] == ["Adresse", "Entreprise"]


def test_the_links_of_an_address_name_their_role(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    address = details_of(builder, scenario.address)

    # THEN
    assert {line.role for line in address.links} == {"Siège de", "Établissement"}


def test_a_same_person_link_names_the_other_person(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    other = details_of(builder, scenario.jean_pierre)

    # THEN
    assert ("Même personne", "Jean DUPONT") in [
        (line.role, line.reference.label) for line in other.links
    ]


def test_the_sources_tell_where_and_when_the_entity_was_collected(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    [source] = details_of(builder, scenario.acme).sources

    # THEN
    assert source.source_name == "Recherche d'entreprises"
    assert source.collected_at == COLLECTED_AT
    assert source.written_date == COLLECTED_AT.astimezone().strftime("%d/%m/%Y à %H:%M")
    assert len(source.fingerprint) == 64
    assert source.short_fingerprint == f"{source.fingerprint[:8]}…{source.fingerprint[-8:]}"
    assert source.url == "https://company_register.example"


def test_newer_sources_come_first(builder: InvestigationBuilder) -> None:
    # GIVEN
    company = builder.company("ACME PLOMBERIE")
    later = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.BODACC,
            "https://bodacc.example",
            b"{}",
            datetime(2026, 11, 12, tzinfo=UTC),
        )
    )
    GraphStore(builder.connection).save_entity(
        CollectedEntity(company, "ACME PLOMBERIE", {}), later
    )

    # WHEN
    sources = details_of(builder, company).sources

    # THEN
    assert [source.source_name for source in sources] == ["BODACC", "Recherche d'entreprises"]


def test_an_unknown_entity_has_no_details(builder: InvestigationBuilder) -> None:
    # WHEN
    details = entity_details(builder.connection, "company:100000000", None)

    # THEN
    assert details is None


def test_a_raw_json_response_is_shown_indented(builder: InvestigationBuilder) -> None:
    # GIVEN
    json_response = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER,
            "https://company_register.example",
            '{"nom": "ACME", "siège": {"ville": "Toulouse"}}'.encode(),
            COLLECTED_AT,
        )
    )

    # WHEN
    shown = raw_response(builder.connection, json_response.identifier)

    # THEN
    assert shown == '{\n  "nom": "ACME",\n  "siège": {\n    "ville": "Toulouse"\n  }\n}'


def test_a_raw_response_that_is_not_json_is_shown_as_text(builder: InvestigationBuilder) -> None:
    # GIVEN
    text_response = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.BODACC, "https://bodacc.example", b"pas du JSON \xff", COLLECTED_AT
        )
    )

    # WHEN
    shown = raw_response(builder.connection, text_response.identifier)

    # THEN
    assert shown == "pas du JSON �"


def test_a_tampered_response_is_refused(builder: InvestigationBuilder) -> None:
    # GIVEN
    builder.connection.execute(
        "UPDATE response SET body = ? WHERE identifier = ?", (b'{"faux": 1}', 1)
    )

    # WHEN
    with pytest.raises(TamperedResponseError) as refusal:
        raw_response(builder.connection, 1)

    # THEN
    assert refusal.value.identifier == 1


@pytest.mark.parametrize(
    ("day", "written"), [("2023-01-15", "15/01/2023"), ("pas une date", ""), (None, "")]
)
def test_days_are_written_the_french_way(day: str | None, written: str) -> None:
    # WHEN
    found = written_day(day)

    # THEN
    assert found == written


@pytest.mark.parametrize(("month", "written"), [("1980-05", "05/1980"), (None, "")])
def test_months_are_written_the_french_way(month: str | None, written: str) -> None:
    # WHEN
    found = written_month(month)

    # THEN
    assert found == written


def test_a_secondary_establishment_has_no_head_office_badge(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.connection.execute(
        "UPDATE entity SET attributes = ? WHERE identifier = ?",
        ('{"is_open": true}', scenario.acme_office),
    )

    # WHEN
    badges = details_of(builder, scenario.acme_office).badges

    # THEN
    assert badges == (Badge("Ouvert", BadgeTone.ACTIVE),)


def insolvency_notice() -> NoticeLine:
    return NoticeLine(
        "A202500000001",
        NoticeFamily.INSOLVENCY,
        date(2022, 12, 5),
        "Clôture pour insuffisance d'actif",
        COURT,
        "Jugement de clôture pour insuffisance d'actif",
        1,
        NoticeRole.PREVIOUS_OPERATOR,
    )


def test_the_notices_of_a_company_come_newest_first(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    removal = builder.notice(
        scenario.dupont_services, NoticeFamily.REMOVAL, date(2023, 1, 20), "Radiation du RCS"
    )
    opening = builder.notice(
        scenario.dupont_services,
        NoticeFamily.INSOLVENCY,
        date(2022, 6, 14),
        "Ouverture de liquidation judiciaire",
    )
    creation = builder.notice(scenario.dupont_services, NoticeFamily.CREATION, date(2019, 6, 3))

    # WHEN
    notices = details_of(builder, scenario.dupont_services).notices

    # THEN
    assert [notice.identifier for notice in notices] == [removal, opening, creation]
    first = notices[0]
    assert (first.written_date, first.family_label, first.summary, first.court) == (
        "20/01/2023",
        "Radiation",
        "Radiation du RCS",
        COURT,
    )
    assert first.is_alert
    assert not notices[2].is_alert
    assert (
        first.url == f"https://www.bodacc.fr/pages/annonces-commerciales-detail/?q.id=id:{removal}"
    )
    assert first.response_identifier == builder.bodacc_response.identifier
    assert (first.role, first.role_note, first.is_withdrawn, first.withdrawn_text) == (
        NoticeRole.SUBJECT,
        "",
        False,
        "",
    )
    assert details_of(builder, scenario.dupont_services).has_notices
    assert not details_of(builder, scenario.jean).has_notices
    assert details_of(builder, scenario.acme).notices == ()


def test_a_withdrawn_notice_says_since_when(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    identifier = builder.notice(scenario.acme, NoticeFamily.SALE, date(2024, 3, 1), "Vente")
    builder.connection.execute(
        "UPDATE notice SET withdrawn_at = ? WHERE identifier = ?",
        (datetime(2026, 11, 12, 10, 0, tzinfo=UTC).isoformat(), identifier),
    )

    # WHEN
    [notice] = details_of(builder, scenario.acme).notices

    # THEN
    assert notice.is_withdrawn
    assert notice.withdrawn_text == "Absente du BODACC au rafraîchissement du 12/11/2026"


def test_a_notice_shows_its_judgment_when_it_adds_something() -> None:
    # WHEN
    shown = insolvency_notice().shown_judgment

    # THEN
    assert shown == "Jugement de clôture pour insuffisance d'actif"


@pytest.mark.parametrize("judgment", ["clôture pour insuffisance", ""])
def test_a_notice_hides_a_judgment_that_adds_nothing(judgment: str) -> None:
    # GIVEN
    notice = replace(insolvency_notice(), judgment=judgment)

    # WHEN
    shown = notice.shown_judgment

    # THEN
    assert shown == ""


def test_a_notice_shows_the_role_of_the_entity() -> None:
    # WHEN
    note = insolvency_notice().role_note

    # THEN
    assert note == "En tant qu'ancien exploitant"


def test_every_family_of_notice_has_its_label() -> None:
    # GIVEN
    notice = insolvency_notice()

    # WHEN
    labels = {replace(notice, family=family).family_label for family in NoticeFamily}

    # THEN
    assert labels == {
        "Création",
        "Immatriculation",
        "Modification",
        "Procédure collective",
        "Conciliation",
        "Rétablissement professionnel",
        "Vente et cession",
        "Dépôt des comptes",
        "Radiation",
        "Divers",
    }


def test_a_company_shows_its_figures_newest_year_first_with_their_source(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    company = builder.company("CHAUFFAGE DES TILLEULS")
    builder.finances(
        company, (FinancialYear(2023, 395000, None), FinancialYear(2024, 380000, -25000))
    )

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.finances is not None
    assert details.finances.years == (
        FinancialYearLine(2024, "380\u202f000\u00a0€", "\u221225\u202f000\u00a0€"),
        FinancialYearLine(2023, "395\u202f000\u00a0€", "Non publié"),
    )
    assert details.finances.source.response_identifier == builder.response.identifier
    assert details.finances.source.source_name == "Recherche d'entreprises"


def test_a_company_never_read_from_the_register_shows_no_figures(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    company = builder.company("HOLDING DES TILLEULS")

    # WHEN
    details = details_of(builder, company)

    # THEN
    assert details.finances is None


def frozen(freeze: FictionalFreeze) -> FrozenRecord:
    record = frozen_record(freeze.record())

    assert record is not None

    return record


def test_a_confirmed_freeze_is_shown_with_its_regime_and_the_date_of_the_measure(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    store = FreezeDecisionStore(builder.connection)
    record = frozen(listed_company(90002, "ACME PLOMBERIE"))
    store.record(scenario.acme, record, PUBLISHED_AT, FreezeDecision.CONFIRMED)

    # WHEN
    details = details_of(builder, scenario.acme)

    # THEN
    [line] = details.freezes
    assert details.badges[0] == Badge("Gel des avoirs", BadgeTone.CLOSED)
    assert line.text == "Visée par une mesure de gel"
    assert line.listed_name == "ACME PLOMBERIE"
    assert line.regime == "UE Régime fictif - R (UE) 2026/9000"
    assert line.measure == (
        "Mesure (UE) 2026/9001 du 12/03/2026 · fiche 90002 du registre publié le 28/11/2026"
    )
    assert line.written_date.startswith("Décision prise le ")
    assert line.spoken == (
        "Visée par une mesure de gel\u00a0: ACME PLOMBERIE, UE Régime fictif - R (UE) "
        f"2026/9000, {line.measure}, {line.written_date.lower()}"
    )
    assert (line.entity.identifier, line.entity.label) == (scenario.acme, "ACME PLOMBERIE")


def test_a_set_aside_match_is_listed_without_badge_after_the_confirmed_ones(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    store = FreezeDecisionStore(builder.connection)
    unclear = FrozenRecord(90001, "Personne morale", "")
    store.record(scenario.acme, unclear, PUBLISHED_AT, FreezeDecision.SET_ASIDE)

    # WHEN
    set_aside = details_of(builder, scenario.acme)
    store.record(
        scenario.acme,
        frozen(listed_company(90002, "ACME PLOMBERIE")),
        PUBLISHED_AT,
        FreezeDecision.CONFIRMED,
    )
    both = details_of(builder, scenario.acme)

    # THEN
    [line] = set_aside.freezes
    assert Badge("Gel des avoirs", BadgeTone.CLOSED) not in set_aside.badges
    assert line.text == "Correspondance écartée"
    assert line.listed_name == "Fiche 90001"
    assert line.regime == "Régime non précisé"
    assert line.measure == (
        "Date de la mesure non précisée · fiche 90001 du registre publié le 28/11/2026"
    )
    assert [line.record.identifier for line in both.freezes] == [90002, 90001]
    assert details_of(builder, scenario.holding).freezes == ()


def test_an_association_is_named_as_such_in_its_details_and_its_links(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")

    # WHEN
    association = details_of(builder, scenario.acme)
    office = details_of(builder, scenario.acme_office)
    director = details_of(builder, scenario.jean_pierre)

    # THEN
    assert association.kind_label == "Association"
    assert [(line.role, line.reference.association) for line in office.links] == [
        ("Adresse", False),
        ("Association", True),
    ]
    assert [line.role for line in director.links] == ["Même personne", "Président de"]
