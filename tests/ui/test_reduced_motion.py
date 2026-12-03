from collections.abc import Iterator
from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from graph_scenario import plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.motion import REDUCED_MOTION_SETTING_KEY
from lacis.design.theme_controller import ThemeController
from lacis.review import RunningCollection
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.collection_progress import CollectionProgressPanel
from lacis.ui.main_window import MainWindow
from main_windows import WINDOW_SIZE, open_main_window
from sample_investigation import INVESTIGATION_NAME

EXPANSION = RunningCollection("company:100000001", "Extension de ACME PLOMBERIE")
MOVED_BY = QPointF(120, -80)


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))

    return library


@pytest.fixture(params=[False, True], ids=["animations", "reduced motion"])
def reduced(request: pytest.FixtureRequest) -> bool:
    return bool(request.param)


@pytest.fixture
def main_window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
    reduced: bool,
) -> Iterator[MainWindow]:
    main_window = open_main_window(qtbot, settings, theme_controller, library)
    main_window.resize(*WINDOW_SIZE)
    main_window.main_menu_bar.reduced_motion_action.setChecked(reduced)
    main_window.open_investigation(INVESTIGATION_NAME)
    qtbot.waitUntil(lambda: main_window.layout_job is None)
    yield main_window
    main_window.motion.stop()


def test_the_view_menu_reduces_motion_and_remembers_it(
    main_window: MainWindow, settings: QSettings, reduced: bool
) -> None:
    # WHEN
    action = main_window.main_menu_bar.reduced_motion_action

    # THEN
    assert action.isCheckable()
    assert action.isChecked() is reduced
    assert main_window.motion.reduced is reduced
    assert settings.value(REDUCED_MOTION_SETTING_KEY, False, type=bool) is reduced


def test_zooming_takes_effect_at_once(main_window: MainWindow) -> None:
    # GIVEN
    view = main_window.investigation_page.graph_view
    fitted = view.zoom

    # WHEN
    main_window.main_menu_bar.zoom_in_action.trigger()

    # THEN
    zoomed = view.zoom
    assert zoomed > fitted
    QApplication.processEvents()
    assert view.zoom == zoomed


def test_fitting_takes_effect_at_once(main_window: MainWindow) -> None:
    # GIVEN
    view = main_window.investigation_page.graph_view
    fitted = view.zoom
    main_window.main_menu_bar.zoom_in_action.trigger()

    # WHEN
    main_window.main_menu_bar.fit_action.trigger()

    # THEN
    assert view.zoom == pytest.approx(fitted)
    QApplication.processEvents()
    assert view.zoom == pytest.approx(fitted)


def test_a_new_layout_puts_the_entities_in_place_at_once(main_window: MainWindow) -> None:
    # GIVEN
    view = main_window.investigation_page.graph_view
    drawing = view.drawing
    moved = replace(
        drawing,
        nodes=tuple(
            replace(node, x=node.x + MOVED_BY.x(), y=node.y + MOVED_BY.y())
            for node in drawing.nodes
        ),
    )

    # WHEN
    view.show_drawing(moved)

    # THEN
    for node in moved.nodes:
        assert view.graph_scene.node_items[node.identifier].pos() == QPointF(node.x, node.y)


def test_the_progress_of_a_collection_stops_moving_with_reduced_motion(
    main_window: MainWindow, reduced: bool
) -> None:
    # GIVEN
    panel = main_window.investigation_page.graph_area.progress_panel

    # WHEN
    panel.show_collections((EXPANSION,))

    # THEN
    row = panel.rows[EXPANSION.identifier]
    assert row.bar.isVisible() is not reduced
    assert row.status_label.isVisible()


def test_the_progress_of_a_collection_follows_a_change_of_motion(
    main_window: MainWindow, reduced: bool
) -> None:
    # GIVEN
    panel = main_window.investigation_page.graph_area.progress_panel
    panel.show_collections((EXPANSION,))

    # WHEN
    main_window.main_menu_bar.reduced_motion_action.setChecked(not reduced)

    # THEN
    assert panel.rows[EXPANSION.identifier].bar.isVisible() is reduced


def test_new_rows_follow_the_motion_of_the_panel(qtbot: QtBot) -> None:
    # GIVEN
    panel = CollectionProgressPanel()
    qtbot.addWidget(panel)
    panel.reduce_motion(True)

    # WHEN
    panel.show_collections((EXPANSION,))
    panel.show()

    # THEN
    assert not panel.rows[EXPANSION.identifier].bar.isVisible()


def test_rows_move_again_once_motion_is_allowed(qtbot: QtBot) -> None:
    # GIVEN
    panel = CollectionProgressPanel()
    qtbot.addWidget(panel)
    panel.reduce_motion(True)
    panel.show_collections((EXPANSION,))
    panel.show()

    # WHEN
    panel.reduce_motion(False)

    # THEN
    assert panel.rows[EXPANSION.identifier].bar.isVisible()
