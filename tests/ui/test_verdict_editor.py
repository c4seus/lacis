from datetime import UTC, datetime

import pytest
from pytestqt.qtbot import QtBot

from lacis.storage.verdicts import EntityVerdict, Verdict
from lacis.ui.verdict_editor import NO_VERDICT_TEXT, UNDECIDED_TEXT, VerdictEditor

ACME = "company:111111111"
DECIDED = datetime(2026, 11, 19, 9, 30, tzinfo=UTC)


@pytest.fixture
def editor(qtbot: QtBot) -> VerdictEditor:
    editor = VerdictEditor(ACME, "ACME PLOMBERIE", None)
    qtbot.addWidget(editor)
    editor.show()

    return editor


def test_an_entity_without_verdict_offers_every_verdict(editor: VerdictEditor) -> None:
    # WHEN
    choices = [editor.choice.itemText(index) for index in range(editor.choice.count())]

    # THEN
    assert choices == [NO_VERDICT_TEXT, "À vérifier", "Suspect", "Écarté", "Confirmé"]
    assert editor.chosen() is None
    assert not editor.reason.isEnabled()
    assert editor.decided_label.text() == UNDECIDED_TEXT
    assert editor.choice.accessibleName() == "Verdict sur ACME PLOMBERIE"
    assert editor.reason.accessibleName() == "Raison du verdict sur ACME PLOMBERIE"


@pytest.mark.parametrize("verdict", list(Verdict))
def test_choosing_a_verdict_saves_it(
    qtbot: QtBot, editor: VerdictEditor, verdict: Verdict
) -> None:
    # WHEN
    with qtbot.waitSignal(editor.changed) as changed:
        editor.choice.setCurrentIndex(editor.choice.findData(verdict.value))

    # THEN
    assert changed.args == [ACME, verdict, ""]
    assert editor.reason.isEnabled()


def open_editor(qtbot: QtBot, verdict: EntityVerdict | None) -> VerdictEditor:
    editor = VerdictEditor(ACME, "ACME PLOMBERIE", verdict)
    qtbot.addWidget(editor)

    return editor


def recorded_changes(editor: VerdictEditor) -> list[tuple[str, object, str]]:
    changes: list[tuple[str, object, str]] = []
    editor.changed.connect(
        lambda identifier, verdict, reason: changes.append((identifier, verdict, reason))
    )

    return changes


def test_the_editor_tells_when_the_verdict_was_decided(qtbot: QtBot) -> None:
    # WHEN
    editor = open_editor(qtbot, EntityVerdict(Verdict.SUSPECT, "", DECIDED))

    # THEN
    assert editor.decided_label.text().startswith("Décidé le ")


def test_a_reason_is_saved_when_the_field_is_left(qtbot: QtBot) -> None:
    # GIVEN
    editor = open_editor(qtbot, EntityVerdict(Verdict.SUSPECT, "", DECIDED))
    editor.reason.setText("  Même gérant. ")

    # WHEN
    with qtbot.waitSignal(editor.changed) as changed:
        editor.reason.editingFinished.emit()

    # THEN
    assert changed.args == [ACME, Verdict.SUSPECT, "Même gérant."]


@pytest.mark.parametrize(
    "verdict",
    [EntityVerdict(Verdict.CONFIRMED, "Vu au greffe.", DECIDED), None],
    ids=["unchanged verdict", "no verdict"],
)
def test_nothing_is_saved_when_nothing_changed(
    qtbot: QtBot, verdict: EntityVerdict | None
) -> None:
    # GIVEN
    editor = open_editor(qtbot, verdict)
    changes = recorded_changes(editor)

    # WHEN
    editor.reason.editingFinished.emit()

    # THEN
    assert changes == []


def test_the_editor_shows_the_reason_of_the_verdict(qtbot: QtBot) -> None:
    # WHEN
    editor = open_editor(qtbot, EntityVerdict(Verdict.DISMISSED, "Homonyme.", DECIDED))

    # THEN
    assert editor.reason.text() == "Homonyme."


def test_withdrawing_a_verdict_drops_its_reason(qtbot: QtBot) -> None:
    # GIVEN
    editor = open_editor(qtbot, EntityVerdict(Verdict.DISMISSED, "Homonyme.", DECIDED))

    # WHEN
    with qtbot.waitSignal(editor.changed) as changed:
        editor.choice.setCurrentIndex(0)

    # THEN
    assert changed.args == [ACME, None, ""]
    assert not editor.reason.isEnabled()


def test_a_saved_verdict_is_shown_without_saving_again(editor: VerdictEditor) -> None:
    # GIVEN
    changes = recorded_changes(editor)

    # WHEN
    editor.show_verdict(EntityVerdict(Verdict.TO_CHECK, "À revoir.", DECIDED))

    # THEN
    assert changes == []
    assert editor.chosen() is Verdict.TO_CHECK
    assert editor.reason.text() == "À revoir."


def test_a_reason_being_written_is_kept_when_the_verdict_is_shown_again(
    editor: VerdictEditor,
) -> None:
    # GIVEN
    verdict = EntityVerdict(Verdict.TO_CHECK, "À revoir.", DECIDED)
    editor.show_verdict(verdict)
    editor.show()
    editor.activateWindow()
    editor.reason.setFocus()
    editor.reason.setText("En cours")

    # WHEN
    editor.show_verdict(verdict)

    # THEN
    assert editor.reason.text() == "En cours"
