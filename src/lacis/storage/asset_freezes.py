import json
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from lacis.collectors.freeze_records import (
    FrozenRecord,
    frozen_record,
    published_record,
    published_register,
    search_keys,
)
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


def index_records(connection: sqlite3.Connection, records: Sequence[object]) -> None:
    connection.execute("DELETE FROM asset_freeze_search_key")
    connection.execute("DELETE FROM asset_freeze_record")

    for data in records:
        record = frozen_record(data)

        if record is None:
            continue
        connection.execute(
            "INSERT OR REPLACE INTO asset_freeze_record (identifier, record) VALUES (?, ?)",
            (record.identifier, record.published),
        )
        connection.executemany(
            """
            INSERT OR IGNORE INTO asset_freeze_search_key (search_key, record_identifier)
            VALUES (?, ?)
            """,
            [(key, record.identifier) for key in sorted(search_keys(record))],
        )


def kept_records(connection: sqlite3.Connection) -> tuple[object, ...]:
    row = connection.execute(
        """
        SELECT body FROM response
        JOIN asset_freeze_publication ON asset_freeze_publication.response_identifier = (
            response.identifier
        )
        """
    ).fetchone()

    if row is None:
        return ()
    (body,) = row
    register = published_register(body.encode("utf-8") if isinstance(body, str) else bytes(body))

    return () if register is None else register.records


def create_record_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE asset_freeze_record (
            identifier INTEGER PRIMARY KEY,
            record TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE asset_freeze_search_key (
            search_key TEXT NOT NULL,
            record_identifier INTEGER NOT NULL REFERENCES asset_freeze_record (identifier),
            PRIMARY KEY (search_key, record_identifier)
        )
        """
    )
    index_records(connection, kept_records(connection))


ASSET_FREEZE_MIGRATIONS: tuple[Migration, ...] = (
    create_response_table,
    create_collection_log_table,
    create_publication_table,
    create_record_tables,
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
        self, published_at: datetime, records: Sequence[object], response: ResponseSummary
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
                (published_at.isoformat(), len(records), response.identifier),
            )

            if previous is not None and previous.response.identifier != response.identifier:
                self.forget_response(previous.response.identifier)
            index_records(self.connection, records)

        return LocalCopy(published_at, len(records), response)

    def forget_response(self, identifier: int) -> None:
        self.connection.execute(
            "UPDATE collection_log SET response_identifier = NULL WHERE response_identifier = ?",
            (identifier,),
        )
        self.connection.execute("DELETE FROM response WHERE identifier = ?", (identifier,))

    def records_found(self, keys: Iterable[str]) -> dict[str, tuple[FrozenRecord, ...]]:
        rows = self.connection.execute(
            """
            SELECT search_key, identifier, record FROM asset_freeze_search_key
            JOIN asset_freeze_record ON asset_freeze_record.identifier = record_identifier
            WHERE search_key IN (SELECT value FROM json_each(?))
            ORDER BY search_key, identifier
            """,
            (json.dumps(sorted(set(keys))),),
        ).fetchall()
        parsed: dict[int, FrozenRecord | None] = {}
        found: dict[str, list[FrozenRecord]] = {}

        for key, identifier, text in rows:
            if identifier not in parsed:
                parsed[identifier] = published_record(text)
            record = parsed[identifier]

            if record is not None:
                found.setdefault(key, []).append(record)

        return {key: tuple(records) for key, records in found.items()}
