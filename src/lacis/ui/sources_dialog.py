from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lacis.collectors.asset_freezes import RegisterUpdate, UpdateOutcome, copy_age
from lacis.collectors.environment import CollectionEnvironment
from lacis.details import written_moment
from lacis.register_update import RegisterUpdateJob, local_copy_at
from lacis.signals.facts import counted
from lacis.storage.asset_freezes import LocalCopy, asset_freezes_path
from lacis.ui.announcements import POLITE, announce

WINDOW_TITLE = "Sources"
ASSET_FREEZES_TITLE = "Registre national des gels"
ASSET_FREEZES_DESCRIPTION = (
    "La Direction générale du Trésor y recense les personnes, entités et navires visés par une "
    "mesure de gel des avoirs en France. Lacis en garde une copie sur votre ordinateur, pour "
    "vérifier vos enquêtes sans envoyer aucun nom."
)
NO_COPY_TEXT = "Aucune copie locale\u00a0: mettez le registre à jour pour en télécharger une."
UPDATE_TEXT = "&Mettre à jour"
UPDATE_ACCESSIBLE_NAME = "Mettre à jour le registre national des gels"
UPDATING_TEXT = "Mise à jour…"
UPDATED_TEXT = "Nouvelle publication du registre téléchargée."
UNCHANGED_TEXT = "Le registre est à jour\u00a0: aucune nouvelle publication."
CLOSE_TEXT = "Fermer"
FINGERPRINT_LENGTH = 8


def copy_text(local_copy: LocalCopy | None, today: date) -> str:
    if local_copy is None:
        return NO_COPY_TEXT
    records = counted(local_copy.record_count, "fiche", "fiches")

    return f"Copie locale {copy_age(local_copy, today)}\u00a0: {records}."


def download_text(local_copy: LocalCopy | None) -> str:
    if local_copy is None:
        return ""
    response = local_copy.response
    fingerprint = response.fingerprint
    short = f"{fingerprint[:FINGERPRINT_LENGTH]}…{fingerprint[-FINGERPRINT_LENGTH:]}"

    return f"Téléchargée le {written_moment(response.collected_at)}, empreinte SHA-256 {short}"


def update_text(update: RegisterUpdate) -> str:
    if update.outcome is UpdateOutcome.UPDATED:
        return UPDATED_TEXT

    if update.outcome is UpdateOutcome.UNCHANGED:
        return UNCHANGED_TEXT

    return update.failure


class SourcesDialog(QDialog):
    def __init__(
        self, today: Callable[[], date] = date.today, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.today = today
        self.setWindowTitle(WINDOW_TITLE)
        self.setMinimumWidth(480)
        self.title_label = QLabel(ASSET_FREEZES_TITLE, self)
        self.title_label.setProperty("tone", "heading")
        self.description_label = QLabel(ASSET_FREEZES_DESCRIPTION, self)
        self.description_label.setWordWrap(True)
        self.copy_label = QLabel(self)
        self.copy_label.setWordWrap(True)
        self.download_label = QLabel(self)
        self.download_label.setProperty("tone", "muted")
        self.download_label.setWordWrap(True)
        self.download_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        self.update_button = QPushButton(UPDATE_TEXT, self)
        self.update_button.setAccessibleName(UPDATE_ACCESSIBLE_NAME)
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.update_button, QDialogButtonBox.ButtonRole.ActionRole)
        close_button = self.button_box.addButton(QDialogButtonBox.StandardButton.Close)
        close_button.setText(CLOSE_TEXT)
        self.button_box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 16)
        layout.setSpacing(8)

        for widget in (
            self.title_label,
            self.description_label,
            self.copy_label,
            self.download_label,
            self.status_label,
        ):
            layout.addWidget(widget)
        layout.addSpacing(8)
        layout.addWidget(self.button_box)
        self.show_local_copy(None)

    def show_local_copy(self, local_copy: LocalCopy | None) -> None:
        self.copy_label.setText(copy_text(local_copy, self.today()))
        self.download_label.setText(download_text(local_copy))
        self.download_label.setVisible(local_copy is not None)

        if local_copy is not None:
            self.download_label.setToolTip(local_copy.response.fingerprint)

    def show_running(self, running: bool) -> None:
        self.update_button.setEnabled(not running)
        self.update_button.setText(UPDATING_TEXT if running else UPDATE_TEXT)

    def show_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))
        announce(self.status_label, text, POLITE)

    def show_update(self, update: RegisterUpdate) -> None:
        self.show_running(False)
        self.show_local_copy(update.local_copy)
        self.show_status(update_text(update))

    def show_failure(self, message: str) -> None:
        self.show_running(False)
        self.show_status(message)


class SourcesController(QObject):
    register_updated = Signal()

    def __init__(
        self,
        environment: CollectionEnvironment,
        path: Callable[[], Path] = asset_freezes_path,
        today: Callable[[], date] = date.today,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.environment = environment
        self.path = path
        self.today = today
        self.dialog: SourcesDialog | None = None
        self.job: RegisterUpdateJob | None = None

    def open(self, parent: QWidget) -> SourcesDialog:
        if self.dialog is None:
            self.dialog = SourcesDialog(self.today, parent)
            self.dialog.update_button.clicked.connect(self.start_update)
        self.dialog.show_local_copy(local_copy_at(self.path()))
        self.dialog.show_running(self.job is not None)
        self.dialog.open()

        return self.dialog

    def start_update(self) -> None:
        if self.job is not None:
            return
        self.job = RegisterUpdateJob(self.environment, self.path(), self.today, self)
        self.job.succeeded.connect(self.finish_update)
        self.job.failed.connect(self.fail_update)
        self.show_running(True)
        self.job.start()

    def show_running(self, running: bool) -> None:
        if self.dialog is not None:
            self.dialog.show_running(running)

    def finish_update(self, update: RegisterUpdate) -> None:
        self.job = None

        if self.dialog is not None:
            self.dialog.show_update(update)

        if update.outcome is UpdateOutcome.UPDATED:
            self.register_updated.emit()

    def stop(self) -> None:
        if self.job is not None:
            self.job.wait()

    def fail_update(self, message: str) -> None:
        self.job = None

        if self.dialog is not None:
            self.dialog.show_failure(message)
