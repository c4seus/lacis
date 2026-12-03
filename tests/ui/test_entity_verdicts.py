import shutil
from datetime import date

import pytest

from investigation_builder import InvestigationBuilder
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.verdicts import EntityVerdict, Verdict, VerdictStore
from lacis.ui.main_window import MainWindow
from lacis.ui.verdict_editor import VerdictEditor
from sample_investigation import INVESTIGATION_NAME

ACME = "company:111111111"


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.company("ACME PLOMBERIE", date(2021, 3, 1), identifier=ACME)

    return library


@pytest.fixture
def window(window: MainWindow) -> MainWindow:
    window.investigation_page.show_entity(ACME, "")

    return window


def verdict_editor(window: MainWindow) -> VerdictEditor:
    editor = window.investigation_page.details_panel.entity_sheet.verdict_editor
    assert editor is not None

    return editor


def stored_verdict(library: InvestigationLibrary) -> EntityVerdict | None:
    with library.open(INVESTIGATION_NAME) as opened:
        return VerdictStore(opened.connection).verdict(ACME)


def test_a_verdict_is_chosen_in_the_sheet(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    editor = verdict_editor(window)
    editor.choice.setCurrentIndex(editor.choice.findData(Verdict.SUSPECT.value))

    # WHEN
    editor.reason.setText("Même gérant que DUPONT SERVICES.")
    editor.reason.editingFinished.emit()

    # THEN
    stored = stored_verdict(library)
    assert stored is not None
    assert (stored.verdict, stored.reason) == (Verdict.SUSPECT, "Même gérant que DUPONT SERVICES.")
    assert verdict_editor(window) is editor
    assert editor.decided_label.text().startswith("Décidé le ")
    sheet = window.investigation_page.details_panel.entity_sheet
    assert sheet.verdict_title is not None
    assert sheet.verdict_title.accessibleName() == "Verdict, suspect"


def test_a_verdict_is_withdrawn_in_the_sheet(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    window.save_verdict(ACME, Verdict.CONFIRMED, "")

    # WHEN
    verdict_editor(window).choice.setCurrentIndex(0)

    # THEN
    assert stored_verdict(library) is None
    sheet = window.investigation_page.details_panel.entity_sheet
    assert sheet.verdict_title is not None
    assert sheet.verdict_title.accessibleName() == "Verdict, aucun"


def test_a_verdict_that_cannot_be_saved_is_reported(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    shutil.rmtree(library.directory_of(INVESTIGATION_NAME))

    # WHEN
    window.save_verdict(ACME, Verdict.SUSPECT, "")

    # THEN
    assert window.notification_area.notifications[-1].message


def test_no_verdict_is_saved_outside_an_investigation(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    window.show_home()

    # WHEN
    window.save_verdict(ACME, Verdict.SUSPECT, "")

    # THEN
    assert stored_verdict(library) is None
