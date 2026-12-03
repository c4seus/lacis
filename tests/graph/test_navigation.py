import sqlite3

import pytest

from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.graph.drawing import GraphDrawing, graph_drawing
from lacis.graph.layout import Point
from lacis.graph.navigation import Direction, linked_towards, starting_entity


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    return plumbers_scenario(InvestigationBuilder(investigation_connection))


@pytest.fixture
def drawing(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> GraphDrawing:
    return graph_drawing(investigation_connection, phoenix_report(scenario))


@pytest.fixture
def points(drawing: GraphDrawing) -> dict[str, Point]:
    return {node.identifier: (node.x, node.y) for node in drawing.nodes}


def everything(drawing: GraphDrawing) -> set[str]:
    return {node.identifier for node in drawing.nodes}


@pytest.mark.parametrize(
    "move",
    [
        ("acme", Direction.DOWN, "acme_office"),
        ("acme_office", Direction.UP, "acme"),
        ("acme_office", Direction.DOWN, "address"),
        ("address", Direction.RIGHT, "dupont_office"),
        ("jean_pierre", Direction.RIGHT, "jean"),
        ("jean", Direction.LEFT, "jean_pierre"),
    ],
)
def test_the_arrows_follow_the_links_in_their_direction(
    drawing: GraphDrawing,
    points: dict[str, Point],
    scenario: PlumbersScenario,
    move: tuple[str, Direction, str],
) -> None:
    # GIVEN
    start, direction, reached = move

    # WHEN
    found = linked_towards(
        drawing, points, getattr(scenario, start), direction, everything(drawing)
    )

    # THEN
    assert found == getattr(scenario, reached)


@pytest.mark.parametrize(
    ("direction", "reached"), [(Direction.UP, "jean_pierre"), (Direction.LEFT, "holding")]
)
def test_the_closest_link_in_the_direction_wins(
    drawing: GraphDrawing, scenario: PlumbersScenario, direction: Direction, reached: str
) -> None:
    # GIVEN
    points = {node.identifier: (0.0, 0.0) for node in drawing.nodes}
    points[scenario.holding] = (-200.0, -150.0)
    points[scenario.invest] = (-30.0, -300.0)
    points[scenario.jean_pierre] = (40.0, -150.0)
    points[scenario.acme_office] = (0.0, 200.0)

    # WHEN
    found = linked_towards(drawing, points, scenario.acme, direction, everything(drawing))

    # THEN
    assert found == getattr(scenario, reached)


def test_a_hidden_entity_is_not_reached(
    drawing: GraphDrawing, points: dict[str, Point], scenario: PlumbersScenario
) -> None:
    # GIVEN
    without_office = everything(drawing) - {scenario.acme_office}

    # WHEN
    found = linked_towards(drawing, points, scenario.acme, Direction.DOWN, without_office)

    # THEN
    assert found is None


def test_no_link_in_the_direction_means_no_move(
    drawing: GraphDrawing, points: dict[str, Point], scenario: PlumbersScenario
) -> None:
    # WHEN
    found = linked_towards(drawing, points, scenario.address, Direction.DOWN, everything(drawing))

    # THEN
    assert found is None


def test_the_first_arrow_starts_from_the_highest_flagged_entity(
    drawing: GraphDrawing, points: dict[str, Point], scenario: PlumbersScenario
) -> None:
    # WHEN
    first = starting_entity(drawing, points, everything(drawing))

    # THEN
    assert first in {scenario.jean, scenario.jean_pierre}


def test_without_flagged_entity_the_first_arrow_starts_from_the_top(
    drawing: GraphDrawing, points: dict[str, Point], scenario: PlumbersScenario
) -> None:
    # GIVEN
    flagged = {scenario.jean, scenario.jean_pierre, scenario.acme, scenario.dupont_services}

    # WHEN
    first = starting_entity(drawing, points, everything(drawing) - flagged)

    # THEN
    assert first in {scenario.holding, scenario.invest}


def test_nothing_shown_gives_no_first_entity(
    drawing: GraphDrawing, points: dict[str, Point]
) -> None:
    # WHEN
    first = starting_entity(drawing, points, set())

    # THEN
    assert first is None


def test_an_entity_on_top_of_another_is_not_a_direction(
    drawing: GraphDrawing, scenario: PlumbersScenario
) -> None:
    # GIVEN
    points = {node.identifier: (0.0, 0.0) for node in drawing.nodes}

    # WHEN
    found = linked_towards(drawing, points, scenario.acme, Direction.UP, everything(drawing))

    # THEN
    assert found is None
