from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QPushButton
from pytestqt.qtbot import QtBot

from lacis.collectors.environment import REAL_COLLECTION_ENVIRONMENT, CollectionEnvironment
from lacis.design.theme_controller import ThemeController
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.main_window import MainWindow
from lacis.ui.review_queue import SHOW_EVERYTHING_TEXT

WINDOW_SIZE = (1440, 900)


def open_main_window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary | None = None,
    environment: CollectionEnvironment = REAL_COLLECTION_ENVIRONMENT,
) -> MainWindow:
    main_window = MainWindow(settings, theme_controller, environment, library)
    qtbot.addWidget(main_window)
    main_window.show()
    main_window.activateWindow()
    qtbot.waitUntil(main_window.isActiveWindow)

    return main_window


def clear_filter_button(window: MainWindow) -> QPushButton | None:
    content = window.investigation_page.queue_column.review_list.content

    return next(
        (
            button
            for button in content.findChildren(QPushButton)
            if button.text() == SHOW_EVERYTHING_TEXT
        ),
        None,
    )
