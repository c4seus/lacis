import shutil
from datetime import date

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.collectors.environment import demo_collection_environment
from lacis.design.theme_controller import ThemeController
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.notes import NoteStore
from lacis.ui.main_window import MainWindow
from main_windows import open_main_window
from sample_investigation import INVESTIGATION_NAME

ACME = "company:111111111"


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.mandate(
            builder.person("Jean", "DUPONT"),
            builder.company("ACME PLOMBERIE", date(2021, 3, 1), identifier=ACME),
        )

    return library


@pytest.fixture
def window(window: MainWindow) -> MainWindow:
    window.investigation_page.show_entity(ACME, "")

    return window


def stored_note(library: InvestigationLibrary) -> str | None:
    with library.open(INVESTIGATION_NAME) as opened:
        note = NoteStore(opened.connection).note(ACME)

    return None if note is None else note.text


def write(window: MainWindow, text: str) -> None:
    editor = window.investigation_page.details_panel.entity_sheet.note_editor
    assert editor is not None
    editor.editor.setPlainText(text)
    editor.flush()


def test_a_note_is_saved_without_an_explicit_action(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # WHEN
    write(window, "Gérant de paille ?")

    # THEN
    assert stored_note(library) == "Gérant de paille ?"
    editor = window.investigation_page.details_panel.entity_sheet.note_editor
    assert editor is not None
    assert editor.dates_label.text().startswith("Créée le ")


def test_a_note_survives_a_restart(
    qtbot: QtBot,
    window: MainWindow,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    write(window, "Gérant de paille ?")
    window.close()
    reopened = open_main_window(
        qtbot, settings, theme_controller, library, demo_collection_environment()
    )
    reopened.open_investigation(INVESTIGATION_NAME)

    # WHEN
    reopened.investigation_page.show_entity(ACME, "")

    # THEN
    editor = reopened.investigation_page.details_panel.entity_sheet.note_editor
    assert editor is not None
    assert editor.text() == "Gérant de paille ?"


@pytest.mark.parametrize("leave", ["show_home", "close"])
def test_leaving_the_investigation_saves_the_note_being_written(
    window: MainWindow, library: InvestigationLibrary, leave: str
) -> None:
    # GIVEN
    editor = window.investigation_page.details_panel.entity_sheet.note_editor
    assert editor is not None
    editor.editor.setPlainText("Pas encore enregistré.")

    # WHEN
    getattr(window, leave)()

    # THEN
    assert stored_note(library) == "Pas encore enregistré."


def test_writing_a_note_reads_the_investigation_again(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    calls = counted_readings(window, monkeypatch)

    # WHEN
    write(window, "Gérant de paille ?")

    # THEN
    qtbot.waitUntil(lambda: len(calls) == 1)


def counted_readings(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list[None]:
    calls: list[None] = []
    monkeypatch.setattr(window, "refresh_overview", lambda: calls.append(None))

    return calls


def test_changing_a_written_note_does_not_read_the_investigation_again(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    calls = counted_readings(window, monkeypatch)
    write(window, "Gérant de paille ?")
    qtbot.waitUntil(lambda: len(calls) == 1)

    # WHEN
    write(window, "Gérant de paille.")
    qtbot.wait(20)

    # THEN
    assert len(calls) == 1


def test_erasing_a_note_reads_the_investigation_again(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    calls = counted_readings(window, monkeypatch)
    write(window, "Gérant de paille ?")
    qtbot.waitUntil(lambda: len(calls) == 1)

    # WHEN
    write(window, "")

    # THEN
    qtbot.waitUntil(lambda: len(calls) == 2)


def test_a_note_that_cannot_be_saved_is_reported(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    shutil.rmtree(library.directory_of(INVESTIGATION_NAME))

    # WHEN
    write(window, "Perdu ?")

    # THEN
    assert window.notification_area.notifications[-1].message


def test_no_note_is_saved_outside_an_investigation(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    window.show_home()

    # WHEN
    window.save_note(ACME, "Hors enquête.")

    # THEN
    assert stored_note(library) is None
