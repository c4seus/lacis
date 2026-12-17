import sqlite3
from datetime import date
from pathlib import Path

import pytest

from freeze_registers import PUBLISHED_AT, kept_register, listed_person
from investigation_builder import InvestigationBuilder
from lacis.overview import current_report, overview_of, read_overview
from lacis.signals.configuration import SignalConfigurationError
from lacis.signals.engine import SignalEngine
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.homonym_decisions import HomonymDecision, HomonymDecisionStore
from lacis.storage.investigations import InvestigationLibrary
from sample_investigation import INVESTIGATION_NAME

BURST_DATES = (date(2025, 1, 10), date(2025, 2, 1), date(2025, 3, 15))


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


def test_an_empty_investigation_has_nothing_to_count(
    investigation_connection: sqlite3.Connection,
) -> None:
    # WHEN
    overview = overview_of(investigation_connection, SignalEngine.configured())

    # THEN
    assert (
        overview.entities,
        overview.links,
        overview.confirmed_homonyms,
        overview.pending_homonyms,
        overview.leads,
        overview.signals,
    ) == (0, 0, 0, 0, 0, 0)


def test_the_overview_counts_entities_links_homonyms_leads_and_signals(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    jean = builder.person("Jean", "DUPONT")
    jean_pierre = builder.person("Jean Pierre", "DUPONT")
    marie = builder.person("Marie", "DUPONT")
    marie_claire = builder.person("Marie Claire", "DUPONT")
    builder.person("Paul", "MARTIN")
    builder.person("Paul Louis", "MARTIN")

    for position, day in enumerate(BURST_DATES):
        builder.mandate(jean, builder.company(f"SOCIETE {position}", day))
    builder.same_person(jean, jean_pierre)
    HomonymDecisionStore(builder.connection).record(
        marie, marie_claire, HomonymDecision.DIFFERENT_PERSON
    )

    # WHEN
    overview = overview_of(builder.connection, SignalEngine.configured())

    # THEN
    assert overview.entities == 9
    assert overview.links == 3
    assert overview.confirmed_homonyms == 1
    assert overview.pending_homonyms == 1
    assert overview.leads == 9
    assert overview.signals == 1
    assert overview.signal_problem == ""
    assert overview.report is not None
    flagged = {node.identifier for node in overview.drawing.nodes if node.severity}
    assert overview.report.signals[0].subject in flagged
    assert len(overview.drawing.nodes) == 9


def test_an_overview_without_engine_has_no_signal_count(
    investigation_connection: sqlite3.Connection,
) -> None:
    # WHEN
    overview = overview_of(investigation_connection, None, "Réglages invalides.")

    # THEN
    assert overview.signals is None
    assert overview.report is None
    assert overview.signal_problem == "Réglages invalides."


def test_an_overview_is_read_from_an_investigation_of_the_library(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    overview = read_overview(library, INVESTIGATION_NAME)

    # THEN
    assert overview.signals == 0


def refused_engine() -> SignalEngine:
    raise SignalConfigurationError("Le fichier signals.toml n'est pas valide.")


def test_an_overview_keeps_the_problem_of_the_signal_settings(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    overview = read_overview(library, INVESTIGATION_NAME, refused_engine)

    # THEN
    assert overview.signals is None
    assert overview.signal_problem == "Le fichier signals.toml n'est pas valide."


def test_the_current_report_is_read_when_the_signals_are_configured(
    builder: InvestigationBuilder,
) -> None:
    # WHEN
    report = current_report(builder.connection)

    # THEN
    assert report is not None
    assert report.signals == ()


def test_there_is_no_current_report_when_the_signals_are_not_configured(
    investigation_connection: sqlite3.Connection,
) -> None:
    # WHEN
    report = current_report(investigation_connection, refused_engine)

    # THEN
    assert report is None


def test_the_overview_offers_the_matches_with_the_register_that_are_not_decided(
    builder: InvestigationBuilder, tmp_path: Path
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    anne = builder.person("Anne", "LEFÈVRE")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite",
        listed_person(90001, "MARTIN", "Paul"),
        listed_person(90002, "LEFÈVRE", "Anne"),
    )
    decided = overview_of(builder.connection, None, register_path=path).freezes.matches[0]
    FreezeDecisionStore(builder.connection).record(
        decided.entity, decided.record, PUBLISHED_AT, FreezeDecision.SET_ASIDE
    )

    # WHEN
    overview = overview_of(builder.connection, None, register_path=path)

    # THEN
    assert [match.key for match in overview.freezes.matches] == [(anne, 90002), (paul, 90001)]
    assert [match.key for match in overview.freeze_proposals] == [(paul, 90001)]
    assert overview.pending_freezes == 1


def test_an_overview_read_from_the_library_is_compared_with_the_register(
    library: InvestigationLibrary, tmp_path: Path
) -> None:
    # GIVEN
    with library.open(INVESTIGATION_NAME) as opened:
        paul = InvestigationBuilder(opened.connection).person("Paul", "MARTIN")
    path = kept_register(tmp_path / "asset-freezes.sqlite", listed_person(90001, "MARTIN", "Paul"))

    # WHEN
    overview = read_overview(library, INVESTIGATION_NAME, register_path=path)
    unchecked = read_overview(library, INVESTIGATION_NAME)

    # THEN
    assert [match.key for match in overview.freeze_proposals] == [(paul, 90001)]
    assert unchecked.freeze_proposals == ()
    assert unchecked.freezes.unchecked == (paul,)
