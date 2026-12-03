from PySide6.QtCore import QPoint, QSettings, QSize, Qt
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from lacis.collectors.environment import demo_collection_environment
from lacis.design.theme_controller import ThemeController
from lacis.ui.main_window import (
    DEFAULT_SIZE,
    GEOMETRY_SETTING_KEY,
    MINIMUM_SIZE,
    MainWindow,
)
from main_windows import open_main_window


def test_the_main_window_is_titled_lacis(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert main_window.windowTitle() == "Lacis"


def test_the_main_window_of_the_demo_says_so_in_its_title(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = MainWindow(settings, theme_controller, demo_collection_environment())
    qtbot.addWidget(main_window)

    # THEN
    assert main_window.windowTitle() == "Lacis — démonstration"


def test_the_main_window_opens_at_its_default_size_the_first_time(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert main_window.size() == DEFAULT_SIZE


def test_the_main_window_cannot_be_smaller_than_1024_by_640(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    main_window.resize(800, 480)

    # THEN
    assert main_window.minimumSize() == MINIMUM_SIZE
    assert main_window.width() >= MINIMUM_SIZE.width()
    assert main_window.height() >= MINIMUM_SIZE.height()


def test_the_main_window_reopens_with_its_last_size_and_position(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    first_window = open_main_window(qtbot, settings, theme_controller)
    first_window.resize(QSize(1200, 700))
    first_window.move(QPoint(40, 60))
    expected_size = first_window.size()
    expected_position = first_window.pos()
    first_window.close()

    # WHEN
    second_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert second_window.size() == expected_size
    assert second_window.pos() == expected_position


def test_the_main_window_reopens_maximised_when_it_was_closed_maximised(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    first_window = open_main_window(qtbot, settings, theme_controller)
    first_window.showMaximized()
    qtbot.waitUntil(first_window.isMaximized)
    first_window.close()

    # WHEN
    second_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert second_window.windowState() & Qt.WindowState.WindowMaximized


def test_the_main_window_ignores_an_unreadable_saved_geometry(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    settings.setValue(GEOMETRY_SETTING_KEY, "not a geometry")

    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert main_window.size() == DEFAULT_SIZE


def test_the_main_window_shows_the_header_bar_at_the_top(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert main_window.header_bar.isVisible()
    assert main_window.header_bar.geometry().top() == 0
    assert main_window.header_bar.width() == main_window.width()


def test_no_header_button_has_the_focus_when_the_window_opens(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    main_window.activateWindow()

    # THEN
    qtbot.waitUntil(main_window.isActiveWindow)
    assert QApplication.focusWidget() is main_window.content_area
