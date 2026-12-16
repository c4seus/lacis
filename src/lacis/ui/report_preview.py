from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker, QSize, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lacis.exports.formats import MARKDOWN_REPORT_FORMAT, PDF_REPORT_FORMAT
from lacis.exports.markdown_report import markdown_text
from lacis.exports.pdf_report import report_body
from lacis.exports.report import ReportContent
from lacis.exports.sections import ReportSection
from lacis.ui.export_dialog import FILTERED_PREFIX, NO_FILTER_TEXT, WHOLE_PREFIX, entities_text

WINDOW_TITLE = "Aperçu du rapport"
BROWSER_ACCESSIBLE_NAME = "Aperçu du rapport"
SECTIONS_TITLE = "Sections"
SCOPE_TITLE = "Contenu"
RESERVES_TEXT = "Les réserves figurent toujours dans le rapport."
MARKDOWN_TEXT = "Exporter en Mar&kdown…"
PDF_TEXT = "Exporter en &PDF…"
CLOSE_TEXT = "&Fermer"
SECTION_TEXTS = {
    ReportSection.SUMMARY: "&Synthèse",
    ReportSection.METHOD: "&Méthode",
    ReportSection.FINDINGS: "&Constats",
    ReportSection.FINANCES: "C&hiffres clés",
    ReportSection.ASSET_FREEZES: "G&els des avoirs",
    ReportSection.SIGNALS: "Si&gnaux",
    ReportSection.NOTES: "&Notes",
    ReportSection.EVIDENCE: "&Annexe\u00a0: preuves",
}
OPENED_SCHEMES = ("http", "https")
DEFAULT_SIZE = QSize(1100, 760)
DOCUMENT_MARGIN = 16


class ReportPreview(QDialog):
    choice_changed = Signal()
    export_requested = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        open_url: Callable[[QUrl], object] = QDesktopServices.openUrl,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(WINDOW_TITLE)
        self.open_url = open_url
        self.section_boxes: dict[ReportSection, QCheckBox] = {}

        for section in ReportSection:
            box = QCheckBox(SECTION_TEXTS[section], self)
            box.setChecked(True)
            box.toggled.connect(self.choice_changed)
            self.section_boxes[section] = box
        self.reserves_label = QLabel(RESERVES_TEXT, self)
        self.reserves_label.setWordWrap(True)
        self.reserves_label.setProperty("tone", "muted")
        self.whole_button = QRadioButton(self)
        self.filtered_button = QRadioButton(self)
        self.whole_button.setChecked(True)
        self.scope_group = QButtonGroup(self)
        self.scope_group.addButton(self.whole_button)
        self.scope_group.addButton(self.filtered_button)
        self.filtered_button.toggled.connect(self.choice_changed)
        self.browser = QTextBrowser(self)
        self.browser.setAccessibleName(BROWSER_ACCESSIBLE_NAME)
        self.browser.setOpenLinks(False)
        self.browser.document().setDocumentMargin(DOCUMENT_MARGIN)
        self.browser.anchorClicked.connect(self.follow_link)
        self.buttons = QDialogButtonBox(self)
        self.markdown_button = self.buttons.addButton(
            MARKDOWN_TEXT, QDialogButtonBox.ButtonRole.ActionRole
        )
        self.pdf_button = self.buttons.addButton(PDF_TEXT, QDialogButtonBox.ButtonRole.ActionRole)
        self.close_button = self.buttons.addButton(
            CLOSE_TEXT, QDialogButtonBox.ButtonRole.RejectRole
        )
        self.markdown_button.clicked.connect(
            lambda: self.export_requested.emit(MARKDOWN_REPORT_FORMAT.key)
        )
        self.pdf_button.clicked.connect(lambda: self.export_requested.emit(PDF_REPORT_FORMAT.key))
        self.buttons.rejected.connect(self.reject)
        self.lay_out()
        self.resize(DEFAULT_SIZE)

    def lay_out(self) -> None:
        sections = QGroupBox(SECTIONS_TITLE, self)
        sections_layout = QVBoxLayout(sections)

        for box in self.section_boxes.values():
            sections_layout.addWidget(box)
        sections_layout.addWidget(self.reserves_label)
        scope = QGroupBox(SCOPE_TITLE, self)
        scope_layout = QVBoxLayout(scope)
        scope_layout.addWidget(self.whole_button)
        scope_layout.addWidget(self.filtered_button)
        side = QVBoxLayout()
        side.addWidget(sections)
        side.addWidget(scope)
        side.addStretch(1)
        body = QHBoxLayout()
        body.addLayout(side)
        body.addWidget(self.browser, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(self.buttons)

    def chosen_sections(self) -> frozenset[ReportSection]:
        return frozenset(section for section, box in self.section_boxes.items() if box.isChecked())

    def filtered(self) -> bool:
        return self.filtered_button.isEnabled() and self.filtered_button.isChecked()

    def show_report(self, content: ReportContent, total: int, shown: int | None) -> None:
        self.show_scope(total, shown)
        scroll_bar = self.browser.verticalScrollBar()
        position = scroll_bar.value()
        self.browser.document().setDefaultStyleSheet(self.style_sheet())
        self.browser.setHtml(report_body(markdown_text(content)))
        scroll_bar.setValue(position)

    def show_scope(self, total: int, shown: int | None) -> None:
        blocker = QSignalBlocker(self.filtered_button)
        self.whole_button.setText(f"{WHOLE_PREFIX}{entities_text(total)}")
        self.filtered_button.setText(
            f"{FILTERED_PREFIX}{entities_text(shown if shown is not None else total)}"
        )
        self.filtered_button.setEnabled(shown is not None)
        hint = NO_FILTER_TEXT if shown is None else ""
        self.filtered_button.setToolTip(hint)
        self.filtered_button.setAccessibleDescription(hint)

        if shown is None:
            self.whole_button.setChecked(True)
        blocker.unblock()

    def style_sheet(self) -> str:
        border = self.palette().color(QPalette.ColorRole.Mid).name()

        return (
            f"table {{ border-collapse: collapse; border: 1px solid {border}; margin: 6px 0; }}"
            "th, td { padding: 3px 6px; }"
            "th { font-weight: 600; }"
        )

    def follow_link(self, url: QUrl) -> None:
        if url.scheme() in OPENED_SCHEMES:
            self.open_url(url)
        elif not url.scheme() and url.fragment():
            self.browser.scrollToAnchor(url.fragment())
