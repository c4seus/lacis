from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot

from accessibility_checks import interactive_widgets_without_accessible_name, tab_order
from lacis.design.theme_controller import ThemeController
from main_windows import open_main_window


def test_every_interactive_widget_of_the_main_window_has_a_name(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert interactive_widgets_without_accessible_name(main_window) == []


def test_an_unnamed_button_added_to_the_main_window_is_caught(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)
    unnamed_button = QToolButton()
    main_window.home_screen.content_layout.addWidget(unnamed_button)

    # WHEN
    unnamed_button.show()

    # THEN
    assert interactive_widgets_without_accessible_name(main_window) == [unnamed_button]


def test_tab_goes_through_the_header_bar_in_visual_order(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)
    header_bar = main_window.header_bar

    # WHEN
    header_bar.set_search_enabled(True)

    # THEN
    assert tab_order(main_window) == [
        header_bar.search_field,
        header_bar.search_button,
        header_bar.help_button,
        header_bar.theme_button,
        main_window.home_screen.new_investigation_button,
        main_window.home_screen.create_first_button,
    ]


def test_tab_skips_the_inactive_search(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    header_bar = main_window.header_bar
    assert tab_order(main_window) == [
        header_bar.help_button,
        header_bar.theme_button,
        main_window.home_screen.new_investigation_button,
        main_window.home_screen.create_first_button,
    ]
