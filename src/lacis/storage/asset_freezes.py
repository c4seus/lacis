import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lacis.storage.investigations import connect
from lacis.storage.locations import data_directory
from lacis.storage.responses import (
    RESPONSE_SUMMARY_COLUMNS,
    ResponseSource,
    ResponseSummary,
    summary_from_row,
)
from lacis.storage.schema import (
    Migration,
    create_collection_log_table,
    create_response_table,
    migrate,
)

ASSET_FREEZES_FILE_NAME = "asset-freezes.sqlite"


class NotARegisterResponseError(ValueError):
    pass


def asset_freezes_path() -> Path:
    return data_directory() / ASSET_FREEZES_FILE_NAME


def create_publication_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE asset_freeze_publication (
            published_at TEXT NOT NULL,
            record_count INTEGER NOT NULL,
            response_identifier INTEGER NOT NULL REFERENCES response (identifier)
        )
        """
    )


ASSET_FREEZE_MIGRATIONS: tuple[Migration, ...] = (
    create_response_table,
    create_collection_log_table,
    create_publication_table,
)


@contextmanager
def open_asset_freezes(path: Path) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(path)

    try:
        migrate(connection, ASSET_FREEZE_MIGRATIONS)
        yield connection
    finally:
        connection.close()


@dataclass(frozen=True)
class LocalCopy:
    published_at: datetime
    record_count: int
    response: ResponseSummary


class AssetFreezeStore:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def local_copy(self) -> LocalCopy | None:
        row = self.connection.execute(
            f"""
            SELECT published_at, record_count, {RESPONSE_SUMMARY_COLUMNS}
            FROM asset_freeze_publication
            JOIN response ON response.identifier = asset_freeze_publication.response_identifier
            """
        ).fetchone()

        if row is None:
            return None
        published_at, record_count, *summary = row

        return LocalCopy(
            datetime.fromisoformat(published_at), record_count, summary_from_row(tuple(summary))
        )

    def keep(
        self, published_at: datetime, record_count: int, response: ResponseSummary
    ) -> LocalCopy:
        if response.source is not ResponseSource.ASSET_FREEZES:
            raise NotARegisterResponseError(response.source)
        previous = self.local_copy()

        with self.connection:
            self.connection.execute("DELETE FROM asset_freeze_publication")
            self.connection.execute(
                """
                INSERT INTO asset_freeze_publication
                    (published_at, record_count, response_identifier)
                VALUES (?, ?, ?)
                """,
                (published_at.isoformat(), record_count, response.identifier),
            )

            if previous is not None and previous.response.identifier != response.identifier:
                self.forget_response(previous.response.identifier)

        return LocalCopy(published_at, record_count, response)

    def forget_response(self, identifier: int) -> None:
        self.connection.execute(
            "UPDATE collection_log SET response_identifier = NULL WHERE response_identifier = ?",
            (identifier,),
        )
        self.connection.execute("DELETE FROM response WHERE identifier = ?", (identifier,))
