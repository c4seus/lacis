import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QTextBlock
from PySide6.QtWidgets import QAbstractButton
from pytestqt.qtbot import QtBot

from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.exports.json_export import ExportScope
from lacis.exports.markdown_report import markdown_text
from lacis.exports.report import ReportBuilder, ReportContent
from lacis.exports.sections import ALL_REPORT_SECTIONS, ReportSection
from lacis.storage.investigations import Investigation
from lacis.storage.notes import NoteStore
from lacis.ui.export_dialog import NO_FILTER_TEXT
from lacis.ui.report_preview import RESERVES_TEXT, ReportPreview

PRODUCED_AT = datetime(2026, 11, 30, 9, 30, tzinfo=UTC)
INVESTIGATION = Investigation(
    "faux-plombiers-31",
    "Qui se cache derrière les plombiers du 12 rue des Lilas ?",
    datetime(2026, 11, 13, 9, 0, tzinfo=UTC),
    Path("faux-plombiers-31"),
)
MARKDOWN_HEADING = re.compile(r"^#{1,3} (.+)$", re.MULTILINE)


class OpenedUrls(list[QUrl]):
    def __call__(self, url: QUrl) -> None:
        self.append(url)


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    scenario = plumbers_scenario(InvestigationBuilder(investigation_connection))
    NoteStore(investigation_connection).save(scenario.acme, "Relancer le greffe.")

    return scenario


@pytest.fixture
def content(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> ReportContent:
    builder = ReportBuilder(investigation_connection, phoenix_report(scenario), ExportScope())

    return builder.content(INVESTIGATION, PRODUCED_AT)


@pytest.fixture
def opened_urls() -> OpenedUrls:
    return OpenedUrls()


@pytest.fixture
def preview(qtbot: QtBot, opened_urls: OpenedUrls) -> ReportPreview:
    preview = ReportPreview(None, opened_urls)
    qtbot.addWidget(preview)

    return preview


def headings_of(preview: ReportPreview) -> list[str]:
    found = []
    block: QTextBlock = preview.browser.document().begin()

    while block.isValid():
        if block.blockFormat().headingLevel():
            found.append(block.text())
        block = block.next()

    return found


def unescaped(heading: str) -> str:
    return re.sub(r"\\(.)", r"\1", heading)


def test_the_preview_shows_the_report_that_is_exported(
    preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    headings = [unescaped(found) for found in MARKDOWN_HEADING.findall(markdown_text(content))]

    # WHEN
    preview.show_report(content, 9, None)

    # THEN
    assert preview.windowTitle() == "Aperçu du rapport"
    assert preview.browser.accessibleName() == "Aperçu du rapport"
    assert headings_of(preview) == headings
    assert "Relancer le greffe." in preview.browser.toPlainText()


def test_every_section_is_chosen_at_first_and_the_reserves_always_stay(
    preview: ReportPreview,
) -> None:
    # WHEN
    chosen = preview.chosen_sections()

    # THEN
    assert chosen == ALL_REPORT_SECTIONS
    assert [box.text() for box in preview.section_boxes.values()] == [
        "&Synthèse",
        "&Méthode",
        "&Constats",
        "C&hiffres clés",
        "G&els des avoirs",
        "Si&gnaux",
        "&Notes",
        "&Annexe\u00a0: preuves",
    ]
    assert preview.reserves_label.text() == RESERVES_TEXT


def test_unticking_a_section_changes_the_choice(qtbot: QtBot, preview: ReportPreview) -> None:
    # WHEN
    with qtbot.waitSignal(preview.choice_changed):
        preview.section_boxes[ReportSection.NOTES].setChecked(False)

    # THEN
    assert preview.chosen_sections() == ALL_REPORT_SECTIONS - {ReportSection.NOTES}


def test_the_preview_shows_only_the_chosen_sections(
    preview: ReportPreview,
    investigation_connection: sqlite3.Connection,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    scope = ExportScope(None, frozenset({ReportSection.NOTES}))
    builder = ReportBuilder(investigation_connection, phoenix_report(scenario), scope)
    preview.show_report(builder.content(INVESTIGATION, PRODUCED_AT), 9, None)

    # WHEN
    headings = headings_of(preview)

    # THEN
    assert "Notes" in headings
    assert "Réserves" in headings
    assert "Méthode" not in headings
    assert "Annexe\u00a0: preuves" not in headings


def test_the_filtered_view_waits_for_an_active_filter(
    preview: ReportPreview, content: ReportContent
) -> None:
    # WHEN
    preview.show_report(content, 9, None)

    # THEN
    assert preview.whole_button.text() == "&Toute l'enquête, 9 entités"
    assert not preview.filtered_button.isEnabled()
    assert preview.filtered_button.accessibleDescription() == NO_FILTER_TEXT


def test_the_filtered_view_is_offered_only_while_a_filter_is_active(
    preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    preview.show_report(content, 9, None)

    # WHEN
    preview.show_report(content, 9, 4)

    # THEN
    assert preview.filtered_button.isEnabled()
    assert preview.filtered_button.text() == "La &vue filtrée, 4 entités"
    assert preview.filtered_button.accessibleDescription() == ""


def test_choosing_the_filtered_view_changes_the_choice(
    qtbot: QtBot, preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    preview.show_report(content, 9, 4)

    # WHEN
    with qtbot.waitSignal(preview.choice_changed):
        preview.filtered_button.setChecked(True)

    # THEN
    assert preview.filtered()


def test_a_filter_removed_brings_the_preview_back_to_the_whole_investigation(
    qtbot: QtBot, preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    preview.show_report(content, 9, 4)
    preview.filtered_button.setChecked(True)

    # WHEN
    with qtbot.assertNotEmitted(preview.choice_changed):
        preview.show_report(content, 9, None)

    # THEN
    assert preview.whole_button.isChecked()
    assert not preview.filtered()


def test_a_refresh_keeps_the_reading_position(
    qtbot: QtBot, preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    preview.resize(640, 320)
    preview.show()
    qtbot.waitExposed(preview)
    preview.show_report(content, 9, None)
    scroll_bar = preview.browser.verticalScrollBar()
    scroll_bar.setValue(scroll_bar.maximum() // 2)
    position = scroll_bar.value()
    assert position > 0

    # WHEN
    preview.show_report(content, 9, None)

    # THEN
    assert scroll_bar.value() == position


def test_an_evidence_reference_leads_to_the_appendix(
    qtbot: QtBot, preview: ReportPreview, content: ReportContent, opened_urls: OpenedUrls
) -> None:
    # GIVEN
    preview.resize(640, 320)
    preview.show()
    qtbot.waitExposed(preview)
    preview.show_report(content, 9, None)

    # WHEN
    preview.browser.anchorClicked.emit(QUrl("#preuve-1"))

    # THEN
    assert preview.browser.verticalScrollBar().value() > 0
    assert opened_urls == []


@pytest.mark.parametrize(
    ("url", "opened"),
    [
        ("https://annuaire-entreprises.data.gouv.fr/", True),
        ("javascript:alert(1)", False),
        ("file:///etc/passwd", False),
    ],
    ids=["web", "script", "file"],
)
def test_only_web_links_open_in_the_browser(
    preview: ReportPreview, opened_urls: OpenedUrls, url: str, opened: bool
) -> None:
    # WHEN
    preview.browser.anchorClicked.emit(QUrl(url))

    # THEN
    assert opened_urls == ([QUrl(url)] if opened else [])


@pytest.mark.parametrize(
    ("button_name", "key"), [("markdown_button", "markdown_report"), ("pdf_button", "pdf_report")]
)
def test_the_export_buttons_ask_for_the_report_formats(
    qtbot: QtBot, preview: ReportPreview, button_name: str, key: str
) -> None:
    # GIVEN
    button: QAbstractButton = getattr(preview, button_name)

    # WHEN
    with qtbot.waitSignal(preview.export_requested) as requested:
        button.click()

    # THEN
    assert requested.args == [key]


def test_the_close_button_closes_the_preview(qtbot: QtBot, preview: ReportPreview) -> None:
    # GIVEN
    preview.show()
    qtbot.waitExposed(preview)

    # WHEN
    preview.close_button.click()

    # THEN
    assert not preview.isVisible()


def test_every_control_of_the_preview_has_its_own_mnemonic(
    preview: ReportPreview, content: ReportContent
) -> None:
    # GIVEN
    preview.show_report(content, 9, 4)

    # WHEN
    texts = [
        *(box.text() for box in preview.section_boxes.values()),
        preview.whole_button.text(),
        preview.filtered_button.text(),
        preview.markdown_button.text(),
        preview.pdf_button.text(),
        preview.close_button.text(),
    ]

    # THEN
    mnemonics = [text[text.index("&") + 1].casefold() for text in texts]
    assert len(set(mnemonics)) == len(mnemonics)
