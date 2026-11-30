import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from graph_scenario import PlumbersScenario, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.collectors.environment import demo_collection_environment
from lacis.design.theme_controller import ThemeController
from lacis.exports.formats import MARKDOWN_REPORT_FORMAT
from lacis.exports.sections import ALL_REPORT_SECTIONS, ReportSection
from lacis.graph.filters import GraphFilter
from lacis.storage.entities import EntityKind
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.verdicts import Verdict
from lacis.ui.export_dialog import ExportOffer, ExportRequest
from lacis.ui.main_window import MainWindow
from lacis.ui.notifications import NotificationKind
from lacis.ui.report_preview import ReportPreview

INVESTIGATION_NAME = "faux-plombiers-31"
HIDDEN_KINDS = frozenset({EntityKind.PERSON, EntityKind.ADDRESS, EntityKind.ESTABLISHMENT})


@pytest.fixture
def library(tmp_path: Path) -> InvestigationLibrary:
    library = InvestigationLibrary(tmp_path / "investigations")
    library.create(INVESTIGATION_NAME, "Qui se cache derrière les plombiers ?")
    return library


@pytest.fixture
def scenario(library: InvestigationLibrary) -> PlumbersScenario:
    with library.open(INVESTIGATION_NAME) as opened:
        return plumbers_scenario(InvestigationBuilder(opened.connection))


@pytest.fixture
def window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
    scenario: PlumbersScenario,
) -> MainWindow:
    window = MainWindow(settings, theme_controller, demo_collection_environment(), library)
    qtbot.addWidget(window)
    window.show()
    window.open_investigation(INVESTIGATION_NAME)
    qtbot.waitUntil(lambda: window.layout_job is None)
    return window


def open_preview(window: MainWindow) -> ReportPreview:
    window.main_menu_bar.preview_report_action.trigger()
    preview = window.report_preview
    assert preview is not None
    return preview


def shown_text(preview: ReportPreview) -> str:
    return preview.browser.toPlainText()


class ExportAnswers:
    def __init__(self, request: ExportRequest | None) -> None:
        self.request = request
        self.offers: list[ExportOffer] = []

    def __call__(self, offer: ExportOffer) -> ExportRequest | None:
        self.offers.append(offer)
        return self.request


def test_the_file_menu_previews_the_report_of_the_open_investigation(
    window: MainWindow,
) -> None:
    preview = open_preview(window)
    assert preview.isVisible()
    assert preview.parent() is window
    assert shown_text(preview).startswith(f"Rapport d'enquête : {INVESTIGATION_NAME}")
    assert "Qui se cache derrière les plombiers ?" in shown_text(preview)
    assert preview.whole_button.text() == "&Toute l'enquête, 9 entités"


def test_the_preview_is_opened_once_and_shown_again(window: MainWindow) -> None:
    preview = open_preview(window)
    preview.section_boxes[ReportSection.METHOD].setChecked(False)
    preview.close()
    assert open_preview(window) is preview
    assert preview.isVisible()
    assert ReportSection.METHOD not in preview.chosen_sections()


def test_a_verdict_is_shown_in_the_preview_at_once(
    window: MainWindow, scenario: PlumbersScenario
) -> None:
    preview = open_preview(window)
    window.save_verdict(scenario.acme, Verdict.SUSPECT, "Même gérant que la liquidée.")
    assert "Même gérant que la liquidée." in shown_text(preview)


def test_an_edited_note_is_shown_in_the_preview(
    qtbot: QtBot, window: MainWindow, scenario: PlumbersScenario
) -> None:
    preview = open_preview(window)
    window.save_note(scenario.acme, "Appeler le greffe.")
    qtbot.waitUntil(lambda: "Appeler le greffe." in shown_text(preview))
    window.save_note(scenario.acme, "Appeler le greffe lundi.")
    assert "Appeler le greffe lundi." in shown_text(preview)


def test_a_tag_is_shown_in_the_preview(window: MainWindow, scenario: PlumbersScenario) -> None:
    preview = open_preview(window)
    window.save_verdict(scenario.acme, Verdict.SUSPECT, "")
    window.add_tag(scenario.acme, "réseau Dupont")
    assert "Tags : réseau Dupont" in shown_text(preview)


def test_the_preview_follows_the_sections_chosen(window: MainWindow) -> None:
    preview = open_preview(window)
    assert "Méthode" in shown_text(preview)
    preview.section_boxes[ReportSection.METHOD].setChecked(False)
    assert "Méthode" not in shown_text(preview)
    assert "Réserves" in shown_text(preview)


def test_the_preview_follows_the_graph_filter(
    window: MainWindow, scenario: PlumbersScenario
) -> None:
    preview = open_preview(window)
    assert not preview.filtered_button.isEnabled()
    filter_chip = window.investigation_page.graph_area.filter_chip
    filter_chip.change(GraphFilter(hidden_kinds=HIDDEN_KINDS))
    assert preview.filtered_button.isEnabled()
    assert "Il couvre toute l'enquête" in shown_text(preview)
    preview.filtered_button.setChecked(True)
    assert "Il couvre la vue filtrée du graphe" in shown_text(preview)
    filter_chip.change(GraphFilter())
    assert preview.whole_button.isChecked()
    assert "Il couvre toute l'enquête" in shown_text(preview)


def test_a_hidden_preview_is_not_rebuilt(window: MainWindow, scenario: PlumbersScenario) -> None:
    preview = open_preview(window)
    preview.close()
    window.save_verdict(scenario.acme, Verdict.SUSPECT, "Écrit preview fermé.")
    assert "Écrit preview fermé." not in shown_text(preview)


def test_the_preview_exports_the_report_it_shows(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    preview = open_preview(window)
    window.investigation_page.graph_area.filter_chip.change(GraphFilter(hidden_kinds=HIDDEN_KINDS))
    preview.filtered_button.setChecked(True)
    preview.section_boxes[ReportSection.SIGNALS].setChecked(False)
    destination = tmp_path / "rapport.md"
    answers = ExportAnswers(ExportRequest(MARKDOWN_REPORT_FORMAT, True, destination))
    monkeypatch.setattr(window, "ask_export", answers)
    preview.markdown_button.click()
    offer = answers.offers[0]
    assert offer.chosen_format is MARKDOWN_REPORT_FORMAT
    assert offer.filtered
    text = destination.read_text(encoding="utf-8")
    assert "\n## Signaux\n" not in text
    assert "\n## Méthode\n" in text
    assert "Il couvre la vue filtrée du graphe" in text


def test_the_menu_export_keeps_every_section(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    preview = open_preview(window)
    preview.section_boxes[ReportSection.SIGNALS].setChecked(False)
    destination = tmp_path / "rapport.md"
    answers = ExportAnswers(ExportRequest(MARKDOWN_REPORT_FORMAT, False, destination))
    monkeypatch.setattr(window, "ask_export", answers)
    window.main_menu_bar.export_actions["markdown_report"].trigger()
    assert not answers.offers[0].filtered
    assert "\n## Signaux\n" in destination.read_text(encoding="utf-8")


def test_closing_the_investigation_closes_its_preview(qtbot: QtBot, window: MainWindow) -> None:
    preview = open_preview(window)
    window.show_home()
    assert window.report_preview is None
    assert not preview.isVisible()
    window.show_report_preview()
    assert window.report_preview is None


def test_reopening_an_investigation_starts_a_new_preview(window: MainWindow) -> None:
    preview = open_preview(window)
    preview.section_boxes[ReportSection.NOTES].setChecked(False)
    window.open_investigation(INVESTIGATION_NAME)
    assert window.report_preview is None
    assert open_preview(window).chosen_sections() == ALL_REPORT_SECTIONS


def test_a_preview_of_a_vanished_investigation_is_reported(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    preview = open_preview(window)
    before = shown_text(preview)
    shutil.rmtree(library.directory_of(INVESTIGATION_NAME))
    preview.section_boxes[ReportSection.NOTES].setChecked(False)
    notification = window.notification_area.notifications[-1]
    assert notification.message
    assert notification.kind is NotificationKind.ERROR
    assert shown_text(preview) == before
