import math
import sqlite3
from datetime import UTC, date, datetime
from itertools import pairwise

import pytest

from graph_scenario import PlumbersScenario, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.graph.drawing import (
    EdgeKind,
    GraphDrawing,
    GraphEdge,
    GraphNode,
    NodeShape,
    flagged_entities,
    graph_drawing,
    lay_out_again,
    lay_out_investigation,
    read_structure,
)
from lacis.graph.layout import IDEAL_DISTANCE, MINIMUM_GAP, ROW_HEIGHTS, spread
from lacis.signals.signal import Severity, Signal
from lacis.signals.store import SignalReport
from lacis.storage.entities import EntityKind
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.positions import Position, PositionStore
from sample_investigation import INVESTIGATION_NAME


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


def drawn_node(drawing: GraphDrawing, identifier: str) -> GraphNode:
    node = drawing.node(identifier)
    assert node is not None

    return node


def test_an_empty_investigation_draws_nothing(
    investigation_connection: sqlite3.Connection,
) -> None:
    # WHEN
    drawing = graph_drawing(investigation_connection)

    # THEN
    assert drawing == GraphDrawing()


def test_each_entity_kind_has_its_shape_and_size(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    expected = {
        scenario.acme: (EntityKind.COMPANY, NodeShape.ROUNDED_SQUARE, 34.0, "entreprise"),
        scenario.jean: (EntityKind.PERSON, NodeShape.CIRCLE, 30.0, "personne"),
        scenario.address: (EntityKind.ADDRESS, NodeShape.DIAMOND, 30.0, "adresse"),
        scenario.acme_office: (
            EntityKind.ESTABLISHMENT,
            NodeShape.SMALL_CIRCLE,
            14.0,
            "établissement",
        ),
        scenario.invest: (
            EntityKind.FOREIGN_COMPANY,
            NodeShape.HEXAGON,
            30.0,
            "entreprise étrangère",
        ),
    }

    for identifier, (kind, shape, size, kind_label) in expected.items():
        node = drawn_node(drawing, identifier)
        assert (node.kind, node.shape, node.size, node.kind_label) == (
            kind,
            shape,
            size,
            kind_label,
        )
    assert len(drawing.nodes) == 9


def test_labels_put_the_birth_month_and_the_town_on_a_second_line(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert drawn_node(drawing, scenario.jean).label == "Jean DUPONT\n1980-05"
    assert drawn_node(drawing, scenario.address).label == "12 RUE DES LILAS\n31000 TOULOUSE"
    assert drawn_node(drawing, scenario.acme).label == "ACME PLOMBERIE"
    assert drawn_node(drawing, scenario.acme_office).label == "Siège — TOULOUSE"


def test_labels_stay_on_one_line_without_birth_month_or_postcode(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    builder.connection.execute(
        "UPDATE entity SET attributes = '{}' WHERE identifier = ?",
        (builder.person("Marie", "MARTIN"),),
    )
    builder.connection.commit()
    builder.address("CHEMIN DU MOULIN TOULOUSE")
    builder.address("5 PLACE DU MARCHE 31000", postcode="31000")

    # WHEN
    labels = {node.label for node in graph_drawing(builder.connection).nodes}

    # THEN
    assert labels == {"Marie MARTIN", "CHEMIN DU MOULIN TOULOUSE", "5 PLACE DU MARCHE 31000"}


def test_closed_companies_and_establishments_are_marked(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    closed = {node.identifier for node in drawing.nodes if node.closed}
    assert closed == {scenario.dupont_services, scenario.dupont_office}


def test_companies_known_only_as_directors_are_partial(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    partial = {node.identifier for node in drawing.nodes if node.partial}
    assert partial == {scenario.holding}


def test_entities_are_drawn_in_rows_from_directors_to_addresses(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    rows = {
        scenario.jean: 0,
        scenario.jean_pierre: 0,
        scenario.holding: 0,
        scenario.invest: 0,
        scenario.acme: 1,
        scenario.dupont_services: 1,
        scenario.acme_office: 2,
        scenario.dupont_office: 2,
        scenario.address: 3,
    }

    for identifier, row in rows.items():
        assert drawn_node(drawing, identifier).y == ROW_HEIGHTS[row]


def test_entities_sit_near_their_neighbours_without_overlapping(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    acme = drawn_node(drawing, scenario.acme)
    dupont_services = drawn_node(drawing, scenario.dupont_services)
    acme_office = drawn_node(drawing, scenario.acme_office)
    dupont_office = drawn_node(drawing, scenario.dupont_office)
    address = drawn_node(drawing, scenario.address)
    assert acme_office.x == acme.x
    assert dupont_office.x == dupont_services.x
    assert address.x == (acme.x + dupont_services.x) / 2

    for row_height in ROW_HEIGHTS.values():
        row = sorted(node.x for node in drawing.nodes if node.y == row_height)
        assert all(right - left >= MINIMUM_GAP for left, right in pairwise(row))


def test_unknown_identifiers_have_no_node(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert drawing.node("company:000000000") is None
    assert drawing.require_node(scenario.acme).label == "ACME PLOMBERIE"


@pytest.mark.usefixtures("scenario")
def test_an_unknown_node_cannot_be_required(builder: InvestigationBuilder) -> None:
    # GIVEN
    drawing = graph_drawing(builder.connection)

    # WHEN
    with pytest.raises(KeyError) as refusal:
        drawing.require_node("company:000000000")

    # THEN
    assert refusal.value.args == ("company:000000000",)


@pytest.mark.parametrize(
    ("positions", "expected"),
    [
        ({"a": 0.0, "b": 0.0, "c": 0.0}, {"a": -MINIMUM_GAP, "b": 0.0, "c": MINIMUM_GAP}),
        ({"a": 0.0, "b": 500.0}, {"a": 0.0, "b": 500.0}),
    ],
    ids=["crowded", "far apart"],
)
def test_crowded_positions_spread_around_their_centre(
    positions: dict[str, float], expected: dict[str, float]
) -> None:
    # WHEN
    spread_positions = spread(positions)

    # THEN
    assert spread_positions == expected


def test_a_crowd_near_another_position_spreads_around_their_common_centre() -> None:
    # WHEN
    spread_positions = spread({"a": 0.0, "b": 0.0, "c": 200.0})

    # THEN
    start = (0.0 - MINIMUM_GAP + 200.0 - 2 * MINIMUM_GAP) / 3
    assert spread_positions == pytest.approx(
        {"a": start, "b": start + MINIMUM_GAP, "c": start + 2 * MINIMUM_GAP}
    )


def edges_between(drawing: GraphDrawing, first: str, second: str) -> list[GraphEdge]:
    return [edge for edge in drawing.edges if {edge.source, edge.target} == {first, second}]


def test_mandates_are_drawn_from_the_director_with_the_role(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    [mandate] = edges_between(drawing, scenario.holding, scenario.acme)
    assert (mandate.kind, mandate.source, mandate.target, mandate.label) == (
        EdgeKind.DIRECTS,
        scenario.holding,
        scenario.acme,
        "Directeur général",
    )
    assert mandate.has_arrow


def test_establishments_are_tied_to_their_company_and_address_without_label(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    for first, second in (
        (scenario.acme_office, scenario.acme),
        (scenario.acme_office, scenario.address),
    ):
        [edge] = edges_between(drawing, first, second)
        assert (edge.kind, edge.label, edge.has_arrow) == (EdgeKind.STRUCTURE, "", False)


def test_a_confirmed_homonym_is_drawn_as_the_same_person(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    [identity] = edges_between(drawing, scenario.jean, scenario.jean_pierre)
    assert (identity.kind, identity.label, identity.has_arrow) == (
        EdgeKind.IDENTITY,
        "même personne",
        False,
    )


def test_the_layout_request_keeps_the_identity_links_out_of_the_rows(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    structure = read_structure(builder.connection)
    known = {scenario.acme: (10.0, 20.0)}
    identity = {scenario.jean, scenario.jean_pierre}

    # WHEN
    request = structure.layout_request(known)

    # THEN
    assert request.entities == structure.entities
    assert request.known == known
    assert [pair for pair in request.pairs if set(pair) == identity] != []
    assert [pair for pair in request.layered_pairs if set(pair) == identity] == []


def test_a_registered_office_reached_through_an_establishment_is_not_drawn_twice(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    other_address = builder.address("3 RUE DU PORT 31000 TOULOUSE", postcode="31000")
    builder.registered_office(scenario.holding, other_address)

    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert edges_between(drawing, scenario.acme, scenario.address) == []
    [office] = edges_between(drawing, scenario.holding, other_address)
    assert office.kind is EdgeKind.STRUCTURE
    assert len(drawing.edges) == 10


@pytest.mark.parametrize(("end", "other"), [("person:1", "company:1"), ("company:1", "person:1")])
def test_an_edge_knows_its_other_end(end: str, other: str) -> None:
    # GIVEN
    edge = GraphEdge("link:1", EdgeKind.DIRECTS, "person:1", "company:1", "Gérant")

    # WHEN
    found = edge.other_end(end)

    # THEN
    assert found == other


@pytest.mark.parametrize(("end", "touched"), [("person:1", True), ("address:1", False)])
def test_an_edge_touches_its_ends_only(end: str, touched: bool) -> None:
    # GIVEN
    edge = GraphEdge("link:1", EdgeKind.DIRECTS, "person:1", "company:1", "Gérant")

    # WHEN
    touches = edge.touches(end)

    # THEN
    assert touches is touched


def signal(subject: str, severity: Severity, *justifying_entities: str) -> Signal:
    return Signal(
        "phoenix_scheme", "Schéma phénix", subject, severity, 0.85, "", justifying_entities
    )


def report(*signals: Signal) -> SignalReport:
    return SignalReport(signals, 1, date(2026, 11, 10), "", datetime(2026, 11, 10, tzinfo=UTC))


def test_flagged_entities_keep_their_highest_severity() -> None:
    # WHEN
    severities = flagged_entities(
        report(
            signal("company:1", Severity.LOW, "person:1"),
            signal("company:2", Severity.HIGH, "person:1", "company:1"),
            signal("company:1", Severity.MEDIUM),
        )
    )

    # THEN
    assert severities == {
        "company:1": Severity.HIGH,
        "company:2": Severity.HIGH,
        "person:1": Severity.HIGH,
    }
    assert flagged_entities(None) == {}
    assert flagged_entities(report()) == {}


def test_signal_subjects_and_their_evidence_are_flagged_in_the_drawing(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(
        builder.connection,
        report(signal(scenario.dupont_services, Severity.HIGH, scenario.acme, scenario.jean)),
    )

    # THEN
    flagged = {node.identifier: node.severity for node in drawing.nodes if node.severity}
    assert flagged == {
        scenario.dupont_services: Severity.HIGH,
        scenario.acme: Severity.HIGH,
        scenario.jean: Severity.HIGH,
    }
    assert all(node.severity is None for node in graph_drawing(builder.connection).nodes)


def test_a_new_graph_waits_for_its_layout(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert drawing.needs_layout
    assert not any(node.placed for node in drawing.nodes)


@pytest.mark.usefixtures("scenario")
def test_a_laid_out_graph_keeps_its_positions(builder: InvestigationBuilder) -> None:
    # WHEN
    placed = lay_out_investigation(builder.connection)

    # THEN
    drawing = graph_drawing(builder.connection)
    stored = PositionStore(builder.connection).positions()
    assert placed == 9
    assert not drawing.needs_layout

    for node in drawing.nodes:
        assert (node.x, node.y) == (stored[node.identifier].x, stored[node.identifier].y)


@pytest.mark.usefixtures("scenario")
def test_laying_out_a_laid_out_graph_changes_nothing(builder: InvestigationBuilder) -> None:
    # GIVEN
    lay_out_investigation(builder.connection)
    drawing = graph_drawing(builder.connection)

    # WHEN
    placed = lay_out_investigation(builder.connection)

    # THEN
    assert placed == 0
    assert graph_drawing(builder.connection) == drawing


def test_entities_do_not_jump_after_an_expansion(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    lay_out_investigation(builder.connection)
    before = {
        node.identifier: (node.x, node.y) for node in graph_drawing(builder.connection).nodes
    }
    newcomer = builder.company("DUPONT RENOVATION")
    builder.mandate(scenario.jean, newcomer)
    builder.registered_office(newcomer, scenario.address)

    # WHEN
    placed = lay_out_investigation(builder.connection)

    # THEN
    after = {node.identifier: (node.x, node.y) for node in graph_drawing(builder.connection).nodes}
    assert placed == 1
    assert {identifier: after[identifier] for identifier in before} == before
    assert math.dist(after[newcomer], after[scenario.jean]) < 3 * IDEAL_DISTANCE


def test_entities_added_after_a_layout_wait_for_their_place(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    lay_out_investigation(builder.connection)
    newcomer = builder.company("DUPONT RENOVATION")
    builder.mandate(scenario.jean, newcomer)
    builder.registered_office(newcomer, scenario.address)

    # WHEN
    waiting = graph_drawing(builder.connection)

    # THEN
    assert [node.identifier for node in waiting.nodes if not node.placed] == [newcomer]


def test_laying_out_lets_other_connections_write_meanwhile(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    with library.open(INVESTIGATION_NAME) as preparing_side:
        plumbers_scenario(InvestigationBuilder(preparing_side.connection))

    def write_elsewhere() -> None:
        with library.open(INVESTIGATION_NAME) as other_side:
            InvestigationBuilder(other_side.connection).address(
                "3 RUE DU PORT 31000 TOULOUSE", postcode="31000"
            )

    # WHEN
    with library.open(INVESTIGATION_NAME) as layout_side:
        placed = lay_out_investigation(layout_side.connection, write_elsewhere)
        positions = PositionStore(layout_side.connection).positions()

    # THEN
    assert placed == 9
    assert len(positions) == 9


def test_positions_moved_by_the_investigator_are_kept_by_the_layout(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    lay_out_investigation(builder.connection)
    PositionStore(builder.connection).move({scenario.acme: (-900.0, -900.0)})
    newcomer = builder.company("DUPONT RENOVATION")
    builder.mandate(scenario.jean_pierre, newcomer)

    # WHEN
    lay_out_investigation(builder.connection)

    # THEN
    stored = PositionStore(builder.connection).positions()
    assert stored[scenario.acme] == Position(-900.0, -900.0, moved_by_investigator=True)
    assert not stored[newcomer].moved_by_investigator
    assert drawn_node(graph_drawing(builder.connection), scenario.acme).x == -900.0


def test_laying_out_again_keeps_only_the_moved_positions(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    lay_out_investigation(builder.connection)
    store = PositionStore(builder.connection)
    store.save({scenario.acme: Position(5000.0, 5000.0)})
    store.move({scenario.holding: (-700.0, 0.0)})

    # WHEN
    placed = lay_out_again(builder.connection)

    # THEN
    stored = store.positions()
    assert placed == 8
    assert stored[scenario.holding] == Position(-700.0, 0.0, moved_by_investigator=True)
    assert (stored[scenario.acme].x, stored[scenario.acme].y) != (5000.0, 5000.0)
    assert len(stored) == 9


def test_an_association_is_drawn_like_a_company_under_its_own_name(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")

    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    association = drawn_node(drawing, scenario.acme)
    assert (association.kind, association.shape, association.kind_label) == (
        EntityKind.COMPANY,
        NodeShape.ROUNDED_SQUARE,
        "association",
    )
    assert drawn_node(drawing, scenario.dupont_services).kind_label == "entreprise"
