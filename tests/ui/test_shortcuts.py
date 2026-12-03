from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.data_table import IDENTIFIER_ROLE
from lacis.ui.header_bar import SEARCH_HINT_RIGHT_MARGIN
from lacis.ui.main_window import MainWindow
from sample_investigation import INVESTIGATION_NAME

CONTROL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        jean = builder.person("Jean", "DUPONT")
        builder.mandate(jean, builder.company("SOCIETE ANNONCEE", date(2024, 5, 2)))

    return library


def press(key: Qt.Key, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    focused = QApplication.focusWidget()
    assert isinstance(focused, QWidget)
    QTest.keyClick(focused, key, modifier)


def focus_graph(window: MainWindow) -> None:
    window.investigation_page.graph_view.setFocus()
    assert window.investigation_page.graph_view.hasFocus()


def select_company(window: MainWindow) -> str:
    page = window.investigation_page
    company = next(
        node.identifier for node in page.graph_view.drawing.nodes if node.label.startswith("SOC")
    )
    page.show_entity(company, "")

    return company


@pytest.mark.parametrize(
    ("key", "modifier"),
    [(Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_F, CONTROL)],
    ids=["slash", "ctrl f"],
)
def test_slash_and_ctrl_f_go_to_the_search_with_its_text_selected(
    window: MainWindow, key: Qt.Key, modifier: Qt.KeyboardModifier
) -> None:
    # GIVEN
    field = window.header_bar.search_field
    field.setText("plomberie")
    focus_graph(window)

    # WHEN
    press(key, modifier)

    # THEN
    assert field.hasFocus()
    assert field.selectedText() == "plomberie"


def test_a_slash_typed_in_a_text_field_stays_in_the_text(window: MainWindow) -> None:
    # GIVEN
    field = window.header_bar.search_field
    field.setFocus()

    # WHEN
    QTest.keyClicks(field, "12/2024")

    # THEN
    assert field.text() == "12/2024"


def test_a_slash_typed_in_the_filter_of_a_table_stays_in_the_filter(window: MainWindow) -> None:
    # GIVEN
    entities = window.investigation_page.details_panel.entities_tab
    window.main_menu_bar.tab_actions[2].trigger()
    entities.filter_field.setFocus()

    # WHEN
    QTest.keyClicks(entities.filter_field, "a/b")

    # THEN
    assert entities.filter_field.text() == "a/b"
    assert entities.filter_field.hasFocus()
    assert window.header_bar.search_field.text() == ""


def test_the_shortcuts_wait_for_an_open_investigation(window: MainWindow) -> None:
    # GIVEN
    window.show_home()
    window.start_new_investigation()
    name = window.home_screen.new_investigation_panel.fields.name_field.input
    name.setFocus()

    # WHEN
    QTest.keyClicks(name, "plombiers/31")
    QTest.keyClick(name, Qt.Key.Key_F, CONTROL)
    QTest.keyClick(name, Qt.Key.Key_E, CONTROL)

    # THEN
    assert name.text() == "plombiers/31"
    assert name.hasFocus()
    assert window.review_actions.expansions == {}


def test_the_search_waits_for_an_open_investigation(window: MainWindow) -> None:
    # GIVEN
    window.show_home()

    # WHEN
    window.focus_search()

    # THEN
    assert not window.header_bar.search_field.hasFocus()


def test_ctrl_zero_fits_the_graph(window: MainWindow) -> None:
    # GIVEN
    view = window.investigation_page.graph_view
    view.zoom_in()
    zoomed = view.transform().m11()
    window.header_bar.search_field.setFocus()

    # WHEN
    press(Qt.Key.Key_0, CONTROL)

    # THEN
    assert view.transform().m11() != zoomed
    assert window.header_bar.search_field.text() == ""


def test_ctrl_e_waits_for_a_selected_entity(window: MainWindow) -> None:
    # WHEN
    expand_action = window.main_menu_bar.expand_action

    # THEN
    assert not expand_action.isEnabled()


def test_selecting_an_entity_enables_ctrl_e(window: MainWindow) -> None:
    # WHEN
    select_company(window)

    # THEN
    assert window.main_menu_bar.expand_action.isEnabled()


def test_ctrl_e_expands_the_selected_entity(qtbot: QtBot, window: MainWindow) -> None:
    # GIVEN
    expand_action = window.main_menu_bar.expand_action
    company = select_company(window)
    focus_graph(window)

    # WHEN
    press(Qt.Key.Key_E, CONTROL)

    # THEN
    assert company in window.review_actions.expansions
    assert not expand_action.isEnabled()
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=10_000)
    assert expand_action.isEnabled()


def test_ctrl_e_is_disabled_once_back_home(window: MainWindow) -> None:
    # GIVEN
    select_company(window)

    # WHEN
    window.show_home()

    # THEN
    assert not window.main_menu_bar.expand_action.isEnabled()


def test_ctrl_l_switches_to_the_list_view(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    window.header_bar.search_field.setFocus()

    # WHEN
    press(Qt.Key.Key_L, CONTROL)

    # THEN
    assert page.is_list_shown()
    assert page.graph_area.graph_list.hasFocus()
    assert window.header_bar.search_field.text() == ""


def test_down_in_the_list_view_selects_the_entity_it_reaches(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    window.header_bar.search_field.setFocus()
    press(Qt.Key.Key_L, CONTROL)

    # WHEN
    press(Qt.Key.Key_Down)

    # THEN
    assert page.selected_entity is not None
    assert page.selected_entity == page.graph_area.graph_list.currentIndex().data(IDENTIFIER_ROLE)


def test_ctrl_l_switches_back_to_the_graph_with_the_selection(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    window.header_bar.search_field.setFocus()
    press(Qt.Key.Key_L, CONTROL)
    press(Qt.Key.Key_Down)

    # WHEN
    press(Qt.Key.Key_L, CONTROL)

    # THEN
    assert not page.is_list_shown()
    assert page.graph_view.hasFocus()
    assert page.graph_view.selected_identifier == page.selected_entity


def test_alt_and_a_number_switch_to_a_details_tab_and_focus_it(window: MainWindow) -> None:
    # GIVEN
    tabs = window.investigation_page.details_panel.tabs
    focus_graph(window)

    # WHEN
    press(Qt.Key.Key_3, ALT)

    # THEN
    assert tabs.currentIndex() == 2
    assert tabs.tabBar().hasFocus()


@pytest.mark.parametrize(
    "case",
    [
        (2, Qt.Key.Key_PageDown, CONTROL, 3),
        (3, Qt.Key.Key_PageDown, CONTROL, 0),
        (0, Qt.Key.Key_PageUp, CONTROL, 3),
        (3, Qt.Key.Key_1, ALT, 0),
    ],
    ids=["next", "next after the last", "previous before the first", "first"],
)
def test_the_details_tabs_are_switched_from_the_keyboard(
    window: MainWindow, case: tuple[int, Qt.Key, Qt.KeyboardModifier, int]
) -> None:
    # GIVEN
    start, key, modifier, expected = case
    tabs = window.investigation_page.details_panel.tabs
    tabs.setCurrentIndex(start)
    focus_graph(window)

    # WHEN
    press(key, modifier)

    # THEN
    assert tabs.currentIndex() == expected


def test_the_search_tells_its_shortcuts(window: MainWindow) -> None:
    # WHEN
    hint = window.header_bar.shortcut_hint

    # THEN
    assert hint.text() == "/"
    assert window.header_bar.search_field.accessibleDescription() == (
        "Raccourcis\u00a0: / ou Ctrl+F"
    )


def test_the_search_shows_its_shortcut_once_it_loses_the_focus(window: MainWindow) -> None:
    # GIVEN
    window.header_bar.search_field.setFocus()

    # WHEN
    focus_graph(window)

    # THEN
    assert window.header_bar.shortcut_hint.isVisible()


def test_the_search_shows_its_shortcut_until_it_has_the_focus(window: MainWindow) -> None:
    # GIVEN
    focus_graph(window)

    # WHEN
    window.header_bar.search_field.setFocus()

    # THEN
    assert not window.header_bar.shortcut_hint.isVisible()


def test_the_shortcut_of_the_search_is_hidden_once_back_home(window: MainWindow) -> None:
    # GIVEN
    focus_graph(window)

    # WHEN
    window.show_home()

    # THEN
    assert not window.header_bar.shortcut_hint.isVisible()


def test_the_shortcut_of_the_search_keeps_its_margin_when_the_window_grows(
    window: MainWindow,
) -> None:
    # GIVEN
    window.resize(1300, 800)

    # WHEN
    window.resize(1440, 900)

    # THEN
    QApplication.processEvents()
    field = window.header_bar.search_field
    hint = window.header_bar.shortcut_hint
    assert field.width() - hint.geometry().right() - 1 == SEARCH_HINT_RIGHT_MARGIN
