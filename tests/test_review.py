import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from freeze_registers import PUBLISHED_AT, kept_register, listed_company, listed_person
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.graph.expansion import ExpansionReport, GraphChanges, TruncatedSearch
from lacis.graph.leads import Lead
from lacis.graph.progress import ExpansionProgress
from lacis.identity.homonyms import Confidence
from lacis.overview import InvestigationOverview, overview_of
from lacis.review import (
    QueueEntity,
    ReviewNews,
    RunningCollection,
    expansion_cancelled_message,
    expansion_message,
    notices_cancelled_message,
    notices_message,
    review_news,
    review_queue,
)
from lacis.signals.signal import Severity, Signal
from lacis.signals.store import SignalReport
from lacis.storage.entities import CollectedEntity, EntityKind, person_identifier
from lacis.storage.graph_store import GraphStore

STARTING_COLLECTION = RunningCollection("company:1", "Extension de ACME")
NEW_SIGNALS = frozenset({("phoenix_scheme", "company:1"), ("creation_burst", "person:1")})
NEW_HOMONYMS = frozenset({("person:1", "person:2")})


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


def overview_with(
    builder: InvestigationBuilder, report: SignalReport | None
) -> InvestigationOverview:
    overview = overview_of(builder.connection, None)

    return replace(overview, report=report)


def report_of(*signals: Signal) -> SignalReport:
    return SignalReport(signals, 1, date(2026, 11, 12), "", datetime(2026, 11, 12, tzinfo=UTC))


def signal(rule: str, title: str, subject: str, severity: Severity, score: float) -> Signal:
    return Signal(rule, title, subject, severity, score, f"Explication {rule}", ())


def test_signals_are_grouped_by_rule_with_their_entities_and_scores(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    queue = review_queue(overview_with(builder, phoenix_report(scenario)))

    # THEN
    [group] = queue.signal_groups
    assert group.title == "Schéma phénix · forte"
    assert [entity.label for entity in group.entities] == [
        "DUPONT SERVICES",
        "ACME PLOMBERIE",
        "Jean DUPONT (1980-05)",
        "Jean Pierre DUPONT (1980-05)",
    ]
    subject, evidence = group.entities[0], group.entities[1]
    assert (subject.kind, subject.explanation, subject.written_score) == (
        EntityKind.COMPANY,
        "",
        "0,85",
    )
    assert evidence.explanation == "Indice du signal sur DUPONT SERVICES"


def test_groups_start_with_the_strongest_rule_and_list_each_entity_once(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    report = report_of(
        signal("creation_burst", "Rafale de créations", scenario.jean, Severity.MEDIUM, 0.6),
        signal("mass_domiciliation", "Domiciliation", scenario.address, Severity.LOW, 0.9),
        signal("creation_burst", "Rafale de créations", scenario.jean, Severity.HIGH, 0.7),
        replace(
            signal("creation_burst", "Rafale de créations", scenario.acme, Severity.LOW, 0.5),
            justifying_entities=(scenario.jean,),
        ),
    )

    # WHEN
    queue = review_queue(overview_with(builder, report))

    # THEN
    assert [group.title for group in queue.signal_groups] == [
        "Rafale de créations · forte",
        "Domiciliation · faible",
    ]
    burst = queue.signal_groups[0]
    assert [(entity.identifier, entity.score) for entity in burst.entities] == [
        (scenario.jean, 0.7),
        (scenario.acme, 0.5),
    ]


def test_homonyms_to_verify_come_with_their_confidence_and_reasons(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    marie = builder.person("Marie", "DUPONT")
    marie_claire = builder.person("Marie Claire", "DUPONT")

    # WHEN
    queue = review_queue(overview_with(builder, None))

    # THEN
    [entry] = queue.homonyms
    assert {entry.first.identifier, entry.second.identifier} == {marie, marie_claire}
    assert entry.title in {
        "Marie DUPONT (1980-05) ↔ Marie Claire DUPONT (1980-05)",
        "Marie Claire DUPONT (1980-05) ↔ Marie DUPONT (1980-05)",
    }
    assert entry.confidence is Confidence.PROBABLE
    assert entry.confidence_label == "Probable"
    assert entry.reasons[0] == "Même nom de famille"
    assert entry.first.explanation == " · ".join(entry.reasons)


def test_leads_come_with_their_reason(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    queue = review_queue(overview_with(builder, None))

    # THEN
    holding = next(lead for lead in queue.leads if lead.identifier == scenario.holding)
    assert (holding.label, holding.explanation) == (
        "HOLDING DUPONT",
        "Connue comme dirigeante seulement",
    )
    assert queue.signal_groups == ()


def test_a_signal_problem_is_kept_for_the_queue(builder: InvestigationBuilder) -> None:
    # GIVEN
    overview = replace(overview_of(builder.connection, None), signal_problem="Fichier invalide")

    # WHEN
    queue = review_queue(overview)

    # THEN
    assert queue.signal_problem == "Fichier invalide"


def overview_with_a_lead() -> InvestigationOverview:
    return InvestigationOverview(
        1,
        0,
        0,
        None,
        unexpanded=(Lead("company:100000000", EntityKind.COMPANY, "ACME", "Raison"),),
    )


def test_a_lead_missing_from_the_drawing_keeps_its_own_label() -> None:
    # GIVEN
    overview = overview_with_a_lead()

    # WHEN
    [lead] = review_queue(overview).leads

    # THEN
    assert (lead.kind, lead.label) == (EntityKind.COMPANY, "ACME")


def test_an_entity_of_a_signal_missing_from_the_drawing_keeps_its_identifier() -> None:
    # GIVEN
    phoenix = signal("phoenix_scheme", "Schéma phénix", "person:abc", Severity.LOW, 0.4)
    overview = replace(overview_with_a_lead(), report=report_of(phoenix))

    # WHEN
    queue = review_queue(overview)

    # THEN
    assert queue.signal_groups[0].entities[0].label == "person:abc"


def test_an_entity_without_score_has_no_written_score() -> None:
    # GIVEN
    entity = QueueEntity("company:1", EntityKind.COMPANY, "ACME", "", None)

    # WHEN
    written = entity.written_score

    # THEN
    assert written == ""


@pytest.mark.parametrize(
    ("report", "message"),
    [
        (
            ExpansionReport(GraphChanges(new_entities=("company:1", "person:1"))),
            "Extension de HOLDING DUPONT terminée\u00a0: 2 entités ajoutées",
        ),
        (
            ExpansionReport(GraphChanges()),
            "Extension de HOLDING DUPONT terminée\u00a0: rien de nouveau",
        ),
    ],
    ids=["entities added", "nothing new"],
)
def test_an_expansion_message_tells_what_was_found(report: ExpansionReport, message: str) -> None:
    # WHEN
    written = expansion_message("HOLDING DUPONT", report)

    # THEN
    assert written == message


def test_an_expansion_message_tells_the_cap_and_the_failed_sources() -> None:
    # GIVEN
    troubled = ExpansionReport(
        GraphChanges(new_entities=("company:1",)), failures=("BODACC",), cap=500
    )

    # WHEN
    message = expansion_message("HOLDING DUPONT", troubled)

    # THEN
    assert message.startswith("Extension de HOLDING DUPONT terminée\u00a0: 1 entité ajoutée. ")
    assert troubled.cap_message in message
    assert message.endswith("(1 source en échec)")


def test_an_expansion_message_tells_when_only_the_first_results_were_read() -> None:
    # GIVEN
    truncated = ExpansionReport(
        GraphChanges(new_entities=("company:1",)),
        truncated_searches=(TruncatedSearch("Jean DUPONT", 100, 312),),
    )

    # WHEN
    message = expansion_message("Jean DUPONT", truncated)

    # THEN
    assert message == (
        "Extension de Jean DUPONT terminée\u00a0: 1 entité ajoutée. Seuls les 100 premiers "
        "résultats sur 312 ont été lus pour Jean DUPONT, qui reste parmi les pistes."
    )


def test_an_expansion_that_read_every_result_has_no_truncation_message() -> None:
    # GIVEN
    complete = ExpansionReport(GraphChanges())

    # WHEN
    message = complete.truncation_message

    # THEN
    assert message == ""


def test_an_expansion_message_counts_the_entities_whose_results_were_cut() -> None:
    # GIVEN
    truncated = ExpansionReport(
        GraphChanges(),
        truncated_searches=(
            TruncatedSearch("Jean DUPONT", 100, 312),
            TruncatedSearch("12 RUE DES LILAS 31000 TOULOUSE", 100, 140),
        ),
    )

    # WHEN
    message = expansion_message("ACME PLOMBERIE", truncated)

    # THEN
    assert message == (
        "Extension de ACME PLOMBERIE terminée\u00a0: rien de nouveau. Seuls les 100 premiers "
        "résultats ont été lus pour 2 entités, qui restent parmi les pistes."
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            GraphChanges(new_notices=("A1", "A2"), withdrawn_notices=("A3",)),
            "Annonces de ACME rafraîchies\u00a0: 2 nouvelles annonces, 1 annonce retirée",
        ),
        (
            GraphChanges(new_notices=("A1",)),
            "Annonces de ACME rafraîchies\u00a0: 1 nouvelle annonce",
        ),
        (GraphChanges(), "Annonces de ACME rafraîchies\u00a0: rien de nouveau"),
    ],
    ids=["new and withdrawn", "one new", "nothing new"],
)
def test_a_notices_message_tells_what_changed(changes: GraphChanges, message: str) -> None:
    # WHEN
    written = notices_message("ACME", ExpansionReport(changes))

    # THEN
    assert written == message


@pytest.mark.parametrize(
    ("report", "message"),
    [
        (
            ExpansionReport(GraphChanges(new_entities=("company:1", "person:1")), cancelled=True),
            "Extension de ACME annulée\u00a0: 2 entités ajoutées avant l'arrêt",
        ),
        (None, "Extension de ACME annulée\u00a0: rien n'a été ajouté"),
    ],
    ids=["partial", "before any result"],
)
def test_a_cancelled_expansion_tells_what_was_kept(
    report: ExpansionReport | None, message: str
) -> None:
    # WHEN
    written = expansion_cancelled_message("ACME", report)

    # THEN
    assert written == message


def test_a_cancelled_refresh_of_the_notices_says_so() -> None:
    # WHEN
    message = notices_cancelled_message("ACME", None)

    # THEN
    assert message == "Rafraîchissement des annonces de ACME annulé"


@pytest.mark.parametrize(
    ("collection", "status"),
    [
        (STARTING_COLLECTION, "Démarrage…"),
        (
            replace(STARTING_COLLECTION, progress=ExpansionProgress(3, 1)),
            "3 requêtes, 1 nouvelle entité",
        ),
        (
            replace(STARTING_COLLECTION, progress=ExpansionProgress(3, 1), cancelling=True),
            "Annulation en cours…",
        ),
    ],
    ids=["starting", "in progress", "cancelling"],
)
def test_a_running_collection_tells_where_it_stands(
    collection: RunningCollection, status: str
) -> None:
    # WHEN
    written = collection.status_text

    # THEN
    assert written == status


def test_a_running_collection_names_its_cancellation() -> None:
    # WHEN
    name = STARTING_COLLECTION.cancel_name

    # THEN
    assert name == "Annuler\u00a0: Extension de ACME"


@pytest.mark.parametrize(
    ("news", "message"),
    [
        (ReviewNews(), ""),
        (ReviewNews(NEW_SIGNALS), "À examiner\u00a0: 2 nouveaux signaux d'alerte."),
        (
            ReviewNews(homonyms=NEW_HOMONYMS),
            "À examiner\u00a0: 1 nouvel homonyme à vérifier.",
        ),
        (
            ReviewNews(NEW_SIGNALS, NEW_HOMONYMS),
            "À examiner\u00a0: 2 nouveaux signaux d'alerte et 1 nouvel homonyme à vérifier.",
        ),
    ],
    ids=["nothing", "signals", "homonyms", "both"],
)
def test_news_name_the_new_signals_and_homonyms(news: ReviewNews, message: str) -> None:
    # WHEN
    written = news.message

    # THEN
    assert written == message


def test_news_gather_what_two_recomputations_found() -> None:
    # GIVEN
    first = ReviewNews(frozenset({("phoenix_scheme", "company:1")}))
    second = ReviewNews(frozenset({("phoenix_scheme", "company:1"), ("creation_burst", "a")}))

    # WHEN
    gathered = first | second

    # THEN
    assert gathered.message == "À examiner\u00a0: 2 nouveaux signaux d'alerte."


def test_the_news_of_a_recomputation_are_what_it_added(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    before = overview_with(builder, report_of())
    namesake = person_identifier("DUPONT", "Jean", "1980-05", "999999998")
    GraphStore(builder.connection).save_entity(
        CollectedEntity(
            namesake,
            "Jean DUPONT",
            {"last_name": "DUPONT", "first_names": "Jean", "birth_month": "1980-05"},
        ),
        builder.response,
    )
    proposed = overview_with(builder, phoenix_report(scenario))

    # WHEN
    news = review_news(before, proposed)

    # THEN
    assert news.signals == frozenset({("phoenix_scheme", scenario.dupont_services)})
    assert news.homonyms == frozenset(proposal.pair.people for proposal in proposed.proposals)
    assert any(namesake in people for people in news.homonyms)


def test_a_recomputation_that_adds_nothing_brings_no_news(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    after = overview_with(builder, phoenix_report(scenario))

    # WHEN
    news = review_news(after, after)

    # THEN
    assert news == ReviewNews()


def test_signals_that_become_available_again_are_not_news(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    unavailable = overview_with(builder, None)
    available = overview_with(builder, phoenix_report(scenario))

    # WHEN
    news = review_news(unavailable, available)

    # THEN
    assert news.signals == frozenset()


def test_news_name_the_new_matches_with_the_register_of_freezes() -> None:
    # GIVEN
    news = ReviewNews(NEW_SIGNALS, freezes=frozenset({("person:1", 90001)}))
    gathered = news | ReviewNews(freezes=frozenset({("company:1", 90002)}))

    # WHEN
    message = gathered.message

    # THEN
    assert message == (
        "À examiner\u00a0: 2 nouveaux signaux d'alerte et 2 nouvelles correspondances au "
        "registre des gels."
    )


def test_a_kept_register_brings_its_matches_to_the_queue_and_the_news(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    path = kept_register(tmp_path / "asset-freezes.sqlite", listed_person(90001, "MARTIN", "Paul"))
    before = overview_of(builder.connection, None)

    # WHEN
    after = overview_of(builder.connection, None, register_path=path)
    queue = review_queue(after)

    # THEN
    [entry] = queue.freezes
    assert queue.freezes_available
    assert entry.entity.identifier == paul
    assert entry.published_at == PUBLISHED_AT
    assert entry.confidence is Confidence.PROBABLE
    assert entry.is_person
    assert entry.title == "Paul MARTIN (1980-05) ↔ MARTIN Paul"
    assert review_news(before, after).freezes == frozenset({(paul, 90001)})


def test_filtering_the_queue_keeps_the_matches_of_the_shown_entities(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite",
        listed_person(90001, "MARTIN", "Paul"),
        listed_company(90002, "ACME PLOMBERIE"),
    )
    queue = review_queue(overview_of(builder.connection, None, register_path=path))

    # WHEN
    kept = queue.keeping(frozenset({scenario.acme}))

    # THEN
    assert [entry.entity.identifier for entry in queue.freezes] == [paul, scenario.acme]
    assert [entry.entity.identifier for entry in kept.freezes] == [scenario.acme]
    assert not kept.freezes[0].is_person


def test_without_register_the_queue_has_no_match_to_offer(builder: InvestigationBuilder) -> None:
    # WHEN
    queue = review_queue(overview_of(builder.connection, None))

    # THEN
    assert queue.freezes == ()
    assert not queue.freezes_available
