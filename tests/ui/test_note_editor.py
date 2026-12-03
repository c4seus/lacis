from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from lacis.storage.notes import EntityNote
from lacis.ui.note_editor import (
    EMPTY_PREVIEW_TEXT,
    NO_NOTE_TEXT,
    SAVE_DELAY_MILLISECONDS,
    NoteEditor,
    written_dates,
)

CREATED = datetime(2026, 11, 18, 9, 30, tzinfo=UTC)
CHANGED = datetime(2026, 11, 19, 14, 5, tzinfo=UTC)
NOTE = EntityNote("Même gérant que **DUPONT SERVICES**.", CREATED, CHANGED)
ACME = "company:111111111"


@pytest.fixture
def editor(qtbot: QtBot) -> NoteEditor:
    editor = NoteEditor(ACME, "ACME PLOMBERIE", NOTE)
    qtbot.addWidget(editor)
    editor.show()

    return editor


def test_the_editor_shows_the_note_and_its_dates(editor: NoteEditor) -> None:
    # WHEN
    text = editor.text()

    # THEN
    assert text == NOTE.text
    assert editor.editor.accessibleName() == "Note sur ACME PLOMBERIE"
    assert editor.editor.tabChangesFocus()
    assert editor.dates_label.text().startswith("Créée le ")
    assert " · modifiée le " in editor.dates_label.text()
    assert editor.mode_button.text() == "Aperçu"


def test_dates_say_when_there_is_no_note() -> None:
    # WHEN
    dates = written_dates(None)

    # THEN
    assert dates == NO_NOTE_TEXT


def test_dates_of_a_note_never_changed_give_only_its_creation() -> None:
    # WHEN
    dates = written_dates(EntityNote("Note.", CREATED, CREATED))

    # THEN
    assert " · " not in dates


def test_a_change_waits_for_a_pause(editor: NoteEditor) -> None:
    # WHEN
    editor.editor.setPlainText("Gérant de paille ?")

    # THEN
    assert editor.timer.isActive()


def test_a_change_is_saved_after_a_pause(qtbot: QtBot, editor: NoteEditor) -> None:
    # WHEN
    with qtbot.waitSignal(editor.edited, timeout=SAVE_DELAY_MILLISECONDS * 5) as edited:
        editor.editor.setPlainText("Gérant de paille ?")

    # THEN
    assert edited.args == [ACME, "Gérant de paille ?"]


def test_a_saved_change_is_not_saved_again(qtbot: QtBot, editor: NoteEditor) -> None:
    # GIVEN
    with qtbot.waitSignal(editor.edited, timeout=SAVE_DELAY_MILLISECONDS * 5):
        editor.editor.setPlainText("Gérant de paille ?")
    saved: list[tuple[str, str]] = []
    editor.edited.connect(lambda identifier, text: saved.append((identifier, text)))

    # WHEN
    editor.flush()

    # THEN
    assert saved == []


def test_leaving_the_editor_saves_at_once(qtbot: QtBot) -> None:
    # GIVEN
    root = QWidget()
    qtbot.addWidget(root)
    layout = QVBoxLayout(root)
    editor = NoteEditor(ACME, "ACME PLOMBERIE", None, root)
    other = QLineEdit(root)
    layout.addWidget(editor)
    layout.addWidget(other)
    root.show()
    root.activateWindow()
    editor.editor.setFocus()
    qtbot.waitUntil(editor.editor.hasFocus)
    editor.editor.insertPlainText("À vérifier.")

    # WHEN
    with qtbot.waitSignal(editor.edited, timeout=100) as edited:
        other.setFocus()

    # THEN
    assert edited.args == [ACME, "À vérifier."]
    assert not editor.timer.isActive()


def test_kept_text_is_not_saved_again(qtbot: QtBot, editor: NoteEditor) -> None:
    # WHEN
    with qtbot.assertNotEmitted(editor.edited):
        editor.keep_text("Texte en cours.")
        editor.flush()

    # THEN
    assert editor.text() == "Texte en cours."
    assert not editor.timer.isActive()


def test_the_preview_shows_the_note_as_markdown(qtbot: QtBot, editor: NoteEditor) -> None:
    # GIVEN
    editor.editor.setPlainText("Voir **ACME**.")

    # WHEN
    with qtbot.waitSignal(editor.edited) as edited:
        editor.mode_button.click()

    # THEN
    assert edited.args == [ACME, "Voir **ACME**."]
    assert editor.preview.isVisible()
    assert not editor.editor.isVisible()
    assert editor.preview.text() == "Voir **ACME**."
    assert editor.mode_button.text() == "Modifier"


def test_the_preview_goes_back_to_the_editor(editor: NoteEditor) -> None:
    # GIVEN
    editor.mode_button.click()

    # WHEN
    editor.mode_button.click()

    # THEN
    assert editor.editor.isVisible()
    assert not editor.preview.isVisible()
    assert editor.mode_button.text() == "Aperçu"


def test_the_preview_of_an_empty_note_says_so(editor: NoteEditor) -> None:
    # GIVEN
    editor.editor.clear()

    # WHEN
    editor.mode_button.click()

    # THEN
    assert editor.preview.text() == EMPTY_PREVIEW_TEXT


def test_saved_dates_are_shown(editor: NoteEditor) -> None:
    # WHEN
    editor.show_saved(None)

    # THEN
    assert editor.dates_label.text() == NO_NOTE_TEXT
