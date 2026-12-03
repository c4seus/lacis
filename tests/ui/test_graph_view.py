import sqlite3
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QAccessible, QColor, QFont, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import accessible_name
from contrast_checks import (
    HIGH_CONTRAST_INTERFACE_MINIMUM_RATIO,
    HIGH_CONTRAST_TEXT_MINIMUM_RATIO,
    contrast_ratio,
)
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.design.theme_controller import ThemeController, ThemePreference
from lacis.design.tokens import (
    DARK_THEME,
    HIGH_CONTRAST_DARK_THEME,
    HIGH_CONTRAST_LIGHT_THEME,
    LIGHT_THEME,
    Colours,
    Theme,
)
from lacis.graph.drawing import (
    EdgeKind,
    GraphDrawing,
    GraphNode,
    NodeShape,
    graph_drawing,
)
from lacis.signals.signal import Severity
from lacis.storage.entities import EntityKind
from lacis.ui import announcements
from lacis.ui.graph_legend import GraphLegend
from lacis.ui.graph_view import (
    ARROW_LENGTH,
    CLOSED_FILL_OPACITY,
    GRAPH_ACCESSIBLE_NAME,
    RING_GAP,
    RING_WIDTH,
    SELECTION_OPACITY,
    GraphView,
    NodeItem,
    arrow_head,
    boundary_point,
    edge_label_colour,
    edge_label_font,
    edge_pen,
    kind_colour,
    label_colour,
    node_border,
    node_fill,
    ring_path,
    ring_paths,
    ring_pen,
    selection_area,
    selection_colour,
    severity_colour,
    shape_path,
    upright_angle,
)
from lacis.ui.investigation_columns import GraphArea

COLOURS = LIGHT_THEME.colours


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    return plumbers_scenario(InvestigationBuilder(investigation_connection))


@pytest.fixture
def scenario_drawing(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> GraphDrawing:
    return graph_drawing(investigation_connection)


def node(kind: EntityKind, *, closed: bool = False, partial: bool = False) -> GraphNode:
    return GraphNode("company:100000001", kind, "ACME PLOMBERIE", closed, partial, 0.0, 0.0)


def shown_view(qtbot: QtBot, icon_factory: IconFactory, drawing: GraphDrawing) -> GraphView:
    view = GraphView(icon_factory.colours_provider)
    qtbot.addWidget(view)
    view.resize(900, 640)
    view.show()
    qtbot.waitExposed(view)
    view.show_drawing(drawing)

    return view


def pixel_at_node(view: GraphView, identifier: str) -> QColor:
    item = view.graph_scene.node_items[identifier]
    position: QPoint = view.mapFromScene(item.pos())
    image: QImage = view.viewport().grab().toImage()

    return image.pixelColor(position)


def same_colour(first: QColor, second: QColor, tolerance: int = 6) -> bool:
    return all(
        abs(left - right) <= tolerance
        for left, right in (
            (first.red(), second.red()),
            (first.green(), second.green()),
            (first.blue(), second.blue()),
        )
    )


@pytest.mark.parametrize(
    ("shape", "polygon_points"),
    [(NodeShape.DIAMOND, 5), (NodeShape.HEXAGON, 7)],
)
def test_polygon_shapes_have_their_corners(shape: NodeShape, polygon_points: int) -> None:
    # WHEN
    path = shape_path(shape, 30.0)

    # THEN
    assert path.toFillPolygon().count() == polygon_points
    assert path.boundingRect().width() == pytest.approx(30.0)


@pytest.mark.parametrize(
    ("shape", "size"), [(NodeShape.CIRCLE, 30.0), (NodeShape.SMALL_CIRCLE, 14.0)]
)
def test_round_shapes_fill_their_square(shape: NodeShape, size: float) -> None:
    # WHEN
    path = shape_path(shape, size)

    # THEN
    assert path.boundingRect().width() == pytest.approx(size)
    assert path.contains(QPointF(0, 0))
    assert not path.contains(QPointF(size / 2 - 1, size / 2 - 1))


def test_a_rounded_square_leaves_its_corners_empty() -> None:
    # WHEN
    square = shape_path(NodeShape.ROUNDED_SQUARE, 34.0)

    # THEN
    assert square.contains(QPointF(16, 0))
    assert not square.contains(QPointF(16.8, 16.8))


def test_a_diamond_leaves_its_corners_empty() -> None:
    # WHEN
    diamond = shape_path(NodeShape.DIAMOND, 30.0)

    # THEN
    assert diamond.contains(QPointF(0, 14))
    assert not diamond.contains(QPointF(10, 10))


@pytest.mark.parametrize("colours", [LIGHT_THEME.colours, DARK_THEME.colours])
def test_each_kind_takes_its_theme_colour(colours: Colours) -> None:
    # WHEN
    found = {kind: kind_colour(colours, kind) for kind in EntityKind}

    # THEN
    assert found == {
        EntityKind.COMPANY: QColor(colours.company),
        EntityKind.PERSON: QColor(colours.person),
        EntityKind.ADDRESS: QColor(colours.address),
        EntityKind.ESTABLISHMENT: QColor(colours.establishment),
        EntityKind.FOREIGN_COMPANY: QColor(colours.foreign_company),
    }


def test_open_entities_are_filled_with_their_colour() -> None:
    # WHEN
    fill = node_fill(COLOURS, node(EntityKind.COMPANY))

    # THEN
    assert fill == QColor(COLOURS.company)


def test_open_entities_are_ringed_with_the_surface() -> None:
    # WHEN
    border = node_border(COLOURS, node(EntityKind.COMPANY))

    # THEN
    assert border.color() == QColor(COLOURS.surface)
    assert border.dashPattern() == []


def test_closed_entities_are_faded() -> None:
    # WHEN
    fill = node_fill(COLOURS, node(EntityKind.COMPANY, closed=True))

    # THEN
    assert fill.alphaF() == pytest.approx(CLOSED_FILL_OPACITY, abs=0.01)


def test_closed_entities_have_a_dashed_border_of_their_colour() -> None:
    # WHEN
    border = node_border(COLOURS, node(EntityKind.COMPANY, closed=True))

    # THEN
    assert border.color() == QColor(COLOURS.company)
    assert border.dashPattern() != []


def test_partial_entities_have_a_faint_dashed_border() -> None:
    # WHEN
    border = node_border(COLOURS, node(EntityKind.COMPANY, partial=True))

    # THEN
    assert border.color() == QColor(COLOURS.faint_text)
    assert border.dashPattern() != []


def test_the_view_draws_one_item_per_entity(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # WHEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # THEN
    assert set(view.graph_scene.node_items) == {node.identifier for node in scenario_drawing.nodes}
    acme = view.graph_scene.node_items[scenario.acme]
    assert isinstance(acme, NodeItem)
    assert acme.pos() == QPointF(acme.node.x, acme.node.y)
    assert view.accessibleName() == GRAPH_ACCESSIBLE_NAME


@pytest.mark.parametrize("preference", [ThemePreference.LIGHT, ThemePreference.DARK])
def test_the_view_paints_entities_in_their_colours_in_both_themes(
    qtbot: QtBot,
    theme_controller: ThemeController,
    preference: ThemePreference,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    theme_controller.set_preference(preference)
    colours = theme_controller.current_theme.colours
    icon_factory = IconFactory(lambda: theme_controller.current_theme.colours)

    # WHEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # THEN
    expected = {
        scenario.acme: colours.company,
        scenario.jean: colours.person,
        scenario.address: colours.address,
        scenario.acme_office: colours.establishment,
        scenario.invest: colours.foreign_company,
    }

    for identifier, colour in expected.items():
        assert same_colour(pixel_at_node(view, identifier), QColor(colour))


def test_the_view_repaints_when_the_theme_changes(
    qtbot: QtBot,
    icon_factory: IconFactory,
    theme_controller: ThemeController,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    theme_controller.set_preference(ThemePreference.LIGHT)
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # WHEN
    theme_controller.set_preference(ThemePreference.DARK)
    qtbot.wait(10)

    # THEN
    assert same_colour(pixel_at_node(view, scenario.jean), QColor(DARK_THEME.colours.person))


def test_the_view_fits_the_whole_graph_without_enlarging_it(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # WHEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # THEN
    assert 0 < view.transform().m11() <= 1.0

    for item in view.graph_scene.node_items.values():
        shown = view.mapFromScene(item.sceneBoundingRect()).boundingRect()
        assert view.viewport().rect().contains(shown)


def test_a_smaller_view_shrinks_the_graph_to_fit(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # WHEN
    view.resize(400, 300)
    qtbot.wait(10)

    # THEN
    assert view.transform().m11() < 1.0


def test_an_empty_graph_is_shown_at_its_true_size(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # WHEN
    view.show_drawing(GraphDrawing())

    # THEN
    assert view.transform().m11() == 1.0


def test_the_legend_names_each_kind(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # WHEN
    legend = GraphLegend(icon_factory.colours_provider)
    qtbot.addWidget(legend)
    legend.show()
    legend.grab()

    # THEN
    assert legend.texts == [
        "Entreprise",
        "Personne",
        "Adresse",
        "Établissement",
        "Étranger",
        "Mandat",
        "Rattachement",
        "Même personne",
        "Signal\u00a0:",
        "fort",
        "moyen",
        "faible",
        "Note",
        "Verdict\u00a0:",
        "à vérifier",
        "suspect",
        "écarté",
        "confirmé",
    ]
    assert legend.accessibleDescription() == ", ".join(legend.texts)
    assert legend.accessibleName() == "Légende du graphe"


def test_the_legend_holds_on_one_line_in_a_wide_graph(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    legend = GraphLegend(icon_factory.colours_provider)
    qtbot.addWidget(legend)

    # WHEN
    legend.fit(2000)

    # THEN
    assert legend.width() < 2000


def test_the_legend_wraps_its_entries_to_fit_a_narrow_graph(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    legend = GraphLegend(icon_factory.colours_provider)
    qtbot.addWidget(legend)
    legend.fit(2000)
    one_line_height = legend.height()

    # WHEN
    legend.fit(200)

    # THEN
    assert legend.width() == 200
    assert legend.height() > one_line_height


def test_the_graph_area_shows_the_legend_once_there_is_a_graph(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # GIVEN
    area = shown_area(qtbot, icon_factory)

    # WHEN
    area.show_drawing(scenario_drawing)

    # THEN
    assert area.legend.isVisible()
    assert not area.empty_label.isVisible()
    assert area.legend.geometry().bottom() == 600 - 12 - 1


def shown_area(qtbot: QtBot, icon_factory: IconFactory) -> GraphArea:
    area = GraphArea(icon_factory)
    qtbot.addWidget(area)
    area.resize(800, 600)
    area.show()

    return area


def test_the_graph_area_hides_the_legend_without_a_graph(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # GIVEN
    area = shown_area(qtbot, icon_factory)
    area.show_drawing(scenario_drawing)

    # WHEN
    area.show_drawing(GraphDrawing())

    # THEN
    assert not area.legend.isVisible()
    assert area.empty_label.isVisible()


@pytest.mark.parametrize(
    ("kind", "colour", "width"),
    [(EdgeKind.DIRECTS, COLOURS.person, 1.6), (EdgeKind.STRUCTURE, COLOURS.graph_edge, 1.0)],
)
def test_mandates_and_structure_links_are_drawn_plain(
    kind: EdgeKind, colour: str, width: float
) -> None:
    # WHEN
    pen = edge_pen(COLOURS, kind)

    # THEN
    assert (pen.color(), pen.widthF(), pen.dashPattern()) == (QColor(colour), width, [])


def test_identities_are_drawn_dashed_in_their_colour() -> None:
    # WHEN
    identity = edge_pen(COLOURS, EdgeKind.IDENTITY)

    # THEN
    assert identity.color() == QColor(COLOURS.identity)
    assert identity.widthF() == 2.0
    assert [length * identity.widthF() for length in identity.dashPattern()] == [6.0, 4.0]


@pytest.mark.parametrize(
    ("kind", "colour", "weight"),
    [
        (EdgeKind.IDENTITY, COLOURS.identity, QFont.Weight.DemiBold),
        (EdgeKind.DIRECTS, COLOURS.muted_text, QFont.Weight.Normal),
    ],
)
def test_the_same_person_label_is_bold_in_the_identity_colour(
    kind: EdgeKind, colour: str, weight: QFont.Weight
) -> None:
    # WHEN
    found = (edge_label_colour(COLOURS, kind), edge_label_font(kind).weight())

    # THEN
    assert found == (QColor(colour), weight)


def test_edges_stop_at_the_border_of_a_circle() -> None:
    # GIVEN
    circle = shape_path(NodeShape.CIRCLE, 30.0)

    # WHEN
    point = boundary_point(circle, QPointF(100, 100), QPointF(100, 300))

    # THEN
    assert point.x() == pytest.approx(100)
    assert point.y() == pytest.approx(115, abs=0.01)


def test_edges_stop_at_the_corner_of_a_diamond() -> None:
    # GIVEN
    diamond = shape_path(NodeShape.DIAMOND, 30.0)

    # WHEN
    corner = boundary_point(diamond, QPointF(0, 0), QPointF(200, 0))

    # THEN
    assert corner.x() == pytest.approx(15, abs=0.01)


@pytest.mark.parametrize(
    ("source", "target", "angle"),
    [
        (QPointF(0, 0), QPointF(10, 0), 0),
        (QPointF(10, 0), QPointF(0, 0), 0),
        (QPointF(0, 0), QPointF(0, 10), 90),
        (QPointF(0, 10), QPointF(0, 0), 90),
        (QPointF(0, 0), QPointF(-10, -10), 45),
    ],
)
def test_edge_labels_are_never_upside_down(source: QPointF, target: QPointF, angle: float) -> None:
    # WHEN
    found = upright_angle(source, target)

    # THEN
    assert found == pytest.approx(angle)


def test_an_arrow_points_at_its_tip() -> None:
    # WHEN
    arrow = arrow_head(QPointF(0, 100), QPointF(0, 0))

    # THEN
    assert arrow.at(0) == QPointF(0, 100)
    assert arrow.at(1).y() == pytest.approx(100 - ARROW_LENGTH)
    assert arrow.at(1).x() == -arrow.at(2).x()


def test_an_arrow_between_two_same_points_is_empty() -> None:
    # WHEN
    arrow = arrow_head(QPointF(5, 5), QPointF(5, 5))

    # THEN
    assert arrow.isEmpty()


def test_the_view_draws_the_links_under_the_entities(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # WHEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    view.grab()

    # THEN
    edges = view.graph_scene.edge_items
    assert len(edges) == len(scenario_drawing.edges) == 9
    assert all(edge.zValue() < 0 for edge in edges)
    identity = next(edge for edge in edges if edge.edge.kind is EdgeKind.IDENTITY)
    assert identity.arrow.isEmpty()
    mandate = next(
        edge
        for edge in edges
        if {edge.edge.source, edge.edge.target} == {scenario.jean, scenario.dupont_services}
    )
    company = view.graph_scene.node_items[scenario.dupont_services]
    assert not mandate.arrow.isEmpty()
    assert mandate.end.y() == pytest.approx(company.y() - 17, abs=0.01)
    assert mandate.boundingRect().contains(mandate.middle)


def flagged_drawing(connection: sqlite3.Connection, scenario: PlumbersScenario) -> GraphDrawing:
    return graph_drawing(connection, phoenix_report(scenario))


@pytest.mark.parametrize("colours", [LIGHT_THEME.colours, DARK_THEME.colours])
def test_each_severity_rings_in_its_colour(colours: Colours) -> None:
    # WHEN
    found = {severity: severity_colour(colours, severity) for severity in Severity}

    # THEN
    assert found == {
        Severity.HIGH: QColor(colours.high_severity),
        Severity.MEDIUM: QColor(colours.medium_severity),
        Severity.LOW: QColor(colours.low_severity),
    }
    assert ring_pen(colours, Severity.HIGH).widthF() == RING_WIDTH


def test_each_severity_has_its_own_ring_pattern() -> None:
    # WHEN
    styles = {severity: ring_pen(COLOURS, severity).style() for severity in Severity}

    # THEN
    assert styles == {
        Severity.HIGH: Qt.PenStyle.SolidLine,
        Severity.MEDIUM: Qt.PenStyle.SolidLine,
        Severity.LOW: Qt.PenStyle.CustomDashLine,
    }


def test_an_entity_without_signal_has_no_ring() -> None:
    # WHEN
    rings = ring_paths(node(EntityKind.COMPANY))

    # THEN
    assert rings == []


def test_a_high_severity_has_a_double_ring() -> None:
    # GIVEN
    company = node(EntityKind.COMPANY)

    # WHEN
    rings = {severity: ring_paths(replace(company, severity=severity)) for severity in Severity}

    # THEN
    assert {severity: len(paths) for severity, paths in rings.items()} == {
        Severity.HIGH: 2,
        Severity.MEDIUM: 1,
        Severity.LOW: 1,
    }
    inner, outer = rings[Severity.HIGH]
    assert outer.boundingRect().width() - inner.boundingRect().width() == pytest.approx(
        2 * (RING_WIDTH + RING_GAP)
    )


@pytest.mark.parametrize(
    ("entity", "width"),
    [
        (GraphNode("company:1", EntityKind.COMPANY, "ACME", False, False, 0, 0), 45.0),
        (GraphNode("person:1", EntityKind.PERSON, "Jean DUPONT", False, False, 0, 0), 41.0),
    ],
)
def test_the_ring_follows_the_shape_three_pixels_away(entity: GraphNode, width: float) -> None:
    # WHEN
    ring = ring_path(entity)

    # THEN
    assert ring.boundingRect().width() == pytest.approx(width)


def test_the_selection_is_a_square_around_the_entity() -> None:
    # WHEN
    area = selection_area(node(EntityKind.COMPANY))

    # THEN
    assert area.width() == pytest.approx(58.0)


def test_the_selection_is_a_soft_accent() -> None:
    # WHEN
    colour = selection_colour(COLOURS)

    # THEN
    assert colour.name() == QColor(COLOURS.accent).name()
    assert colour.alphaF() == pytest.approx(SELECTION_OPACITY, abs=0.01)


def pixel_beside_node(view: GraphView, identifier: str, offset: float) -> QColor:
    item = view.graph_scene.node_items[identifier]
    position = view.mapFromScene(item.pos() + QPointF(offset, 0))

    return view.viewport().grab().toImage().pixelColor(position)


@pytest.mark.parametrize(
    "case", [("acme", True), ("holding", False)], ids=["flagged", "not flagged"]
)
def test_flagged_entities_are_ringed_in_the_severity_colour(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
    case: tuple[str, bool],
) -> None:
    # GIVEN
    entity, ringed = case
    view = shown_view(qtbot, icon_factory, flagged_drawing(investigation_connection, scenario))
    view.resetTransform()
    identifier = getattr(scenario, entity)

    # WHEN
    view.centerOn(view.graph_scene.node_items[identifier])

    # THEN
    beside = pixel_beside_node(view, identifier, 17 + 1 + 3 + 1.5)
    assert same_colour(beside, QColor(COLOURS.high_severity), 40) is ringed


def test_a_click_selects_an_entity_and_tells_who_listens(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # WHEN
    with qtbot.waitSignal(view.selection_changed) as selected:
        click_on(view, scenario.acme)

    # THEN
    assert selected.args == [scenario.acme]
    assert view.graph_scene.node_items[scenario.acme].isSelected()
    assert view.selected_identifier == scenario.acme


def click_on(view: GraphView, identifier: str) -> None:
    item = view.graph_scene.node_items[identifier]
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.mapFromScene(item.pos()))


def test_a_click_on_the_background_clears_the_selection(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    click_on(view, scenario.acme)

    # WHEN
    with qtbot.waitSignal(view.selection_changed) as cleared:
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(2, 2))

    # THEN
    assert cleared.args == [""]
    assert view.selected_identifier is None


def test_an_entity_missing_from_the_graph_cannot_be_selected(
    qtbot: QtBot, icon_factory: IconFactory, scenario_drawing: GraphDrawing
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)

    # WHEN
    with qtbot.assertNotEmitted(view.selection_changed, wait=10):
        selected = view.select("company:000000000")

    # THEN
    assert not selected


def test_the_selection_is_painted(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    view.resetTransform()
    view.centerOn(view.graph_scene.node_items[scenario.holding])
    before = pixel_beside_node(view, scenario.holding, 22)

    # WHEN
    selected = view.select(scenario.holding)

    # THEN
    assert selected
    assert pixel_beside_node(view, scenario.holding, 22) != before


def test_the_selection_survives_a_new_drawing(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    view.select(scenario.holding)

    # WHEN
    with qtbot.assertNotEmitted(view.selection_changed, wait=10):
        view.show_drawing(flagged_drawing(investigation_connection, scenario))

    # THEN
    assert view.graph_scene.node_items[scenario.holding].isSelected()


def test_an_empty_drawing_loses_the_selection(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    view.select(scenario.holding)

    # WHEN
    with qtbot.waitSignal(view.selection_changed) as lost:
        view.show_drawing(GraphDrawing())

    # THEN
    assert lost.args == [""]


Announcement = tuple[str, QAccessible.AnnouncementPoliteness]


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[Announcement]:
    messages: list[Announcement] = []

    def record(
        widget: QWidget,
        message: str,
        politeness: QAccessible.AnnouncementPoliteness = announcements.ASSERTIVE,
    ) -> None:
        messages.append((message, politeness))

    monkeypatch.setattr(announcements, "announce", record)

    return messages


def spoken_description(view: GraphView) -> str:
    interface = QAccessible.queryAccessibleInterface(view)
    assert interface is not None

    return interface.text(QAccessible.Text.Description)


def test_screen_readers_hear_the_name_and_the_size_of_the_graph(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    view = described_view(qtbot, icon_factory, investigation_connection, scenario)

    # WHEN
    description = spoken_description(view)

    # THEN
    assert description == "9 entités, 9 liens, 4 entités signalées"
    assert accessible_name(view) == "Graphe de l'enquête"


def described_view(
    qtbot: QtBot,
    icon_factory: IconFactory,
    connection: sqlite3.Connection,
    scenario: PlumbersScenario,
) -> GraphView:
    return shown_view(qtbot, icon_factory, flagged_drawing(connection, scenario))


def test_screen_readers_hear_the_selected_entity_its_kind_and_its_links(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
    heard: list[Announcement],
) -> None:
    # GIVEN
    view = described_view(qtbot, icon_factory, investigation_connection, scenario)

    # WHEN
    click_on(view, scenario.dupont_services)

    # THEN
    assert heard == [
        (
            "DUPONT SERVICES, entreprise, fermée, 2 liens, signal de sévérité forte",
            announcements.POLITE,
        )
    ]
    assert spoken_description(view) == (
        "DUPONT SERVICES, entreprise, fermée, 2 liens, signal de sévérité forte. "
        "Liens\u00a0: établissement Siège — TOULOUSE\u00a0; "
        "Président\u00a0: Jean DUPONT (1980-05)."
    )


def test_selecting_the_same_entity_again_is_heard_once(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
    heard: list[Announcement],
) -> None:
    # GIVEN
    view = described_view(qtbot, icon_factory, investigation_connection, scenario)
    click_on(view, scenario.dupont_services)

    # WHEN
    view.select(scenario.dupont_services)

    # THEN
    assert len(heard) == 1


def test_clearing_the_selection_describes_the_graph_again(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    view = described_view(qtbot, icon_factory, investigation_connection, scenario)
    click_on(view, scenario.dupont_services)

    # WHEN
    view.graph_scene.clearSelection()

    # THEN
    assert spoken_description(view) == "9 entités, 9 liens, 4 entités signalées"


def test_an_empty_graph_is_described_without_being_heard(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
    heard: list[Announcement],
) -> None:
    # GIVEN
    view = described_view(qtbot, icon_factory, investigation_connection, scenario)
    click_on(view, scenario.dupont_services)

    # WHEN
    view.show_drawing(GraphDrawing())

    # THEN
    assert spoken_description(view) == "Graphe vide"
    assert len(heard) == 1


def send_mouse(view: GraphView, kind: QEvent.Type, position: QPoint, held: bool) -> None:
    buttons = Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton
    event = QMouseEvent(
        kind,
        QPointF(position),
        QPointF(view.viewport().mapToGlobal(position)),
        Qt.MouseButton.LeftButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)


def drag(view: GraphView, start: QPoint, end: QPoint) -> None:
    send_mouse(view, QEvent.Type.MouseButtonPress, start, held=True)
    middle = (start + end) / 2
    send_mouse(view, QEvent.Type.MouseMove, middle, held=True)
    send_mouse(view, QEvent.Type.MouseMove, end, held=True)
    send_mouse(view, QEvent.Type.MouseButtonRelease, end, held=False)


def test_the_investigator_moves_an_entity_and_its_links_follow(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    holding = view.graph_scene.node_items[scenario.holding]
    [mandate] = holding.edge_items
    start = view.mapFromScene(holding.pos())
    end = start + QPoint(40, 60)

    # WHEN
    with qtbot.waitSignal(view.entities_moved) as moved:
        drag(view, start, end)

    # THEN
    [positions] = moved.args
    assert list(positions) == [scenario.holding]
    assert positions[scenario.holding] == holding.point
    reached = view.mapToScene(end)
    assert holding.x() == pytest.approx(reached.x(), abs=1)
    assert holding.y() == pytest.approx(reached.y(), abs=1)
    assert mandate.start == boundary_point(
        holding.path, holding.pos(), view.graph_scene.node_items[scenario.acme].pos()
    )


def test_a_simple_click_moves_nothing(
    qtbot: QtBot,
    icon_factory: IconFactory,
    scenario: PlumbersScenario,
    scenario_drawing: GraphDrawing,
) -> None:
    # GIVEN
    view = shown_view(qtbot, icon_factory, scenario_drawing)
    holding = view.graph_scene.node_items[scenario.holding]

    # WHEN
    with qtbot.assertNotEmitted(view.entities_moved, wait=10):
        drag(view, view.mapFromScene(holding.pos()), view.mapFromScene(holding.pos()))

    # THEN
    assert holding.isSelected()


def hexadecimal(colour: QColor) -> str:
    return colour.name(QColor.NameFormat.HexRgb)


@pytest.mark.parametrize(
    "theme", [HIGH_CONTRAST_LIGHT_THEME, HIGH_CONTRAST_DARK_THEME], ids=lambda theme: theme.name
)
def test_the_graph_stays_readable_in_high_contrast(theme: Theme) -> None:
    # GIVEN
    colours = theme.colours
    background = colours.graph_background

    # WHEN
    drawn = [
        *(kind_colour(colours, kind) for kind in EntityKind),
        *(edge_pen(colours, kind).color() for kind in EdgeKind),
        *(severity_colour(colours, severity) for severity in Severity),
        QColor(colours.faint_text),
    ]

    # THEN
    for colour in drawn:
        assert (
            contrast_ratio(hexadecimal(colour), background)
            >= HIGH_CONTRAST_INTERFACE_MINIMUM_RATIO
        )
    written = [label_colour(colours, kind) for kind in EntityKind] + [
        edge_label_colour(colours, kind) for kind in EdgeKind
    ]

    for colour in written:
        assert contrast_ratio(hexadecimal(colour), background) >= HIGH_CONTRAST_TEXT_MINIMUM_RATIO


def test_hovering_an_entity_writes_its_kind_state_and_severity(
    qtbot: QtBot,
    icon_factory: IconFactory,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
) -> None:
    # WHEN
    view = shown_view(qtbot, icon_factory, flagged_drawing(investigation_connection, scenario))

    # THEN
    items = view.graph_scene.node_items
    assert items[scenario.dupont_services].toolTip() == (
        "DUPONT SERVICES, entreprise, fermée, 2 liens, signal de sévérité forte"
    )
    assert items[scenario.holding].toolTip() == (
        "HOLDING DUPONT, entreprise, connue comme dirigeante seulement, 1 lien"
    )
