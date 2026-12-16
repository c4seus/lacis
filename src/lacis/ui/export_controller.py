from collections.abc import Callable
from datetime import UTC, datetime

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QDialog, QWidget

from lacis.exports.formats import export_format
from lacis.exports.json_export import ExportScope
from lacis.exports.report import ReportBuilder, ReportContent
from lacis.exports.sections import ALL_REPORT_SECTIONS, ReportSection
from lacis.overview import current_report
from lacis.storage.asset_freezes import asset_freezes_path
from lacis.storage.investigations import OpenInvestigation
from lacis.storage.locations import documents_directory
from lacis.ui.export_dialog import ExportDialog, ExportOffer, ExportRequest
from lacis.ui.investigation_access import FAILED, InvestigationAccess
from lacis.ui.investigation_page import InvestigationPage
from lacis.ui.menu_bar import MainMenuBar
from lacis.ui.notifications import NotificationArea, NotificationKind
from lacis.ui.report_preview import ReportPreview

EXPORTED_PREFIX = "Enquête exportée dans "
EXPORT_FAILED_PREFIX = "Impossible d'écrire l'export\u00a0: "


class ExportController(QObject):
    def __init__(
        self,
        window: QWidget,
        page: InvestigationPage,
        notification_area: NotificationArea,
        current_investigation: Callable[[], str | None],
        on_current_investigation: InvestigationAccess,
    ) -> None:
        super().__init__(window)
        self.window = window
        self.page = page
        self.notification_area = notification_area
        self.current_investigation = current_investigation
        self.on_current_investigation = on_current_investigation
        self.report_preview: ReportPreview | None = None

    def connect_menu(self, menu_bar: MainMenuBar) -> None:
        for key, action in menu_bar.export_actions.items():
            action.triggered.connect(lambda _checked, key=key: self.export_investigation(key))
        menu_bar.preview_report_action.triggered.connect(self.show_report_preview)
        self.page.graph_area.filter_chip.filter_changed.connect(self.refresh_report_preview)

    def shown_identifiers(self) -> frozenset[str] | None:
        graph_filter = self.page.graph_area.filter_chip.graph_filter

        if not graph_filter.is_active:
            return None

        return frozenset(graph_filter.shown_identifiers(self.page.drawing))

    def export_investigation(
        self,
        key: str,
        sections: frozenset[ReportSection] = ALL_REPORT_SECTIONS,
        filtered: bool = False,
    ) -> None:
        name = self.current_investigation()

        if name is None:
            return
        shown = self.shown_identifiers()
        offer = ExportOffer(
            name,
            documents_directory(),
            len(self.page.drawing.nodes),
            None if shown is None else len(shown),
            export_format(key),
            filtered,
        )
        request = self.ask_export(offer)

        if request is None:
            return
        scope = ExportScope(shown if request.filtered else None, sections)

        def write(opened: OpenInvestigation) -> None:
            report = current_report(opened.connection)
            request.export_format.write(
                opened, report, scope, request.destination, datetime.now(UTC)
            )

        try:
            written = self.on_current_investigation(write)
        except OSError as problem:
            message = f"{EXPORT_FAILED_PREFIX}{problem.strerror or problem}"
            self.notification_area.notify(message, NotificationKind.ERROR)

            return

        if written is FAILED:
            return
        message = f"{EXPORTED_PREFIX}{request.destination.name}."
        self.notification_area.notify(message, NotificationKind.SUCCESS)

    def ask_export(self, offer: ExportOffer) -> ExportRequest | None:
        dialog = ExportDialog(offer, self.window)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        return dialog.request()

    def show_report_preview(self) -> None:
        if self.current_investigation() is None:
            return

        if self.report_preview is None:
            preview = ReportPreview(self.window)
            preview.choice_changed.connect(self.refresh_report_preview)
            preview.export_requested.connect(self.export_from_preview)
            self.report_preview = preview
        self.report_preview.show()
        self.report_preview.raise_()
        self.report_preview.activateWindow()
        self.refresh_report_preview()

    def refresh_report_preview(self) -> None:
        preview = self.report_preview

        if preview is None or not preview.isVisible():
            return
        shown = self.shown_identifiers()
        filtered = preview.filtered() and shown is not None
        scope = ExportScope(shown if filtered else None, preview.chosen_sections())

        def build(opened: OpenInvestigation) -> ReportContent:
            builder = ReportBuilder(
                opened.connection, current_report(opened.connection), scope, asset_freezes_path()
            )

            return builder.content(opened.investigation, datetime.now(UTC))

        content = self.on_current_investigation(build)

        if content is FAILED:
            return
        total = len(self.page.drawing.nodes)
        preview.show_report(content, total, None if shown is None else len(shown))

    def export_from_preview(self, key: str) -> None:
        preview = self.report_preview

        if preview is not None:
            self.export_investigation(key, preview.chosen_sections(), preview.filtered())

    def forget_report_preview(self) -> None:
        preview = self.report_preview
        self.report_preview = None

        if preview is not None:
            preview.close()
            preview.deleteLater()
