import sqlite3

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QAccessible, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.graph.drawing import GraphDrawing, graph_drawing
from lacis.graph.filters import GraphFilter
from lacis.storage.entities import EntityKind
from lacis.ui import announcements
from lacis.ui.graph_controls import FilterChip, ZoomToolbar
from lacis.ui.graph_view import MAXIMUM_SCALE, MINIMUM_SCALE, MOVE_STEP, ZOOM_STEP, GraphView
from lacis.ui.investigation_columns import GraphArea

type Announcement = tuple[str, QAccessible.AnnouncementPoliteness]


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    return plumbers_scenario(InvestigationBuilder(investigation_connection))


@pytest.fixture
def drawing(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> GraphDrawing:
    return graph_drawing(investigation_connection, phoenix_report(scenario))


@pytest.fixture
def area(qtbot: QtBot, icon_factory: IconFactory, drawing: GraphDrawing) -> GraphArea:
    area = GraphArea(icon_factory)
    qtbot.addWidget(area)
    area.resize(900, 640)
    area.show()
    qtbot.waitExposed(area)
    area.show_drawing(drawing)

    return area


@pytest.fixture
def view(area: GraphArea) -> GraphView:
    return area.graph_view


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


def press(view: GraphView, key: Qt.Key, modifier: Qt.KeyboardModifier | None = None) -> None:
    QTest.keyClick(view, key, modifier or Qt.KeyboardModifier.NoModifier)


def scroll_position(view: GraphView) -> tuple[int, int]:
    return (view.horizontalScrollBar().value(), view.verticalScrollBar().value())


def send_mouse(view: GraphView, kind: QEvent.Type, position: QPoint, held: bool) -> None:
    event = QMouseEvent(
        kind,
        QPointF(position),
        QPointF(view.viewport().mapToGlobal(position)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)


def wheel(view: GraphView, steps: int) -> None:
    position = QPointF(view.viewport().rect().center())
    event = QWheelEvent(
        position,
        QPointF(view.viewport().mapToGlobal(position.toPoint())),
        QPoint(),
        QPoint(0, 120 * steps),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(view.viewport(), event)


def test_the_zoom_in_button_zooms_in(area: GraphArea, view: GraphView) -> None:
    # GIVEN
    fitted = view.zoom

    # WHEN
    area.zoom_toolbar.zoom_in_button.click()

    # THEN
    assert view.zoom == pytest.approx(fitted * ZOOM_STEP)
    assert not view.follows_fit


def test_the_zoom_out_button_zooms_out(area: GraphArea, view: GraphView) -> None:
    # GIVEN
    fitted = view.zoom

    # WHEN
    area.zoom_toolbar.zoom_out_button.click()

    # THEN
    assert view.zoom == pytest.approx(fitted / ZOOM_STEP)


def test_the_fit_button_fits_the_graph_again(area: GraphArea, view: GraphView) -> None:
    # GIVEN
    fitted = view.zoom
    area.zoom_toolbar.zoom_in_button.click()

    # WHEN
    area.zoom_toolbar.fit_button.click()

    # THEN
    assert view.zoom == pytest.approx(fitted)
    assert view.follows_fit


def test_the_zoom_stops_at_its_maximum(view: GraphView) -> None:
    # WHEN
    for _ in range(40):
        view.zoom_in()

    # THEN
    assert view.zoom == pytest.approx(MAXIMUM_SCALE)


def test_the_zoom_stops_at_its_minimum(view: GraphView) -> None:
    # WHEN
    for _ in range(60):
        view.zoom_out()

    # THEN
    assert view.zoom == pytest.approx(MINIMUM_SCALE)


@pytest.mark.parametrize(("steps", "factor"), [(1, ZOOM_STEP), (-2, 1 / ZOOM_STEP**2), (0, 1.0)])
def test_the_mouse_wheel_zooms(view: GraphView, steps: int, factor: float) -> None:
    # GIVEN
    fitted = view.zoom

    # WHEN
    wheel(view, steps)

    # THEN
    assert view.zoom == pytest.approx(fitted * factor)


@pytest.mark.parametrize(
    ("key", "factor"),
    [
        (Qt.Key.Key_Plus, ZOOM_STEP),
        (Qt.Key.Key_Equal, ZOOM_STEP),
        (Qt.Key.Key_Minus, 1 / ZOOM_STEP),
    ],
)
def test_the_keys_zoom_like_the_buttons(view: GraphView, key: Qt.Key, factor: float) -> None:
    # GIVEN
    fitted = view.zoom

    # WHEN
    press(view, key)

    # THEN
    assert view.zoom == pytest.approx(fitted * factor)


def test_the_zero_key_fits_the_graph_again(view: GraphView) -> None:
    # GIVEN
    fitted = view.zoom
    press(view, Qt.Key.Key_Plus)

    # WHEN
    press(view, Qt.Key.Key_0)

    # THEN
    assert view.zoom == pytest.approx(fitted)


def test_dragging_the_background_pans_the_graph(view: GraphView) -> None:
    # GIVEN
    before = scroll_position(view)
    start = QPoint(5, 5)

    # WHEN
    send_mouse(view, QEvent.Type.MouseButtonPress, start, held=True)
    send_mouse(view, QEvent.Type.MouseMove, QPoint(45, 35), held=True)
    send_mouse(view, QEvent.Type.MouseMove, QPoint(85, 65), held=True)
    send_mouse(view, QEvent.Type.MouseButtonRelease, QPoint(85, 65), held=False)

    # THEN
    after = scroll_position(view)
    assert after[0] < before[0]
    assert after[1] < before[1]
    assert not view.follows_fit


def test_shift_and_the_arrows_pan_the_graph(view: GraphView) -> None:
    # GIVEN
    before = scroll_position(view)

    # WHEN
    press(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    press(view, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)

    # THEN
    after = scroll_position(view)
    assert after[0] > before[0]
    assert after[1] > before[1]
    assert view.selected_identifier is None


def test_the_arrows_select_a_first_entity(view: GraphView, scenario: PlumbersScenario) -> None:
    # WHEN
    press(view, Qt.Key.Key_Down)

    # THEN
    assert view.selected_identifier in {scenario.jean, scenario.jean_pierre}


@pytest.mark.parametrize(
    ("start", "arrival"), [("acme", "acme_office"), ("acme_office", "address")]
)
def test_the_arrows_move_from_entity_to_linked_entity(
    view: GraphView, scenario: PlumbersScenario, start: str, arrival: str
) -> None:
    # GIVEN
    view.select(getattr(scenario, start))

    # WHEN
    press(view, Qt.Key.Key_Down)

    # THEN
    assert view.selected_identifier == getattr(scenario, arrival)


def test_the_arrows_say_when_no_entity_is_linked_in_their_direction(
    view: GraphView, scenario: PlumbersScenario, heard: list[Announcement]
) -> None:
    # GIVEN
    view.select(scenario.acme_office)
    press(view, Qt.Key.Key_Down)

    # WHEN
    press(view, Qt.Key.Key_Down)

    # THEN
    assert view.selected_identifier == scenario.address
    assert heard[-1] == ("Aucune entité liée dans cette direction", announcements.POLITE)
    assert heard[-2][0].startswith("12 RUE DES LILAS 31000 TOULOUSE, adresse")


def test_escape_clears_the_selection(view: GraphView, scenario: PlumbersScenario) -> None:
    # GIVEN
    view.select(scenario.acme)

    # WHEN
    press(view, Qt.Key.Key_Escape)

    # THEN
    assert view.selected_identifier is None


def test_escape_without_selection_selects_nothing(view: GraphView) -> None:
    # WHEN
    press(view, Qt.Key.Key_Escape)

    # THEN
    assert view.selected_identifier is None


def test_alt_and_the_arrows_move_nothing_without_a_selection(
    qtbot: QtBot, view: GraphView
) -> None:
    # GIVEN
    moved: list[dict[str, tuple[float, float]]] = []
    view.entities_moved.connect(moved.append)

    # WHEN
    press(view, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    qtbot.wait(10)

    # THEN
    assert moved == []


def test_alt_and_the_arrows_move_the_selected_entity(
    qtbot: QtBot, view: GraphView, scenario: PlumbersScenario
) -> None:
    # GIVEN
    view.select(scenario.holding)
    item = view.graph_scene.node_items[scenario.holding]
    start = item.point

    # WHEN
    with qtbot.waitSignal(view.entities_moved) as moved:
        press(view, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)

    # THEN
    assert item.point == (start[0] + MOVE_STEP, start[1])
    assert moved.args == [{scenario.holding: item.point}]


def test_alt_and_up_moves_the_selected_entity_up(
    view: GraphView, scenario: PlumbersScenario
) -> None:
    # GIVEN
    view.select(scenario.holding)
    item = view.graph_scene.node_items[scenario.holding]
    start = item.point

    # WHEN
    press(view, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)

    # THEN
    assert item.point == (start[0], start[1] - MOVE_STEP)


def test_other_keys_keep_their_usual_meaning(view: GraphView, scenario: PlumbersScenario) -> None:
    # GIVEN
    view.select(scenario.acme)

    # WHEN
    press(view, Qt.Key.Key_A)

    # THEN
    assert view.selected_identifier == scenario.acme


def test_a_redrawn_graph_keeps_the_zoom_chosen_by_the_investigator(
    view: GraphView, drawing: GraphDrawing
) -> None:
    # GIVEN
    view.zoom_in()
    zoomed = view.zoom

    # WHEN
    view.show_drawing(drawing)

    # THEN
    assert view.zoom == pytest.approx(zoomed)


def test_a_redrawn_graph_keeps_fitting_after_a_fit(view: GraphView, drawing: GraphDrawing) -> None:
    # GIVEN
    view.zoom_in()
    view.fit()

    # WHEN
    view.show_drawing(drawing)

    # THEN
    assert view.follows_fit


def test_the_filter_chip_shows_every_kind_by_default(area: GraphArea) -> None:
    # WHEN
    text = area.filter_chip.text()

    # THEN
    assert text == "Filtres · tous les types"


def test_filters_hide_entities_and_their_links(
    area: GraphArea, view: GraphView, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chip = area.filter_chip

    # WHEN
    chip.kind_actions[EntityKind.ESTABLISHMENT].setChecked(False)

    # THEN
    assert chip.text() == "Filtres · 2 entités masquées"
    assert chip.accessibleDescription() == "2 entités masquées"
    items = view.graph_scene.node_items
    assert not items[scenario.acme_office].isVisible()
    assert items[scenario.acme].isVisible()
    hidden_edges = [edge for edge in view.graph_scene.edge_items if not edge.isVisible()]
    assert len(hidden_edges) == 4
    assert view.accessibleDescription().endswith(", 2 entités masquées")


def test_flagged_entities_only_keeps_the_ringed_ones(
    area: GraphArea, view: GraphView, scenario: PlumbersScenario
) -> None:
    # GIVEN
    view.select(scenario.holding)

    # WHEN
    area.filter_chip.flagged_action.setChecked(True)

    # THEN
    shown = {
        identifier for identifier, item in view.graph_scene.node_items.items() if item.isVisible()
    }
    assert shown == {scenario.acme, scenario.dupont_services, scenario.jean, scenario.jean_pierre}
    assert view.selected_identifier is None
    assert area.filter_chip.text() == "Filtres · 5 entités masquées"


def test_the_arrows_skip_the_hidden_entities(
    area: GraphArea, view: GraphView, scenario: PlumbersScenario
) -> None:
    # GIVEN
    area.filter_chip.flagged_action.setChecked(True)
    view.select(scenario.acme)

    # WHEN
    press(view, Qt.Key.Key_Down)

    # THEN
    assert view.selected_identifier == scenario.acme


def test_show_everything_waits_for_a_filter(area: GraphArea) -> None:
    # WHEN
    enabled = area.filter_chip.show_everything_action.isEnabled()

    # THEN
    assert not enabled


def test_a_filter_enables_show_everything(area: GraphArea) -> None:
    # GIVEN
    chip = area.filter_chip

    # WHEN
    chip.kind_actions[EntityKind.PERSON].setChecked(False)

    # THEN
    assert chip.show_everything_action.isEnabled()


def test_show_everything_resets_the_filters(area: GraphArea, view: GraphView) -> None:
    # GIVEN
    chip = area.filter_chip
    chip.kind_actions[EntityKind.PERSON].setChecked(False)
    chip.flagged_action.setChecked(True)

    # WHEN
    chip.show_everything_action.trigger()

    # THEN
    assert chip.graph_filter == GraphFilter()
    assert all(action.isChecked() for action in chip.kind_actions.values())
    assert not chip.flagged_action.isChecked()
    assert all(item.isVisible() for item in view.graph_scene.node_items.values())
    assert chip.text() == "Filtres · tous les types"


def test_the_filter_choices_count_the_entities(area: GraphArea) -> None:
    # GIVEN
    chip = area.filter_chip

    # WHEN
    texts = [action.text() for action in (*chip.kind_actions.values(), chip.flagged_action)]

    # THEN
    assert texts == [
        "Entreprises (3)",
        "Personnes (2)",
        "Adresses (1)",
        "Établissements (2)",
        "Entreprises étrangères (1)",
        "Entités signalées seulement (4)",
    ]


def test_a_filter_keeps_applying_to_a_redrawn_graph(
    area: GraphArea, view: GraphView, drawing: GraphDrawing, scenario: PlumbersScenario
) -> None:
    # GIVEN
    area.filter_chip.kind_actions[EntityKind.ADDRESS].setChecked(False)

    # WHEN
    area.show_drawing(drawing)

    # THEN
    assert not view.graph_scene.node_items[scenario.address].isVisible()
    assert area.filter_chip.text() == "Filtres · 1 entité masquée"


def test_the_layout_button_asks_for_a_new_layout(area: GraphArea) -> None:
    # GIVEN
    requests: list[None] = []
    area.layout_requested.connect(lambda: requests.append(None))

    # WHEN
    area.zoom_toolbar.layout_button.click()

    # THEN
    assert requests == [None]


def test_the_controls_show_with_a_graph(area: GraphArea) -> None:
    # WHEN
    shown = [control.isVisible() for control in (area.filter_chip, area.zoom_toolbar, area.legend)]

    # THEN
    assert shown == [True, True, True]


def test_the_controls_hide_without_a_graph(area: GraphArea) -> None:
    # WHEN
    area.show_drawing(GraphDrawing())

    # THEN
    assert not area.filter_chip.isVisible()
    assert not area.zoom_toolbar.isVisible()
    assert area.empty_label.isVisible()


def test_the_list_chip_is_a_checkable_control_next_to_the_filters(area: GraphArea) -> None:
    # WHEN
    chip = area.list_chip

    # THEN
    assert chip.isVisible()
    assert chip.isCheckable()
    assert chip.focusPolicy() & Qt.FocusPolicy.TabFocus
    assert chip.accessibleName() == "Vue liste"
    assert chip.toolTip() == "Vue liste (Ctrl+L)"
    assert chip.x() > area.filter_chip.geometry().right()
    assert chip.y() == area.filter_chip.y()


def toggled_views(area: GraphArea) -> list[bool]:
    toggles: list[bool] = []
    area.list_toggled.connect(toggles.append)

    return toggles


def test_the_list_chip_shows_the_list_view(qtbot: QtBot, area: GraphArea) -> None:
    # GIVEN
    area.graph_view.setFocus()

    # WHEN
    with qtbot.waitSignal(area.list_toggled) as toggled:
        area.list_chip.click()

    # THEN
    assert toggled.args == [True]
    assert area.is_list_shown()
    assert area.shown_view() is area.graph_list
    assert area.graph_list.isVisible()
    assert area.graph_list.hasFocus()
    assert not area.graph_view.isVisible()
    assert not area.zoom_toolbar.isVisible()
    assert not area.legend.isVisible()
    assert area.filter_chip.isVisible()
    assert area.graph_list.mapTo(area, QPoint(0, 0)).y() > area.list_chip.geometry().bottom()


def test_showing_the_list_again_switches_nothing(area: GraphArea) -> None:
    # GIVEN
    area.list_chip.click()
    toggles = toggled_views(area)

    # WHEN
    area.show_list(True)

    # THEN
    assert toggles == []


def test_the_list_chip_shows_the_graph_again(area: GraphArea) -> None:
    # GIVEN
    area.graph_view.setFocus()
    area.list_chip.click()

    # WHEN
    area.list_chip.click()

    # THEN
    assert area.shown_view() is area.graph_view
    assert area.graph_view.hasFocus()
    assert area.zoom_toolbar.isVisible()
    assert area.legend.isVisible()


def test_switching_views_without_the_focus_leaves_the_focus_alone(area: GraphArea) -> None:
    # GIVEN
    area.list_chip.setFocus()

    # WHEN
    area.show_list(True)

    # THEN
    assert area.list_chip.hasFocus()
    assert not area.graph_list.hasFocus()


def test_tab_goes_from_the_filter_chip_to_the_list_chip(area: GraphArea) -> None:
    # GIVEN
    area.activateWindow()
    area.filter_chip.setFocus()

    # WHEN
    QTest.keyClick(area.filter_chip, Qt.Key.Key_Tab)

    # THEN
    assert area.list_chip.hasFocus()


@pytest.mark.parametrize(
    ("list_shown", "view_name"), [(False, "graph_view"), (True, "graph_list")]
)
def test_tab_goes_from_the_chips_to_the_shown_view(
    area: GraphArea, list_shown: bool, view_name: str
) -> None:
    # GIVEN
    area.activateWindow()
    area.show_list(list_shown)
    area.list_chip.setFocus()

    # WHEN
    QTest.keyClick(area.list_chip, Qt.Key.Key_Tab)

    # THEN
    assert getattr(area, view_name).hasFocus()


def test_the_hidden_graph_lets_the_list_speak_for_the_selection(
    area: GraphArea, scenario: PlumbersScenario, heard: list[Announcement]
) -> None:
    # GIVEN
    area.show_list(True)

    # WHEN
    area.reveal(scenario.acme)

    # THEN
    assert area.graph_list.selected_identifier() is None
    assert heard == []


def test_the_graph_shown_again_speaks_for_the_selection(
    area: GraphArea, scenario: PlumbersScenario, heard: list[Announcement]
) -> None:
    # GIVEN
    area.show_list(True)
    area.show_list(False)

    # WHEN
    area.reveal(scenario.holding)

    # THEN
    assert heard[-1][0].startswith("HOLDING DUPONT, entreprise")


def test_an_empty_graph_hides_the_list_chip(area: GraphArea) -> None:
    # GIVEN
    area.show_list(True)

    # WHEN
    area.show_drawing(GraphDrawing())

    # THEN
    assert not area.list_chip.isVisible()
    assert not area.zoom_toolbar.isVisible()
    assert area.empty_label.isVisible()


def test_every_control_is_reachable_with_the_keyboard(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # WHEN
    toolbar = ZoomToolbar(icon_factory)
    chip = FilterChip(icon_factory)
    qtbot.addWidget(toolbar)
    qtbot.addWidget(chip)

    # THEN
    controls: list[QWidget] = [*toolbar.buttons, chip]
    assert all(control.focusPolicy() & Qt.FocusPolicy.TabFocus for control in controls)
    assert [button.toolTip() for button in toolbar.buttons] == [
        "Zoom avant (Ctrl++)",
        "Zoom arrière (Ctrl+-)",
        "Ajuster à la fenêtre (Ctrl+0)",
        "Réorganiser le graphe (Ctrl+Maj+R)",
    ]
    assert [button.accessibleName() for button in toolbar.buttons] == [
        "Zoom avant",
        "Zoom arrière",
        "Ajuster à la fenêtre",
        "Réorganiser le graphe",
    ]
    assert chip.accessibleName() == "Filtres du graphe"


def test_the_graph_takes_the_keyboard_focus(view: GraphView) -> None:
    # WHEN
    policy = view.focusPolicy()

    # THEN
    assert policy & Qt.FocusPolicy.TabFocus
