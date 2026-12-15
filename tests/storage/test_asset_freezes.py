import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lacis.storage.asset_freezes import (
    AssetFreezeStore,
    NotARegisterResponseError,
    asset_freezes_path,
    open_asset_freezes,
)
from lacis.storage.collection_log import CollectionLog, LoggedRequest
from lacis.storage.responses import (
    CollectedResponse,
    ResponseSource,
    ResponseStore,
    ResponseSummary,
)

PUBLISHED_AT = datetime(2026, 12, 14, 13, 37, 56)
COLLECTED_AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
REGISTER_URL = (
    "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/"
    "derniere-publication-fichier-json"
)


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with open_asset_freezes(tmp_path / "asset-freezes.sqlite") as opened:
        yield opened


def register_response(
    connection: sqlite3.Connection,
    collected_at: datetime = COLLECTED_AT,
    source: ResponseSource = ResponseSource.ASSET_FREEZES,
) -> ResponseSummary:
    return ResponseStore(connection).save(
        CollectedResponse(source, REGISTER_URL, collected_at.isoformat().encode(), collected_at)
    )


def test_the_register_is_kept_in_the_data_directory(isolated_data_directory: Path) -> None:
    # WHEN
    path = asset_freezes_path()

    # THEN
    assert path.parent == isolated_data_directory
    assert path.name == "asset-freezes.sqlite"


def test_a_new_store_has_no_local_copy(connection: sqlite3.Connection) -> None:
    # WHEN
    local_copy = AssetFreezeStore(connection).local_copy()

    # THEN
    assert local_copy is None


def test_a_register_is_kept_with_its_publication_date_and_raw_response(
    tmp_path: Path,
) -> None:
    # GIVEN
    path = tmp_path / "donnees" / "asset-freezes.sqlite"

    with open_asset_freezes(path) as connection:
        response = register_response(connection)
        kept = AssetFreezeStore(connection).keep(PUBLISHED_AT, 3, response)

    # WHEN
    with open_asset_freezes(path) as connection:
        local_copy = AssetFreezeStore(connection).local_copy()
        body = ResponseStore(connection).read(response.identifier).body

    # THEN
    assert local_copy == kept
    assert local_copy is not None
    assert local_copy.published_at == PUBLISHED_AT
    assert local_copy.record_count == 3
    assert local_copy.response == response
    assert body == COLLECTED_AT.isoformat().encode()


def test_a_newer_register_replaces_the_previous_copy_and_its_response(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    store = AssetFreezeStore(connection)
    previous = register_response(connection)
    CollectionLog(connection).record(
        LoggedRequest(
            COLLECTED_AT,
            ResponseSource.ASSET_FREEZES,
            REGISTER_URL,
            200,
            timedelta(seconds=2),
            response_identifier=previous.identifier,
        )
    )
    store.keep(PUBLISHED_AT, 3, previous)
    newer = register_response(connection, COLLECTED_AT + timedelta(days=1))

    # WHEN
    store.keep(PUBLISHED_AT + timedelta(days=1), 4, newer)

    # THEN
    local_copy = store.local_copy()
    assert local_copy is not None
    assert local_copy.response == newer
    assert local_copy.record_count == 4
    assert ResponseStore(connection).summaries() == [newer]
    [entry] = CollectionLog(connection).entries()
    assert entry.request.response_identifier is None


def test_keeping_the_same_response_again_keeps_it(connection: sqlite3.Connection) -> None:
    # GIVEN
    store = AssetFreezeStore(connection)
    response = register_response(connection)
    store.keep(PUBLISHED_AT, 3, response)

    # WHEN
    store.keep(PUBLISHED_AT, 3, response)

    # THEN
    assert ResponseStore(connection).summaries() == [response]


def test_a_response_of_another_source_is_not_kept_as_the_register(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    response = register_response(connection, source=ResponseSource.BODACC)

    # WHEN
    with pytest.raises(NotARegisterResponseError):
        AssetFreezeStore(connection).keep(PUBLISHED_AT, 3, response)

    # THEN
    assert AssetFreezeStore(connection).local_copy() is None
