import logging
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from lacis.collectors.environment import demo_collection_environment
from lacis.design.fonts import load_bundled_fonts
from lacis.design.icons import IconFactory
from lacis.design.theme_controller import ThemeController
from lacis.diagnostics import LOG_DIRECTORY_VARIABLE, LOGGER_NAME
from lacis.storage import investigations
from lacis.storage.collection_log import CollectionLog
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.locations import CONFIGURATION_DIRECTORY_VARIABLE, DATA_DIRECTORY_VARIABLE
from lacis.storage.responses import ResponseStore
from lacis.ui.accessibility import AccessibleInterfaces
from lacis.ui.main_window import MainWindow
from main_windows import WINDOW_SIZE, open_main_window
from sample_investigation import INVESTIGATION_NAME, QUESTION
from theme_cleanup import stop_following_the_system

OFFSCREEN_SCREEN_CONFIGURATION = Path(__file__).with_name("offscreen-screen.json")


def offscreen_platform_with_full_hd_screen() -> str:
    relative_configuration = Path(os.path.relpath(OFFSCREEN_SCREEN_CONFIGURATION))

    return f"offscreen:configfile={relative_configuration.as_posix()}"


@pytest.fixture(scope="session")
def qapp_args() -> list[str]:
    return ["lacis-tests", "-platform", offscreen_platform_with_full_hd_screen()]


@pytest.fixture(scope="session", autouse=True)
def accessible_interfaces() -> None:
    AccessibleInterfaces.install()


@pytest.fixture(scope="session", autouse=True)
def bundled_fonts(qapp: QApplication) -> None:
    load_bundled_fonts()


@pytest.fixture(autouse=True)
def deferred_deletions_flushed() -> Iterator[None]:
    yield

    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def investigations_without_disk_flushes(monkeypatch: pytest.MonkeyPatch) -> None:
    connect = investigations.connect

    def connect_without_disk_flushes(database_path: Path) -> sqlite3.Connection:
        connection = connect(database_path)

        try:
            connection.autocommit = True
            connection.execute("PRAGMA synchronous = OFF")
            connection.execute("PRAGMA journal_mode = MEMORY")
            connection.autocommit = False
        except sqlite3.DatabaseError:
            connection.close()
            raise

        return connection

    monkeypatch.setattr(investigations, "connect", connect_without_disk_flushes)


@pytest.fixture(autouse=True)
def isolated_log_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    log_directory = tmp_path / "logs"
    monkeypatch.setenv(LOG_DIRECTORY_VARIABLE, str(log_directory))
    yield log_directory
    lacis_logger = logging.getLogger(LOGGER_NAME)

    for handler in list(lacis_logger.handlers):
        lacis_logger.removeHandler(handler)
        handler.close()


@pytest.fixture(autouse=True)
def isolated_data_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_directory = tmp_path / "data"
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(data_directory))

    return data_directory


@pytest.fixture(autouse=True)
def isolated_configuration_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    configuration_directory = tmp_path / "configuration"
    monkeypatch.setenv(CONFIGURATION_DIRECTORY_VARIABLE, str(configuration_directory))

    return configuration_directory


@pytest.fixture(autouse=True)
def isolated_user_settings(tmp_path: Path) -> Path:
    settings_directory = tmp_path / "settings"
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(settings_directory)
    )

    return settings_directory


@pytest.fixture
def settings(isolated_user_settings: Path) -> QSettings:
    return QSettings(
        str(isolated_user_settings / "Lacis" / "Lacis.ini"), QSettings.Format.IniFormat
    )


@pytest.fixture
def theme_controller(qapp: QApplication, settings: QSettings) -> Iterator[ThemeController]:
    font = qapp.font()
    controller = ThemeController(qapp, settings)
    yield controller
    stop_following_the_system(controller)
    qapp.styleHints().setColorScheme(Qt.ColorScheme.Unknown)
    qapp.setStyleSheet("")
    qapp.setFont(font)


@pytest.fixture
def icon_factory(theme_controller: ThemeController) -> IconFactory:
    return IconFactory(lambda: theme_controller.current_theme.colours)


@pytest.fixture
def library(tmp_path: Path) -> InvestigationLibrary:
    library = InvestigationLibrary(tmp_path / "investigations")
    library.create(INVESTIGATION_NAME, QUESTION)

    return library


@pytest.fixture
def investigation_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    library = InvestigationLibrary(tmp_path)
    library.create(INVESTIGATION_NAME, "")

    with library.open(INVESTIGATION_NAME) as opened:
        yield opened.connection


@pytest.fixture
def response_store(investigation_connection: sqlite3.Connection) -> ResponseStore:
    return ResponseStore(investigation_connection)


@pytest.fixture
def collection_log(investigation_connection: sqlite3.Connection) -> CollectionLog:
    return CollectionLog(investigation_connection)


@pytest.fixture
def window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> MainWindow:
    window = open_main_window(
        qtbot, settings, theme_controller, library, demo_collection_environment()
    )
    window.resize(*WINDOW_SIZE)
    window.open_investigation(INVESTIGATION_NAME)
    qtbot.waitUntil(lambda: window.layout_job is None)

    return window
