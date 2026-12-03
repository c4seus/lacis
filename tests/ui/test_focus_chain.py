from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.storage.entities import EntityKind
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.focus_chain import focusable_descendants, place_after
from lacis.ui.main_window import MainWindow
from sample_investigation import INVESTIGATION_NAME


def reachable(widget: QWidget) -> bool:
    tab_focus = widget.focusPolicy() & Qt.FocusPolicy.TabFocus

    return bool(tab_focus) and widget.isVisible() and widget.isEnabled()


def walk(start: QWidget, step: Callable[[QWidget], QWidget | None]) -> list[QWidget]:
    order = [start]
    widget = step(start)

    while widget is not None and widget is not start:
        if reachable(widget):
            order.append(widget)
        widget = step(widget)

    return order


def tab_order(start: QWidget) -> list[QWidget]:
    return walk(start, QWidget.nextInFocusChain)


def reverse_tab_order(start: QWidget) -> list[QWidget]:
    return walk(start, QWidget.previousInFocusChain)


def follows(order: list[QWidget], anchor: QWidget, widgets: list[QWidget]) -> bool:
    start = order.index(anchor) + 1

    return order[start : start + len(widgets)] == widgets


def test_widgets_added_to_a_container_come_last_in_the_focus_chain(qtbot: QtBot) -> None:
    # GIVEN
    _root, first, _container, last, added = container_between_buttons(qtbot)

    # WHEN
    order = tab_order(first)

    # THEN
    assert order == [first, last, *added]


def container_between_buttons(
    qtbot: QtBot,
) -> tuple[QWidget, QPushButton, QWidget, QPushButton, list[QPushButton]]:
    root = QWidget()
    qtbot.addWidget(root)
    layout = QVBoxLayout(root)
    first = QPushButton("Premier", root)
    container = QWidget(root)
    last = QPushButton("Dernier", root)

    for widget in (first, container, last):
        layout.addWidget(widget)
    inner = QVBoxLayout(container)
    added = [QPushButton(text, container) for text in ("Un", "Deux")]
    inner.addWidget(QLabel("Titre", container))

    for button in added:
        inner.addWidget(button)
    root.show()

    return root, first, container, last, added


def test_widgets_added_to_a_container_follow_its_anchor(qtbot: QtBot) -> None:
    # GIVEN
    _root, first, container, last, added = container_between_buttons(qtbot)

    # WHEN
    place_after(container, container)

    # THEN
    assert tab_order(first) == [first, *added, last]
    assert container.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert focusable_descendants(container) == added


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.mandate(
            builder.person("Jean", "DUPONT"),
            builder.company("SOCIETE", date(2024, 5, 2), identifier="company:111111111"),
        )

    return library


@pytest.fixture
def window(qtbot: QtBot, window: MainWindow) -> MainWindow:
    page = window.investigation_page
    company = next(
        node.identifier
        for node in page.graph_view.drawing.nodes
        if node.kind is EntityKind.COMPANY
    )
    page.show_entity(company, "")
    qtbot.waitUntil(page.details_panel.entity_sheet.expand_button.isVisible)

    return window


def queue_widgets(window: MainWindow) -> list[QWidget]:
    review_list = window.investigation_page.queue_column.review_list

    return [widget for widget in focusable_descendants(review_list.content) if reachable(widget)]


def sheet_widgets(window: MainWindow) -> list[QWidget]:
    sheet = window.investigation_page.details_panel.entity_sheet

    return [widget for widget in focusable_descendants(sheet.content) if reachable(widget)]


def test_the_rows_of_the_review_column_come_in_their_region(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    review_list = page.queue_column.review_list

    # WHEN
    order = tab_order(window.header_bar.search_field)

    # THEN
    rows = queue_widgets(window)
    assert review_list.rows[0] in rows
    assert follows(order, review_list, rows)
    assert order.index(rows[-1]) < order.index(page.graph_area.filter_chip)


def test_the_widgets_of_the_sheet_come_in_the_details_panel(window: MainWindow) -> None:
    # GIVEN
    sheet = window.investigation_page.details_panel.entity_sheet

    # WHEN
    order = tab_order(window.header_bar.search_field)

    # THEN
    widgets = sheet_widgets(window)
    assert sheet.expand_button in widgets
    assert follows(order, sheet, widgets)
    assert order.index(window.investigation_page.graph_view) < order.index(sheet)


def test_the_breadcrumb_comes_before_the_search_field(window: MainWindow) -> None:
    # GIVEN
    links = window.header_bar.breadcrumb.links

    # WHEN
    order = tab_order(window.header_bar.search_field)

    # THEN
    assert order[-len(links) :] == links


def test_the_order_holds_after_the_investigation_is_read_again(
    qtbot: QtBot, window: MainWindow
) -> None:
    # GIVEN
    page = window.investigation_page

    # WHEN
    window.refresh_overview()
    window.header_bar.breadcrumb.set_trail(("Enquêtes", INVESTIGATION_NAME))
    qtbot.waitUntil(window.header_bar.breadcrumb.links[-1].isVisible)

    # THEN
    assert page.queue_column.review_list.rows[0].isVisible()
    assert page.details_panel.entity_sheet.expand_button.isVisible()
    order = tab_order(window.header_bar.search_field)
    assert follows(order, page.queue_column.review_list, queue_widgets(window))
    assert follows(order, page.details_panel.entity_sheet, sheet_widgets(window))
    assert order[-1] is window.header_bar.breadcrumb.links[-1]
    assert reverse_tab_order(order[0]) == [order[0], *reversed(order[1:])]
