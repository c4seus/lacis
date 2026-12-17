from collections.abc import Callable
from dataclasses import replace
from typing import override

from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QAccessible, QDesktopServices, QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lacis.design.icons import IconFactory
from lacis.details import (
    DecisionLine,
    EntityDetails,
    FinanceLines,
    FreezeLine,
    LinkLine,
    Reference,
    SignalCard,
    SourceLine,
)
from lacis.graph.drawing import kind_name
from lacis.graph.expansion import MAXIMUM_DEPTH, MINIMUM_DEPTH
from lacis.signals.facts import counted
from lacis.storage.notes import EntityNote
from lacis.storage.tags import Tag
from lacis.storage.verdicts import EntityVerdict
from lacis.ui.accessibility import DisclosureToggle, ScoreLabel
from lacis.ui.flow_layout import FlowLayout
from lacis.ui.focus_chain import place_after
from lacis.ui.graph_legend import KindSwatch
from lacis.ui.note_editor import NoteEditor
from lacis.ui.notice_timeline import NoticeTimeline
from lacis.ui.tag_editor import TagEditor
from lacis.ui.verdict_editor import VerdictEditor

EMPTY_TEXT = "La fiche de l'entité sélectionnée s'affichera ici."
SHEET_ACCESSIBLE_NAME = "Fiche de l'entité"
EXPAND_TEXT = "Étendre"
EXPAND_AGAIN_TEXT = "Étendre à nouveau"
DEPTH_TEXT = "Profondeur {depth}"
DEPTH_MENU_ACCESSIBLE_NAME = "Choisir la profondeur d'extension"
DEPTH_MENU_HINT = "Alt+Flèche bas ou touche Menu pour choisir la profondeur"
DIRECTORY_TEXT = "Annuaire"
DIRECTORY_TOOLTIP = "Ouvrir la fiche dans l'Annuaire des entreprises"
SIGNALS_TITLE = "Signaux d'alerte"
VERDICT_TITLE = "Verdict"
NOTES_TITLE = "Notes"
NO_VERDICT_COUNT_TEXT = "aucun"
TAGS_TITLE = "Tags"
NOTE_WRITTEN_TEXT = "1 note"
NO_NOTE_COUNT_TEXT = "aucune"
NOTICES_TITLE = "Annonces BODACC"
REFRESH_NOTICES_TEXT = "Rafraîchir"
LINKS_TITLE = "Liens"
DECISIONS_TITLE = "Décisions d'homonymie"
WITHDRAW_TEXT = "Retirer"
WITHDRAW_ACCESSIBLE_PREFIX = "Retirer la décision\u00a0: "
FREEZES_TITLE = "Gel des avoirs"
RECORD_TEXT = "Fiche du registre"
RECORD_TOOLTIP = "Ouvrir la fiche sur le site du registre national des gels"
SOURCES_TITLE = "Provenance"
PROVENANCE_TEXT = "Provenance"
RAW_RESPONSE_TEXT = "Réponse brute"
FINGERPRINT_PREFIX = "Empreinte SHA-256 "
COPIED_MESSAGE = "«\u00a0{value}\u00a0» copié dans le presse-papiers."
ACTIVATING_KEYS = {Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space}
LINK_ROLE_WIDTH = 110
FINANCES_TITLE = "Chiffres clés"
YEAR_HEADER = "Exercice"
REVENUE_HEADER = "Chiffre d'affaires"
NET_INCOME_HEADER = "Résultat net"
FINANCE_HEADERS = (YEAR_HEADER, REVENUE_HEADER, NET_INCOME_HEADER)
ONE_RESPONSE = "1 réponse"
NO_FIGURES_TEXT = "Aucun chiffre publié dans le registre national."
NO_YEAR_COUNT_TEXT = "aucun"
LINK_INDENT = LINK_ROLE_WIDTH + 8


def verdict_count(verdict: EntityVerdict | None) -> str:
    return NO_VERDICT_COUNT_TEXT if verdict is None else verdict.verdict.label.lower()


def note_count(note: EntityNote | None) -> str:
    return NO_NOTE_COUNT_TEXT if note is None else NOTE_WRITTEN_TEXT


def role_width(label: QLabel) -> int:
    label.ensurePolished()
    metrics = label.fontMetrics()
    longest_word = max(metrics.horizontalAdvance(word) for word in label.text().split() or [""])
    margins = label.contentsMargins()

    return max(LINK_ROLE_WIDTH, longest_word + margins.left() + margins.right() + 2)


class RoleLabel(QLabel):
    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent)
        self.setProperty("tone", "muted")
        self.setWordWrap(True)
        self.fit()

    def fit(self) -> None:
        self.setFixedWidth(role_width(self))

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)

        if event.type() == QEvent.Type.FontChange:
            self.fit()


def indented_row(parent: QWidget | None = None, indent: int = LINK_INDENT) -> QHBoxLayout:
    row = QHBoxLayout() if parent is None else QHBoxLayout(parent)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    row.addSpacerItem(
        QSpacerItem(indent, 0, QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    )

    return row


def wrapped_label(text: str, tone: str, parent: QWidget) -> QLabel:
    label = QLabel(text, parent)
    label.setProperty("tone", tone)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    return label


def badge(text: str, tone: str, parent: QWidget) -> QLabel:
    label = QLabel(text, parent)
    label.setProperty("tone", f"badge-{tone}")

    return label


class ExpandButton(QToolButton):
    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.opens_menu(event):
            event.accept()
            self.showMenu()

            return
        super().keyPressEvent(event)

    @staticmethod
    def opens_menu(event: QKeyEvent) -> bool:
        if event.key() == Qt.Key.Key_Menu:
            return True
        with_alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        return event.key() == Qt.Key.Key_Down and with_alt


class ReferenceChip(QFrame):
    accessible_role = QAccessible.Role.Link
    chosen = Signal(str)

    def __init__(self, reference: Reference, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.reference = reference
        self.setObjectName("referenceChip")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Sélectionner {reference.label}")
        self.setAccessibleDescription(kind_name(reference.kind, association=reference.association))
        self.label = QLabel(reference.label, self)
        self.label.setProperty("tone", "chip")
        self.label.setWordWrap(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 8, 3)
        layout.setSpacing(6)
        self.swatch_layout = layout
        layout.addWidget(self.label)

    def add_swatch(self, swatch: QWidget) -> None:
        self.swatch_layout.insertWidget(0, swatch)

    def activate(self) -> None:
        self.chosen.emit(self.reference.identifier)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self.activate()
            event.accept()

            return
        super().mousePressEvent(event)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in ACTIVATING_KEYS:
            self.activate()
            event.accept()

            return
        super().keyPressEvent(event)


class SectionTitle(QWidget):
    def __init__(
        self,
        title: str,
        count: str,
        parent: QWidget | None = None,
        action: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.title_label = QLabel(title.upper(), self)
        self.title_label.setProperty("tone", "section-title")
        self.title_label.setWordWrap(True)
        self.count_label = QLabel(count, self)
        self.count_label.setProperty("tone", "section-count")
        rule = QFrame(self)
        rule.setObjectName("sectionRule")
        rule.setFixedHeight(1)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 6)
        layout.setSpacing(8)
        layout.addWidget(self.title_label)
        layout.addWidget(self.count_label)
        layout.addWidget(rule, 1, Qt.AlignmentFlag.AlignVCenter)

        if action is not None:
            action.setParent(self)
            layout.addWidget(action)
        self.title = title
        self.show_count(count)

    def show_count(self, count: str) -> None:
        self.count_label.setText(count)
        self.setAccessibleName(f"{self.title}, {count}")


class SignalCardView(QFrame):
    accessible_role = QAccessible.Role.Grouping

    def __init__(self, card: SignalCard, sheet: "EntitySheet") -> None:
        super().__init__(sheet.content)
        self.card = card
        self.setObjectName("signalCard")
        self.setProperty("severity", card.severity.value)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.severity_badge = badge(card.severity.label, card.severity.value, self)
        self.title_label = QLabel(card.title, self)
        self.title_label.setProperty("tone", "card-heading")
        self.title_label.setWordWrap(True)
        self.score_label = ScoreLabel(card.written_score, card.score_value, self)
        self.score_label.setProperty("tone", "queue-score")
        head.addWidget(self.severity_badge)
        head.addWidget(self.title_label, 1)
        head.addWidget(self.score_label)
        self.explanation_label = wrapped_label(card.explanation, "body", self)
        references = QWidget(self)
        references_layout = FlowLayout(references)
        self.chips = [sheet.reference_chip(reference, references) for reference in card.references]

        for chip in self.chips:
            references_layout.addWidget(chip)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        layout.addLayout(head)
        layout.addWidget(self.explanation_label)
        layout.addWidget(references)
        self.setAccessibleName(f"{card.title}, sévérité {card.severity.label.lower()}")
        self.setAccessibleDescription(card.explanation)

    def accessible_value(self) -> str:
        return self.card.written_score


class LinkRow(QWidget):
    def __init__(self, line: LinkLine, sheet: "EntitySheet") -> None:
        super().__init__(sheet.content)
        self.line = line
        self.role_label = RoleLabel(line.role, self)
        self.chip = sheet.reference_chip(line.reference, self)
        self.provenance_button = DisclosureToggle(
            f"{PROVENANCE_TEXT} · {line.short_provenance}", self
        )
        self.provenance_button.setAccessibleName(
            f"{PROVENANCE_TEXT} du lien {line.role} {line.reference.label}"
            f"\u00a0: {line.provenance}"
        )
        head = FlowLayout(horizontal_spacing=8, vertical_spacing=2)
        head.addWidget(self.role_label)
        head.addWidget(self.chip)

        if line.closed:
            head.addWidget(badge("Fermé", "closed", self))
        self.provenance = ProvenancePanel(self.provenance_button, line.sources, sheet, self)
        self.decision_label = wrapped_label(line.decided_on, "faint", self.provenance)
        self.decision_label.setVisible(bool(line.decided_on))
        self.provenance.sources_layout.insertWidget(0, self.decision_label)
        self.source_rows = self.provenance.source_rows
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(2)
        layout.addLayout(head)
        layout.addLayout(self.provenance.toggle_row)
        layout.addWidget(self.provenance)


class ProvenancePanel(QWidget):
    def __init__(
        self,
        toggle: DisclosureToggle,
        sources: tuple[SourceLine, ...],
        sheet: "EntitySheet",
        parent: QWidget,
        indent: int = LINK_INDENT,
    ) -> None:
        super().__init__(parent)
        toggle.setProperty("variant", "link")
        toggle.setProperty("compact", True)
        toggle.toggled.connect(self.setVisible)
        self.toggle_row = indented_row(indent=indent)
        self.toggle_row.addWidget(toggle)
        self.toggle_row.addStretch(1)
        row = indented_row(self, indent)
        row.setContentsMargins(0, 0, 0, 4)
        self.sources_layout = QVBoxLayout()
        self.sources_layout.setSpacing(0)
        row.addLayout(self.sources_layout, 1)
        self.source_rows = [SourceRow(source, self) for source in sources]

        for source_row in self.source_rows:
            source_row.raw_requested.connect(sheet.raw_requested)
            self.sources_layout.addWidget(source_row)
        self.setVisible(False)


class FinanceTable(QWidget):
    def __init__(self, lines: FinanceLines, sheet: "EntitySheet") -> None:
        super().__init__(sheet.content)
        self.lines = lines
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(2)
        self.header_labels = [QLabel(header, self) for header in FINANCE_HEADERS]

        for column, label in enumerate(self.header_labels):
            label.setProperty("tone", "muted")
            grid.addWidget(label, 0, column, finance_alignment(column))
        self.cells: list[list[QLabel]] = []

        for row, line in enumerate(lines.years, start=1):
            cells = [
                QLabel(str(line.year), self),
                QLabel(line.revenue, self),
                QLabel(line.net_income, self),
            ]
            cells[1].setAccessibleName(f"{REVENUE_HEADER} {line.year}\u00a0: {line.revenue}")
            cells[2].setAccessibleName(f"{NET_INCOME_HEADER} {line.year}\u00a0: {line.net_income}")

            for column, cell in enumerate(cells):
                grid.addWidget(cell, row, column, finance_alignment(column))
            self.cells.append(cells)
        grid.setColumnStretch(len(FINANCE_HEADERS), 1)
        self.empty_label = wrapped_label(NO_FIGURES_TEXT, "faint", self)
        self.empty_label.setVisible(not lines.years)

        for label in self.header_labels:
            label.setVisible(bool(lines.years))
        self.provenance_button = DisclosureToggle(f"{PROVENANCE_TEXT} · {ONE_RESPONSE}", self)
        self.provenance_button.setAccessibleName(
            f"{PROVENANCE_TEXT} des chiffres clés\u00a0: {ONE_RESPONSE}"
        )
        self.provenance = ProvenancePanel(
            self.provenance_button, (lines.source,), sheet, self, indent=0
        )
        self.source_rows = self.provenance.source_rows
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(grid)
        layout.addWidget(self.empty_label)
        layout.addLayout(self.provenance.toggle_row)
        layout.addWidget(self.provenance)


def finance_alignment(column: int) -> Qt.AlignmentFlag:
    if column == 0:
        return Qt.AlignmentFlag.AlignLeft

    return Qt.AlignmentFlag.AlignRight


class DecisionRow(QWidget):
    withdrawal_requested = Signal(object, object)

    def __init__(self, line: DecisionLine, sheet: "EntitySheet") -> None:
        super().__init__(sheet.content)
        self.line = line
        self.text_label = QLabel(line.text, self)
        self.text_label.setProperty("tone", "muted")
        self.text_label.setWordWrap(True)
        self.chip = sheet.reference_chip(line.other, self)
        self.date_label = QLabel(line.written_date, self)
        self.date_label.setProperty("tone", "faint")
        self.withdraw_button = QPushButton(WITHDRAW_TEXT, self)
        self.withdraw_button.setProperty("compact", True)
        self.withdraw_button.setAccessibleName(f"{WITHDRAW_ACCESSIBLE_PREFIX}{line.spoken}")
        self.withdraw_button.clicked.connect(self.withdraw)
        head = FlowLayout(horizontal_spacing=8, vertical_spacing=4)
        head.addWidget(self.text_label)
        head.addWidget(self.chip)
        head.addWidget(self.withdraw_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(2)
        layout.addLayout(head)
        layout.addWidget(self.date_label)
        self.setAccessibleName(line.spoken)

    def withdraw(self) -> None:
        self.withdrawal_requested.emit(
            (self.line.person.identifier, self.line.other.identifier),
            (self.line.person.label, self.line.other.label),
        )


class FreezeRow(QWidget):
    withdrawal_requested = Signal(str, int, str)
    record_requested = Signal(str)

    def __init__(self, line: FreezeLine, sheet: "EntitySheet") -> None:
        super().__init__(sheet.content)
        self.line = line
        self.text_label = QLabel(line.text, self)
        self.text_label.setProperty("tone", "muted")
        self.name_label = QLabel(line.listed_name, self)
        self.name_label.setProperty("tone", "card-heading")
        self.name_label.setWordWrap(True)
        self.regime_label = wrapped_label(line.regime, "muted", self)
        self.measure_label = wrapped_label(line.measure, "faint", self)
        self.date_label = wrapped_label(line.written_date, "faint", self)
        self.record_button = QPushButton(sheet.icon_factory.icon("external"), RECORD_TEXT, self)
        self.record_button.setProperty("compact", True)
        self.record_button.setToolTip(RECORD_TOOLTIP)
        self.record_button.setAccessibleName(
            f"{RECORD_TEXT} {line.record.identifier}\u00a0: {line.listed_name}"
        )
        self.record_button.clicked.connect(lambda: self.record_requested.emit(line.record.url))
        self.withdraw_button = QPushButton(WITHDRAW_TEXT, self)
        self.withdraw_button.setProperty("compact", True)
        self.withdraw_button.setAccessibleName(f"{WITHDRAW_ACCESSIBLE_PREFIX}{line.spoken}")
        self.withdraw_button.clicked.connect(self.withdraw)
        head = FlowLayout(horizontal_spacing=8, vertical_spacing=4)

        for widget in (self.text_label, self.name_label):
            head.addWidget(widget)
        actions = FlowLayout(horizontal_spacing=6, vertical_spacing=4)
        actions.setContentsMargins(0, 2, 0, 0)

        for button in (self.record_button, self.withdraw_button):
            actions.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 6)
        layout.setSpacing(2)
        layout.addLayout(head)

        for label in (self.regime_label, self.measure_label, self.date_label):
            layout.addWidget(label)
        layout.addLayout(actions)
        self.setAccessibleName(line.spoken)

    def withdraw(self) -> None:
        self.withdrawal_requested.emit(
            self.line.entity.identifier, self.line.record.identifier, self.line.entity.label
        )


class SourceRow(QFrame):
    raw_requested = Signal(int)

    def __init__(self, line: SourceLine, parent: QWidget) -> None:
        super().__init__(parent)
        self.line = line
        self.setObjectName("sourceRow")
        self.name_label = QLabel(line.source_name, self)
        self.name_label.setProperty("tone", "card-heading")
        self.date_label = QLabel(line.written_date, self)
        self.date_label.setProperty("tone", "muted")
        self.fingerprint_label = QLabel(f"{FINGERPRINT_PREFIX}{line.short_fingerprint}", self)
        self.fingerprint_label.setProperty("tone", "fingerprint")
        self.fingerprint_label.setWordWrap(True)
        self.fingerprint_label.setToolTip(line.fingerprint)
        self.fingerprint_label.setAccessibleName(f"{FINGERPRINT_PREFIX}{line.fingerprint}")
        self.fingerprint_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.raw_button = QPushButton(RAW_RESPONSE_TEXT, self)
        self.raw_button.setProperty("compact", True)
        self.raw_button.setAccessibleName(
            f"{RAW_RESPONSE_TEXT} {line.source_name} du {line.written_date}"
        )
        self.raw_button.clicked.connect(lambda: self.raw_requested.emit(line.response_identifier))
        first = FlowLayout(horizontal_spacing=8, vertical_spacing=2)
        first.addWidget(self.name_label)
        first.addWidget(self.date_label)
        first.addWidget(self.raw_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(2)
        layout.addLayout(first)
        layout.addWidget(self.fingerprint_label)


class EntitySheet(QScrollArea):
    entity_chosen = Signal(str)
    expansion_requested = Signal(str, str, int, bool)
    raw_requested = Signal(int)
    copied = Signal(str)
    notices_refresh_requested = Signal(str, str)
    decision_withdrawal_requested = Signal(object, object)
    freeze_withdrawal_requested = Signal(str, int, str)
    expandable_changed = Signal(bool)
    note_edited = Signal(str, str)
    tag_added = Signal(str, str)
    tag_removed = Signal(str, str)
    verdict_changed = Signal(str, object, str)

    def __init__(
        self,
        icon_factory: IconFactory,
        parent: QWidget | None = None,
        open_url: Callable[[QUrl], object] = QDesktopServices.openUrl,
    ) -> None:
        super().__init__(parent)
        self.icon_factory = icon_factory
        self.open_url = open_url
        self.setObjectName("entitySheet")
        self.setAccessibleName(SHEET_ACCESSIBLE_NAME)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details: EntityDetails | None = None
        self.running: set[str] = set()
        self.timeline: NoticeTimeline | None = None
        self.refresh_button: QPushButton | None = None
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.chips: list[ReferenceChip] = []
        self.signal_cards: list[SignalCardView] = []
        self.link_rows: list[LinkRow] = []
        self.decision_rows: list[DecisionRow] = []
        self.freeze_rows: list[FreezeRow] = []
        self.source_rows: list[SourceRow] = []
        self.finance_table: FinanceTable | None = None
        self.section_titles: list[SectionTitle] = []
        self.note_editor: NoteEditor | None = None
        self.note_title: SectionTitle | None = None
        self.tag_editor: TagEditor | None = None
        self.tag_title: SectionTitle | None = None
        self.verdict_editor: VerdictEditor | None = None
        self.verdict_title: SectionTitle | None = None
        self.known_tags: tuple[Tag, ...] = ()
        self.show_details(None)

    def reference_chip(self, reference: Reference, parent: QWidget) -> ReferenceChip:
        chip = ReferenceChip(reference, parent)
        chip.add_swatch(KindSwatch(reference.kind, self.icon_factory.colours_provider, chip))
        chip.chosen.connect(self.entity_chosen)
        self.chips.append(chip)

        return chip

    def show_details(self, details: EntityDetails | None) -> None:
        if details is not None and self.only_annotations_differ(details):
            before = self.details
            self.details = details

            if before is not None and details.tags != before.tags:
                self.show_tags(details.tags)

            if before is not None and details.verdict != before.verdict:
                self.show_verdict(details.verdict)

            return
        kept_text = self.kept_note_text(details)
        self.flush_note()
        self.details = details
        previous = self.takeWidget()

        if previous is not None:
            previous.deleteLater()
        self.content = QWidget()
        self.content.setObjectName("entitySheetContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(16, 16, 16, 16)
        self.content_layout.setSpacing(4)
        self.chips = []
        self.signal_cards = []
        self.link_rows = []
        self.decision_rows = []
        self.freeze_rows = []
        self.source_rows = []
        self.finance_table = None
        self.section_titles = []
        self.timeline = None
        self.refresh_button = None
        self.note_editor = None
        self.tag_editor = None
        self.verdict_editor = None

        if details is None:
            self.empty_label = wrapped_label(EMPTY_TEXT, "faint", self.content)
            self.content_layout.addWidget(self.empty_label)
        else:
            self.add_head(details)
            self.add_freezes(details)
            self.add_signals(details)
            self.add_verdict(details)
            self.add_note(details, kept_text)
            self.add_tags(details)
            self.add_finances(details)
            self.add_notices(details)
            self.add_links(details)
            self.add_decisions(details)
            self.add_sources(details)
        self.content_layout.addStretch(1)
        self.setWidget(self.content)
        place_after(self, self.content)
        self.show_running(self.running)

    def add_head(self, details: EntityDetails) -> None:
        kicker = FlowLayout(horizontal_spacing=6, vertical_spacing=4)
        kind = QFrame(self.content)
        kind.setObjectName("kindBadge")
        kind_layout = QHBoxLayout(kind)
        kind_layout.setContentsMargins(7, 1, 7, 1)
        kind_layout.setSpacing(5)
        kind_layout.addWidget(KindSwatch(details.kind, self.icon_factory.colours_provider, kind))
        self.kind_label = QLabel(details.kind_label, kind)
        self.kind_label.setProperty("tone", "badge-text")
        kind_layout.addWidget(self.kind_label)
        kicker.addWidget(kind)
        self.badge_labels = [
            badge(item.text, item.tone.value, self.content) for item in details.badges
        ]

        for label in self.badge_labels:
            kicker.addWidget(label)
        self.content_layout.addLayout(kicker)
        self.name_label = wrapped_label(details.name, "heading", self.content)
        self.name_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content_layout.addWidget(self.name_label)
        self.facts = QWidget(self.content)
        facts_layout = FlowLayout(self.facts, horizontal_spacing=12, vertical_spacing=2)
        self.fact_labels = []

        for fact in details.facts:
            label = QLabel(fact, self.facts)
            label.setProperty("tone", "muted")
            self.fact_labels.append(label)
            facts_layout.addWidget(label)
        self.facts.setVisible(bool(details.facts))
        self.content_layout.addWidget(self.facts)
        self.add_actions(details)
        self.expanded_label = wrapped_label(details.expanded_on, "faint", self.content)
        self.expanded_label.setVisible(details.expanded)
        self.content_layout.addWidget(self.expanded_label)

    def add_actions(self, details: EntityDetails) -> None:
        actions = FlowLayout(horizontal_spacing=6, vertical_spacing=6)
        actions.setContentsMargins(0, 10, 0, 2)
        self.expand_button = ExpandButton(self.content)
        self.expand_button.setObjectName("expandButton")
        self.expand_button.setText(EXPAND_AGAIN_TEXT if details.expanded else EXPAND_TEXT)
        self.expand_button.setAccessibleName(self.expand_button.text())
        self.expand_button.setAccessibleDescription(DEPTH_MENU_HINT)
        self.expand_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.expand_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.depth_menu = QMenu(self.expand_button)
        self.depth_menu.setAccessibleName(DEPTH_MENU_ACCESSIBLE_NAME)

        for depth in range(MINIMUM_DEPTH, MAXIMUM_DEPTH + 1):
            action = self.depth_menu.addAction(DEPTH_TEXT.format(depth=depth))
            action.triggered.connect(lambda _checked=False, chosen=depth: self.expand(chosen))
        self.expand_button.setMenu(self.depth_menu)
        self.expand_button.clicked.connect(lambda: self.expand(MINIMUM_DEPTH))
        self.expand_button.setVisible(details.expandable)
        self.directory_button = QPushButton(
            self.icon_factory.icon("external"), DIRECTORY_TEXT, self.content
        )
        self.directory_button.setProperty("compact", True)
        self.directory_button.setToolTip(DIRECTORY_TOOLTIP)
        self.directory_button.setVisible(bool(details.directory_url))
        self.directory_button.clicked.connect(self.open_directory)
        self.copy_button = QPushButton(
            self.icon_factory.icon("copy"), details.copy_label, self.content
        )
        self.copy_button.setProperty("compact", True)
        self.copy_button.setProperty("variant", "subtle")
        self.copy_button.clicked.connect(self.copy)

        for widget in (self.expand_button, self.directory_button, self.copy_button):
            actions.addWidget(widget)
        self.content_layout.addLayout(actions)

    def add_section_title(self, title: str, count: str) -> None:
        section_title = SectionTitle(title, count, self.content)
        self.section_titles.append(section_title)
        self.content_layout.addWidget(section_title)

    def add_freezes(self, details: EntityDetails) -> None:
        if not details.freezes:
            return
        self.add_section_title(FREEZES_TITLE, str(len(details.freezes)))

        for line in details.freezes:
            row = FreezeRow(line, self)
            row.withdrawal_requested.connect(self.freeze_withdrawal_requested)
            row.record_requested.connect(lambda url: self.open_url(QUrl(url)))
            self.freeze_rows.append(row)
            self.content_layout.addWidget(row)

    def add_signals(self, details: EntityDetails) -> None:
        if not details.signals:
            return
        self.add_section_title(SIGNALS_TITLE, str(len(details.signals)))

        for card in details.signals:
            view = SignalCardView(card, self)
            self.signal_cards.append(view)
            self.content_layout.addWidget(view)

    def add_note(self, details: EntityDetails, kept_text: str | None) -> None:
        self.add_section_title(NOTES_TITLE, note_count(details.note))
        self.note_title = self.section_titles[-1]
        self.note_editor = NoteEditor(details.identifier, details.name, details.note, self.content)

        if kept_text is not None:
            self.note_editor.keep_text(kept_text)
        self.note_editor.edited.connect(self.note_edited)
        self.content_layout.addWidget(self.note_editor)

    def add_verdict(self, details: EntityDetails) -> None:
        self.add_section_title(VERDICT_TITLE, verdict_count(details.verdict))
        self.verdict_title = self.section_titles[-1]
        self.verdict_editor = VerdictEditor(
            details.identifier, details.name, details.verdict, self.content
        )
        self.verdict_editor.changed.connect(self.verdict_changed)
        self.content_layout.addWidget(self.verdict_editor)

    def show_verdict(self, verdict: EntityVerdict | None) -> None:
        editor, title = self.verdict_editor, self.verdict_title

        if editor is not None and title is not None:
            editor.show_verdict(verdict)
            title.show_count(verdict_count(verdict))

    def add_tags(self, details: EntityDetails) -> None:
        self.add_section_title(TAGS_TITLE, str(len(details.tags)))
        self.tag_title = self.section_titles[-1]
        self.tag_editor = TagEditor(
            details.identifier, details.name, details.tags, self.known_tags, self.content
        )
        self.tag_editor.added.connect(self.tag_added)
        self.tag_editor.removed.connect(self.tag_removed)
        self.content_layout.addWidget(self.tag_editor)

    def only_annotations_differ(self, details: EntityDetails) -> bool:
        if self.details is None:
            return False
        previous = self.details
        kept = replace(details, note=previous.note, tags=previous.tags, verdict=previous.verdict)

        return kept == previous

    def show_tags(self, tags: tuple[Tag, ...]) -> None:
        editor, title = self.tag_editor, self.tag_title

        if editor is not None and title is not None:
            editor.show_tags(tags, self.known_tags)
            title.show_count(str(len(tags)))
            place_after(self, self.content)

    def show_known_tags(self, known: tuple[Tag, ...]) -> None:
        self.known_tags = known

        if self.details is not None:
            self.show_tags(self.details.tags)

    def kept_note_text(self, details: EntityDetails | None) -> str | None:
        editor = self.note_editor

        if details is None or editor is None or editor.identifier != details.identifier:
            return None

        return editor.text()

    def flush_note(self) -> None:
        if self.note_editor is not None:
            self.note_editor.flush()

    def show_saved_note(self, identifier: str, note: EntityNote | None) -> None:
        editor, title = self.note_editor, self.note_title

        if editor is not None and title is not None and editor.identifier == identifier:
            editor.show_saved(note)
            title.show_count(note_count(note))

    def add_finances(self, details: EntityDetails) -> None:
        if details.finances is None:
            return
        years = details.finances.years
        count = counted(len(years), "exercice", "exercices") if years else NO_YEAR_COUNT_TEXT
        self.add_section_title(FINANCES_TITLE, count)
        self.finance_table = FinanceTable(details.finances, self)
        self.content_layout.addWidget(self.finance_table)

    def add_notices(self, details: EntityDetails) -> None:
        if not details.has_notices:
            return
        self.refresh_button = QPushButton(
            self.icon_factory.icon("refresh"), REFRESH_NOTICES_TEXT, self.content
        )
        self.refresh_button.setProperty("variant", "link")
        self.refresh_button.setProperty("compact", True)
        self.refresh_button.setAccessibleName(f"Rafraîchir les annonces de {details.name}")
        self.refresh_button.clicked.connect(self.refresh_notices)
        section_title = SectionTitle(
            NOTICES_TITLE, str(len(details.notices)), self.content, self.refresh_button
        )
        self.section_titles.append(section_title)
        self.content_layout.addWidget(section_title)
        self.timeline = NoticeTimeline(
            details.notices, self.icon_factory.colours_provider, self.content
        )
        self.timeline.link_requested.connect(lambda url: self.open_url(QUrl(url)))
        self.timeline.raw_requested.connect(self.raw_requested)
        self.content_layout.addWidget(self.timeline)

    def refresh_notices(self) -> None:
        if self.details is not None:
            self.notices_refresh_requested.emit(self.details.identifier, self.details.name)

    def show_running(self, running: set[str]) -> None:
        self.running = set(running)
        busy = self.details is not None and self.details.identifier in self.running

        if self.details is not None:
            self.expand_button.setEnabled(not busy)

        if self.refresh_button is not None:
            self.refresh_button.setEnabled(not busy)
        self.expandable_changed.emit(self.can_expand())

    def can_expand(self) -> bool:
        if self.details is None or not self.details.expandable:
            return False

        return self.details.identifier not in self.running

    def add_links(self, details: EntityDetails) -> None:
        if not details.links:
            return
        self.add_section_title(LINKS_TITLE, str(len(details.links)))

        for line in details.links:
            row = LinkRow(line, self)
            self.link_rows.append(row)
            self.content_layout.addWidget(row)

    def add_decisions(self, details: EntityDetails) -> None:
        if not details.decisions:
            return
        self.add_section_title(DECISIONS_TITLE, str(len(details.decisions)))

        for line in details.decisions:
            row = DecisionRow(line, self)
            row.withdrawal_requested.connect(self.decision_withdrawal_requested)
            self.decision_rows.append(row)
            self.content_layout.addWidget(row)

    def add_sources(self, details: EntityDetails) -> None:
        if not details.sources:
            return
        self.add_section_title(SOURCES_TITLE, counted(len(details.sources), "réponse", "réponses"))

        for line in details.sources:
            row = SourceRow(line, self.content)
            row.raw_requested.connect(self.raw_requested)
            self.source_rows.append(row)
            self.content_layout.addWidget(row)

    def expand(self, depth: int) -> None:
        if self.details is None:
            return
        self.expansion_requested.emit(
            self.details.identifier, self.details.name, depth, self.details.expanded
        )

    def open_directory(self) -> None:
        if self.details is not None and self.details.directory_url:
            self.open_url(QUrl(self.details.directory_url))

    def copy(self) -> None:
        if self.details is None:
            return
        clipboard = QGuiApplication.clipboard()
        clipboard.setText(self.details.copy_value)
        self.copied.emit(COPIED_MESSAGE.format(value=self.details.copy_value))
