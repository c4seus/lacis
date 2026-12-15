import logging
import threading
from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from lacis.collectors.asset_freezes import AssetFreezeRegister, update_register
from lacis.collectors.environment import CollectionEnvironment
from lacis.collectors.http_client import COLLECTORS_LOGGER_NAME, CollectorHttpClient
from lacis.storage.asset_freezes import AssetFreezeStore, LocalCopy, open_asset_freezes
from lacis.storage.collection_log import CollectionLog
from lacis.storage.responses import ResponseStore

UNEXPECTED_UPDATE_MESSAGE = (
    "La mise à jour du registre s'est arrêtée sur une erreur inattendue. Le journal de Lacis "
    "en donne le détail."
)
register_lock = threading.Lock()


def local_copy_at(path: Path) -> LocalCopy | None:
    if not path.exists():
        return None

    with open_asset_freezes(path) as connection:
        return AssetFreezeStore(connection).local_copy()


class RegisterUpdateJob(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        environment: CollectionEnvironment,
        path: Path,
        today: Callable[[], date] = date.today,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.environment = environment
        self.path = path
        self.today = today
        self.worker_thread = threading.Thread(
            target=self.run, name="lacis-register-update", daemon=True
        )

    def start(self) -> None:
        self.worker_thread.start()

    def wait(self) -> None:
        if self.worker_thread.is_alive():
            self.worker_thread.join()

    def run(self) -> None:
        try:
            with register_lock, open_asset_freezes(self.path) as connection:
                http_client = CollectorHttpClient(
                    ResponseStore(connection),
                    CollectionLog(connection),
                    self.environment.transport,
                    self.environment.timing,
                )

                try:
                    update = update_register(
                        AssetFreezeRegister(http_client),
                        AssetFreezeStore(connection),
                        self.today(),
                    )
                finally:
                    http_client.close()
        except Exception:
            logging.getLogger(COLLECTORS_LOGGER_NAME).exception("Register update failed")
            self.failed.emit(UNEXPECTED_UPDATE_MESSAGE)
        else:
            self.succeeded.emit(update)
