import sqlite3

import pytest

from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.graph.descriptions import (
    entity_description,
    entity_summary,
    graph_description,
    graph_summary,
)
from lacis.graph.drawing import GraphDrawing, graph_drawing
from lacis.graph.filters import GraphFilter


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    return plumbers_scenario(InvestigationBuilder(investigation_connection))


@pytest.fixture
def drawing(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> GraphDrawing:
    return graph_drawing(investigation_connection, phoenix_report(scenario))


def summary_of(drawing: GraphDrawing, identifier: str) -> str:
    return entity_summary(drawing, drawing.require_node(identifier))


@pytest.mark.parametrize(
    ("entity", "summary"),
    [
        ("acme", "ACME PLOMBERIE, entreprise, 4 liens, signal de sévérité forte"),
        (
            "dupont_services",
            "DUPONT SERVICES, entreprise, fermée, 2 liens, signal de sévérité forte",
        ),
        ("holding", "HOLDING DUPONT, entreprise, connue comme dirigeante seulement, 1 lien"),
        ("dupont_office", "Siège — TOULOUSE, établissement, fermé, 2 liens"),
        ("invest", "DUPONT INVEST LTD, entreprise étrangère, 1 lien"),
        ("address", "12 RUE DES LILAS 31000 TOULOUSE, adresse, 2 liens"),
    ],
)
def test_a_summary_gives_the_entity_its_kind_and_its_number_of_links(
    drawing: GraphDrawing, scenario: PlumbersScenario, entity: str, summary: str
) -> None:
    # WHEN
    found = summary_of(drawing, getattr(scenario, entity))

    # THEN
    assert found == summary


@pytest.mark.parametrize(
    ("entity", "description"),
    [
        (
            "jean",
            "Jean DUPONT (1980-05), personne, 2 liens, signal de sévérité forte. "
            "Liens\u00a0: même personne que Jean Pierre DUPONT (1980-05)\u00a0; "
            "Président de DUPONT SERVICES.",
        ),
        (
            "dupont_services",
            "DUPONT SERVICES, entreprise, fermée, 2 liens, signal de sévérité forte. "
            "Liens\u00a0: établissement Siège — TOULOUSE\u00a0; "
            "Président\u00a0: Jean DUPONT (1980-05).",
        ),
    ],
)
def test_a_description_lists_the_links_of_the_entity(
    drawing: GraphDrawing, scenario: PlumbersScenario, entity: str, description: str
) -> None:
    # WHEN
    found = entity_description(drawing, getattr(scenario, entity))

    # THEN
    assert found == description


def test_an_unknown_entity_has_no_description(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    drawing = graph_drawing(investigation_connection)

    # WHEN
    description = entity_description(drawing, "company:000000000")

    # THEN
    assert description == ""


def test_a_lonely_entity_is_described_without_links(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    lonely = InvestigationBuilder(investigation_connection).company("ACME PLOMBERIE")
    drawing = graph_drawing(investigation_connection)

    # WHEN
    description = entity_description(drawing, lonely)

    # THEN
    assert description == "ACME PLOMBERIE, entreprise, 0 lien."


def test_the_graph_summary_counts_entities_links_and_flagged_entities(
    drawing: GraphDrawing,
) -> None:
    # WHEN
    summary = graph_summary(drawing)

    # THEN
    assert summary == "9 entités, 9 liens, 4 entités signalées"


def test_an_empty_graph_is_summarised_as_such() -> None:
    # WHEN
    summary = graph_summary(GraphDrawing())

    # THEN
    assert summary == "Graphe vide"


@pytest.mark.parametrize(
    ("graph_filter", "description"),
    [
        (GraphFilter(), "9 entités, 9 liens, 4 entités signalées"),
        (
            GraphFilter(flagged_only=True),
            "9 entités, 9 liens, 4 entités signalées, 5 entités masquées",
        ),
    ],
    ids=["no filter", "flagged only"],
)
def test_the_graph_description_adds_what_the_filter_hides(
    drawing: GraphDrawing, graph_filter: GraphFilter, description: str
) -> None:
    # WHEN
    found = graph_description(drawing, graph_filter)

    # THEN
    assert found == description
