import errno
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QWidget
from pytestqt.qtbot import QtBot

from lacis.storage.errors import (
    InvalidInvestigationQuestionError,
    InvestigationAlreadyExistsError,
)
from lacis.storage.investigations import (
    DATABASE_FILE_NAME,
    MAXIMUM_QUESTION_LENGTH,
    InvestigationLibrary,
)
from lacis.storage.names import INVALID_CHARACTERS_MESSAGE
from lacis.ui import investigation_form
from lacis.ui.investigation_form import (
    EditInvestigationDialog,
    NewInvestigationPanel,
    ValidatedField,
    writing_failure_message,
)
from sample_investigation import QUESTION

EMPTY_NAME = "Le nom de l'enquête est obligatoire."
TAKEN_NAME = "Une enquête nommée «\u00a0fournisseur-acme\u00a0» existe déjà."
TOO_LONG_QUESTION = (
    f"La question de départ ne doit pas dépasser {MAXIMUM_QUESTION_LENGTH} caractères."
)


@pytest.fixture
def library(tmp_path: Path) -> InvestigationLibrary:
    library = InvestigationLibrary(tmp_path / "investigations")
    library.create("fournisseur-acme", "Ce fournisseur est-il fiable avant de signer ?")

    return library


@pytest.fixture
def announcements(monkeypatch: pytest.MonkeyPatch) -> list[tuple[QWidget, str]]:
    announced: list[tuple[QWidget, str]] = []
    monkeypatch.setattr(
        investigation_form,
        "announce",
        lambda widget, message: announced.append((widget, message)),
    )

    return announced


def open_panel(qtbot: QtBot, library: InvestigationLibrary) -> NewInvestigationPanel:
    panel = NewInvestigationPanel(library)
    qtbot.addWidget(panel)
    panel.start()
    panel.activateWindow()
    qtbot.waitUntil(panel.isActiveWindow)

    return panel


def type_into(field: ValidatedField, text: str) -> None:
    field.input.clear()
    QTest.keyClicks(field.input, text)


def test_a_field_shows_its_label_and_hint(qtbot: QtBot) -> None:
    # GIVEN
    field = ValidatedField("Nom", "Minuscules sans accent, chiffres et tirets")
    qtbot.addWidget(field)

    # WHEN
    field.show()

    # THEN
    assert field.label.text() == "Nom"
    assert field.label.buddy() is field.input
    assert field.input.accessibleName() == "Nom"
    assert field.input.accessibleDescription() == "Minuscules sans accent, chiffres et tirets"
    assert field.hint_label.isVisible()
    assert not field.problem_label.isVisible()


def test_a_problem_replaces_the_hint_next_to_the_field_and_is_announced(
    qtbot: QtBot, announcements: list[tuple[QWidget, str]]
) -> None:
    # GIVEN
    field = ValidatedField("Nom", "Minuscules sans accent, chiffres et tirets")
    qtbot.addWidget(field)
    field.show()

    # WHEN
    field.show_problem(EMPTY_NAME)

    # THEN
    assert field.problem_label.isVisible()
    assert field.problem_label.text() == EMPTY_NAME
    assert not field.hint_label.isVisible()
    assert field.input.property("problem") is True
    assert field.input.accessibleDescription() == EMPTY_NAME
    assert announcements == [(field.input, EMPTY_NAME)]


def test_a_problem_is_announced_once_until_it_changes(
    qtbot: QtBot, announcements: list[tuple[QWidget, str]]
) -> None:
    # GIVEN
    field = ValidatedField("Nom", "Minuscules sans accent, chiffres et tirets")
    qtbot.addWidget(field)
    field.show_problem(EMPTY_NAME)

    # WHEN
    field.show_problem(EMPTY_NAME)

    # THEN
    assert announcements == [(field.input, EMPTY_NAME)]


def test_a_solved_problem_gives_the_hint_back(qtbot: QtBot) -> None:
    # GIVEN
    field = ValidatedField("Nom", "Minuscules sans accent, chiffres et tirets")
    qtbot.addWidget(field)
    field.show_problem(EMPTY_NAME)

    # WHEN
    field.show_problem("")

    # THEN
    assert field.input.property("problem") is False
    assert field.input.accessibleDescription() == "Minuscules sans accent, chiffres et tirets"


def test_the_panel_starts_empty_with_the_focus_on_the_name(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # WHEN
    panel = open_panel(qtbot, library)

    # THEN
    fields = panel.fields
    assert panel.isVisible()
    assert fields.name() == ""
    assert fields.question() == ""
    assert fields.name_field.input.hasFocus()
    assert fields.question_field.hint_label.text() == "Ce à quoi l'enquête doit répondre"
    assert panel.create_button.text() == "Créer"
    assert panel.cancel_button.text() == "Annuler"


@pytest.mark.parametrize(
    ("name", "problem"),
    [("Faux", INVALID_CHARACTERS_MESSAGE), ("fournisseur-acme", TAKEN_NAME)],
)
def test_the_name_is_validated_as_the_user_types(
    qtbot: QtBot,
    library: InvestigationLibrary,
    announcements: list[tuple[QWidget, str]],
    name: str,
    problem: str,
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)

    # WHEN
    type_into(panel.fields.name_field, name)

    # THEN
    assert panel.fields.name_field.problem == problem
    assert announcements[-1] == (panel.fields.name_field.input, problem)


def test_a_valid_name_clears_the_problem(qtbot: QtBot, library: InvestigationLibrary) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    type_into(panel.fields.name_field, "fournisseur-acme")

    # WHEN
    type_into(panel.fields.name_field, "faux-plombiers-31")

    # THEN
    assert panel.fields.name_field.problem == ""


def test_emptying_the_name_shows_that_it_is_required(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    name_field = panel.fields.name_field
    QTest.keyClicks(name_field.input, "a")

    # WHEN
    QTest.keyClick(name_field.input, Qt.Key.Key_Backspace)

    # THEN
    assert name_field.problem == EMPTY_NAME


def test_a_question_too_long_is_shown_as_the_user_types(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    question_field = panel.fields.question_field
    question_field.input.setText("?" * MAXIMUM_QUESTION_LENGTH)

    # WHEN
    QTest.keyClicks(question_field.input, "?")

    # THEN
    assert question_field.problem == TOO_LONG_QUESTION


def test_a_question_shortened_enough_clears_the_problem(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    question_field = panel.fields.question_field
    question_field.input.setText("?" * MAXIMUM_QUESTION_LENGTH)
    QTest.keyClicks(question_field.input, "?")

    # WHEN
    QTest.keyClick(question_field.input, Qt.Key.Key_Backspace)

    # THEN
    assert question_field.problem == ""


def test_creating_a_valid_investigation_closes_the_panel(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    type_into(panel.fields.name_field, "faux-plombiers-31")
    panel.fields.question_field.input.setText(QUESTION)

    # WHEN
    with qtbot.waitSignal(panel.created) as created:
        panel.create_button.click()

    # THEN
    assert created.args == ["faux-plombiers-31"]
    assert not panel.isVisible()

    with library.open("faux-plombiers-31") as opened:
        assert opened.investigation.question == QUESTION


def test_enter_in_a_field_creates_the_investigation(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    type_into(panel.fields.name_field, "faux-plombiers-31")

    # WHEN
    with qtbot.waitSignal(panel.created):
        QTest.keyClick(panel.fields.name_field.input, Qt.Key.Key_Return)

    # THEN
    assert "faux-plombiers-31" in library.names()


def test_an_invalid_form_creates_nothing_and_focuses_the_first_problem(
    qtbot: QtBot, library: InvestigationLibrary, announcements: list[tuple[QWidget, str]]
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    fields = panel.fields
    fields.question_field.input.setText("?" * (MAXIMUM_QUESTION_LENGTH + 1))
    fields.question_field.input.setFocus()

    # WHEN
    panel.create_button.click()

    # THEN
    assert library.names() == ["fournisseur-acme"]
    assert panel.isVisible()
    assert fields.name_field.problem == EMPTY_NAME
    assert fields.question_field.problem == TOO_LONG_QUESTION
    assert fields.name_field.input.hasFocus()
    assert announcements == [(fields.name_field.input, EMPTY_NAME)]


def test_a_question_problem_alone_focuses_the_question(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    fields = panel.fields
    fields.name_field.input.setText("faux-plombiers-31")
    fields.question_field.input.setText("?" * (MAXIMUM_QUESTION_LENGTH + 1))

    # WHEN
    panel.create_button.click()

    # THEN
    assert fields.question_field.input.hasFocus()
    assert library.names() == ["fournisseur-acme"]


def test_a_name_taken_meanwhile_is_shown_next_to_the_name(
    qtbot: QtBot,
    library: InvestigationLibrary,
    monkeypatch: pytest.MonkeyPatch,
    announcements: list[tuple[QWidget, str]],
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    fields = panel.fields
    fields.name_field.input.setText("faux-plombiers-31")

    def taken_meanwhile(name: str, question: str) -> None:
        raise InvestigationAlreadyExistsError(name)

    monkeypatch.setattr(library, "create", taken_meanwhile)

    # WHEN
    panel.create_button.click()

    # THEN
    expected = "Une enquête nommée «\u00a0faux-plombiers-31\u00a0» existe déjà."
    assert fields.name_field.problem == expected
    assert announcements == [(fields.name_field.input, expected)]
    assert panel.isVisible()


def test_a_question_refused_by_the_storage_is_shown_next_to_the_question(
    qtbot: QtBot, library: InvestigationLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    fields = panel.fields
    fields.name_field.input.setText("faux-plombiers-31")

    def refused(name: str, question: str) -> None:
        raise InvalidInvestigationQuestionError(TOO_LONG_QUESTION)

    monkeypatch.setattr(library, "create", refused)

    # WHEN
    panel.create_button.click()

    # THEN
    assert fields.question_field.problem == TOO_LONG_QUESTION
    assert fields.question_field.input.hasFocus()


def test_a_folder_that_cannot_be_written_is_reported(
    qtbot: QtBot, library: InvestigationLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    warnings: list[tuple[str, str]] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text: warnings.append((title, text))
    )
    panel = open_panel(qtbot, library)
    panel.fields.name_field.input.setText("faux-plombiers-31")

    def unwritable(name: str, question: str) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(library, "create", unwritable)

    # WHEN
    panel.create_button.click()

    # THEN
    assert warnings == [
        (
            "Impossible de créer l'enquête",
            "Lacis n'a pas pu écrire dans le dossier des enquêtes (Permission denied).",
        )
    ]
    assert panel.isVisible()


def test_a_writing_failure_without_reason_shows_the_error() -> None:
    # WHEN
    message = writing_failure_message(OSError("disque plein"))

    # THEN
    assert message == "Lacis n'a pas pu écrire dans le dossier des enquêtes (disque plein)."


def test_cancelling_hides_the_panel_and_creates_nothing(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    type_into(panel.fields.name_field, "faux-plombiers-31")

    # WHEN
    with qtbot.waitSignal(panel.cancelled):
        panel.cancel_button.click()

    # THEN
    assert not panel.isVisible()
    assert library.names() == ["fournisseur-acme"]


def test_escape_cancels_the_creation(qtbot: QtBot, library: InvestigationLibrary) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)

    # WHEN
    with qtbot.waitSignal(panel.cancelled):
        QTest.keyClick(panel.fields.question_field.input, Qt.Key.Key_Escape)

    # THEN
    assert not panel.isVisible()


def test_other_keys_do_not_cancel_the_creation(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)

    # WHEN
    QTest.keyClick(panel, Qt.Key.Key_A)

    # THEN
    assert panel.isVisible()


def test_starting_again_clears_the_previous_attempt(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    panel = open_panel(qtbot, library)
    type_into(panel.fields.name_field, "Faux")
    panel.cancel_button.click()

    # WHEN
    panel.start()

    # THEN
    assert panel.fields.name() == ""
    assert panel.fields.name_field.problem == ""


ACME_QUESTION = "Ce fournisseur est-il fiable avant de signer ?"


def open_edit_dialog(qtbot: QtBot, library: InvestigationLibrary) -> EditInvestigationDialog:
    dialog = EditInvestigationDialog(library, "fournisseur-acme", ACME_QUESTION)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.activateWindow()
    qtbot.waitUntil(dialog.isActiveWindow)

    return dialog


def capture_warnings(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    warnings: list[tuple[str, str]] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text: warnings.append((title, text))
    )

    return warnings


def test_the_edit_dialog_shows_the_current_name_and_question(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # WHEN
    dialog = open_edit_dialog(qtbot, library)

    # THEN
    assert dialog.windowTitle() == "Modifier l'enquête"
    assert dialog.fields.name() == "fournisseur-acme"
    assert dialog.fields.question() == ACME_QUESTION
    assert dialog.fields.name_field.input.hasFocus()
    assert dialog.save_button.text() == "Enregistrer"
    assert dialog.save_button.isDefault()


def test_keeping_the_current_name_is_not_a_problem(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    QTest.keyClick(dialog.fields.name_field.input, Qt.Key.Key_End)
    QTest.keyClicks(dialog.fields.name_field.input, "x")

    # WHEN
    QTest.keyClick(dialog.fields.name_field.input, Qt.Key.Key_Backspace)

    # THEN
    assert dialog.fields.name_field.problem == ""


def test_saving_renames_the_investigation_and_changes_its_question(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    dialog.fields.fill("fournisseur-acme-2026", QUESTION)

    # WHEN
    with qtbot.waitSignal(dialog.saved) as saved:
        dialog.save_button.click()

    # THEN
    assert saved.args == ["fournisseur-acme-2026"]
    assert dialog.result() == EditInvestigationDialog.DialogCode.Accepted
    assert library.names() == ["fournisseur-acme-2026"]

    with library.open("fournisseur-acme-2026") as opened:
        assert opened.investigation.question == QUESTION


def test_saving_only_the_question_keeps_the_name(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    dialog.fields.question_field.input.setText(QUESTION)

    # WHEN
    with qtbot.waitSignal(dialog.saved):
        QTest.keyClick(dialog.fields.question_field.input, Qt.Key.Key_Return)

    # THEN
    assert library.names() == ["fournisseur-acme"]

    with library.open("fournisseur-acme") as opened:
        assert opened.investigation.question == QUESTION


def test_saving_without_change_writes_nothing(
    qtbot: QtBot, library: InvestigationLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    database = library.directory_of("fournisseur-acme") / DATABASE_FILE_NAME
    modified_at = database.stat().st_mtime_ns

    # WHEN
    with qtbot.waitSignal(dialog.saved):
        dialog.save_button.click()

    # THEN
    assert database.stat().st_mtime_ns == modified_at


def test_a_name_taken_by_another_investigation_is_shown_and_nothing_changes(
    qtbot: QtBot, library: InvestigationLibrary, announcements: list[tuple[QWidget, str]]
) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)
    dialog = open_edit_dialog(qtbot, library)
    dialog.fields.fill("faux-plombiers-31", "Une autre question ?")

    # WHEN
    dialog.save_button.click()

    # THEN
    expected = "Une enquête nommée «\u00a0faux-plombiers-31\u00a0» existe déjà."
    assert dialog.fields.name_field.problem == expected
    assert announcements == [(dialog.fields.name_field.input, expected)]
    assert dialog.isVisible()

    with library.open("fournisseur-acme") as opened:
        assert opened.investigation.question == ACME_QUESTION


def test_an_investigation_removed_meanwhile_is_reported_next_to_the_name(
    qtbot: QtBot, library: InvestigationLibrary
) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    library.rename("fournisseur-acme", "ailleurs")
    dialog.fields.question_field.input.setText(QUESTION)

    # WHEN
    dialog.save_button.click()

    # THEN
    assert (
        dialog.fields.name_field.problem
        == "L'enquête «\u00a0fournisseur-acme\u00a0» est introuvable."
    )


def test_an_unreadable_database_is_reported_while_editing(
    qtbot: QtBot, library: InvestigationLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    warnings = capture_warnings(monkeypatch)
    dialog = open_edit_dialog(qtbot, library)
    (library.directory_of("fournisseur-acme") / DATABASE_FILE_NAME).write_bytes(b"pas SQLite")
    dialog.fields.question_field.input.setText(QUESTION)

    # WHEN
    dialog.save_button.click()

    # THEN
    assert warnings == [
        ("Impossible de modifier l'enquête", "La base de données de cette enquête est illisible.")
    ]
    assert dialog.isVisible()


def test_a_folder_that_cannot_be_renamed_is_reported(
    qtbot: QtBot, library: InvestigationLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    warnings = capture_warnings(monkeypatch)
    dialog = open_edit_dialog(qtbot, library)

    def locked(name: str, new_name: str) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(library, "rename", locked)
    dialog.fields.name_field.input.setText("fournisseur-acme-2026")

    # WHEN
    dialog.save_button.click()

    # THEN
    assert warnings == [
        (
            "Impossible de modifier l'enquête",
            "Lacis n'a pas pu écrire dans le dossier des enquêtes (Permission denied).",
        )
    ]


def test_an_invalid_edit_is_not_saved(qtbot: QtBot, library: InvestigationLibrary) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    dialog.fields.fill("", ACME_QUESTION)

    # WHEN
    dialog.save_button.click()

    # THEN
    assert dialog.fields.name_field.problem == "Le nom de l'enquête est obligatoire."
    assert library.names() == ["fournisseur-acme"]


def test_cancelling_the_edit_changes_nothing(qtbot: QtBot, library: InvestigationLibrary) -> None:
    # GIVEN
    dialog = open_edit_dialog(qtbot, library)
    dialog.fields.fill("fournisseur-acme-2026", QUESTION)

    # WHEN
    dialog.cancel_button.click()

    # THEN
    assert dialog.result() == EditInvestigationDialog.DialogCode.Rejected
    assert library.names() == ["fournisseur-acme"]
