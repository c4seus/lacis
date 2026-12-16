import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lacis.collectors.fictional_records import FictionalFreeze
from lacis.storage.asset_freezes import (
    ASSET_FREEZE_MIGRATIONS,
    AssetFreezeStore,
    NotARegisterResponseError,
    asset_freezes_path,
    open_asset_freezes,
)
from lacis.storage.collection_log import CollectionLog, LoggedRequest
from lacis.storage.investigations import connect
from lacis.storage.responses import (
    CollectedResponse,
    ResponseSource,
    ResponseStore,
    ResponseSummary,
)
from lacis.storage.schema import migrate

PUBLISHED_AT = datetime(2026, 12, 14, 13, 37, 56)
COLLECTED_AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
REGISTER_URL = (
    "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/"
    "derniere-publication-fichier-json"
)
THREE_RECORDS = tuple(
    freeze.record()
    for freeze in (
        FictionalFreeze(90001, "Personne physique", "EXEMPLE-FICTIF", "Jean"),
        FictionalFreeze(90002, "Personne morale", "SOCIÉTÉ EXEMPLE FICTIVE"),
        FictionalFreeze(90003, "Navire", "NAVIRE EXEMPLE FICTIF"),
    )
)
FOUR_RECORDS = (
    *THREE_RECORDS,
    FictionalFreeze(90004, "Personne physique", "MODÈLE-FICTIF", "Anne").record(),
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
        kept = AssetFreezeStore(connection).keep(PUBLISHED_AT, THREE_RECORDS, response)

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
    store.keep(PUBLISHED_AT, THREE_RECORDS, previous)
    newer = register_response(connection, COLLECTED_AT + timedelta(days=1))

    # WHEN
    store.keep(PUBLISHED_AT + timedelta(days=1), FOUR_RECORDS, newer)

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
    store.keep(PUBLISHED_AT, THREE_RECORDS, response)

    # WHEN
    store.keep(PUBLISHED_AT, THREE_RECORDS, response)

    # THEN
    assert ResponseStore(connection).summaries() == [response]


def test_a_response_of_another_source_is_not_kept_as_the_register(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    response = register_response(connection, source=ResponseSource.BODACC)

    # WHEN
    with pytest.raises(NotARegisterResponseError):
        AssetFreezeStore(connection).keep(PUBLISHED_AT, THREE_RECORDS, response)

    # THEN
    assert AssetFreezeStore(connection).local_copy() is None


def register_body(records: tuple[object, ...]) -> bytes:
    return json.dumps(
        {"Publications": {"DatePublication": "2026-12-14T13:37:56", "PublicationDetail": records}}
    ).encode()


def test_a_kept_register_finds_its_records_by_name_and_by_siren(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    company = FictionalFreeze(
        90005,
        "Personne morale",
        "NÉGOCE FICTIF",
        identifications=(("Numéro SIREN", "987 654 321"),),
    )
    AssetFreezeStore(connection).keep(
        PUBLISHED_AT, (*THREE_RECORDS, company.record()), register_response(connection)
    )

    # WHEN
    found = AssetFreezeStore(connection).records_found(
        ["personne:EXEMPLE", "personne:FICTIF", "entreprise:NEGOCE FICTIF", "siren:987654321"]
    )

    # THEN
    assert {key: [record.identifier for record in records] for key, records in found.items()} == {
        "personne:EXEMPLE": [90001],
        "personne:FICTIF": [90001],
        "entreprise:NEGOCE FICTIF": [90005],
        "siren:987654321": [90005],
    }
    assert found["personne:EXEMPLE"][0].first_names == ("Jean",)
    assert json.loads(found["siren:987654321"][0].published) == company.record()


def test_a_newer_register_replaces_the_records_that_are_found(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    store = AssetFreezeStore(connection)
    store.keep(PUBLISHED_AT, FOUR_RECORDS, register_response(connection))
    newer = register_response(connection, COLLECTED_AT + timedelta(days=1))

    # WHEN
    store.keep(PUBLISHED_AT + timedelta(days=1), THREE_RECORDS[:1], newer)

    # THEN
    found = store.records_found(["personne:EXEMPLE", "personne:MODELE"])
    assert list(found) == ["personne:EXEMPLE"]
    assert connection.execute("SELECT COUNT(*) FROM asset_freeze_record").fetchone() == (1,)


def test_unreadable_records_are_counted_but_never_found(connection: sqlite3.Connection) -> None:
    # GIVEN
    records = (
        *THREE_RECORDS,
        "texte",
        {"IdRegistre": True, "Nature": "Personne physique", "Nom": "EXEMPLE"},
        {"IdRegistre": 90010, "Nature": None, "Nom": "EXEMPLE"},
    )

    # WHEN
    local_copy = AssetFreezeStore(connection).keep(
        PUBLISHED_AT, records, register_response(connection)
    )

    # THEN
    found = AssetFreezeStore(connection).records_found(["personne:EXEMPLE"])
    assert local_copy.record_count == 6
    assert [record.identifier for record in found["personne:EXEMPLE"]] == [90001]


def test_a_record_that_can_no_longer_be_read_is_left_out(
    connection: sqlite3.Connection,
) -> None:
    # GIVEN
    store = AssetFreezeStore(connection)
    store.keep(PUBLISHED_AT, THREE_RECORDS, register_response(connection))
    connection.execute("UPDATE asset_freeze_record SET record = '{' WHERE identifier = 90001")

    # WHEN
    found = store.records_found(["personne:EXEMPLE", "entreprise:SOCIETE EXEMPLE FICTIVE"])

    # THEN
    assert list(found) == ["entreprise:SOCIETE EXEMPLE FICTIVE"]


def open_before_the_records(path: Path) -> sqlite3.Connection:
    connection = connect(path)
    migrate(connection, ASSET_FREEZE_MIGRATIONS[:3])

    return connection


@pytest.mark.parametrize("as_text", [False, True])
def test_a_copy_kept_before_the_records_were_indexed_is_indexed_on_opening(
    tmp_path: Path, as_text: bool
) -> None:
    # GIVEN
    path = tmp_path / "asset-freezes.sqlite"
    connection = open_before_the_records(path)
    response = ResponseStore(connection).save(
        CollectedResponse(
            ResponseSource.ASSET_FREEZES, REGISTER_URL, register_body(THREE_RECORDS), COLLECTED_AT
        )
    )

    with connection:
        connection.execute(
            """
            INSERT INTO asset_freeze_publication (published_at, record_count, response_identifier)
            VALUES (?, 3, ?)
            """,
            (PUBLISHED_AT.isoformat(), response.identifier),
        )

        if as_text:
            connection.execute("UPDATE response SET body = CAST(body AS TEXT)")
    connection.close()

    # WHEN
    with open_asset_freezes(path) as opened:
        found = AssetFreezeStore(opened).records_found(["personne:EXEMPLE"])

    # THEN
    assert [record.identifier for record in found["personne:EXEMPLE"]] == [90001]


@pytest.mark.parametrize("body", [b"{}", b"<html></html>"])
def test_an_unreadable_or_missing_copy_leaves_the_records_empty_on_opening(
    tmp_path: Path, body: bytes
) -> None:
    # GIVEN
    path = tmp_path / "asset-freezes.sqlite"
    connection = open_before_the_records(path)
    response = ResponseStore(connection).save(
        CollectedResponse(ResponseSource.ASSET_FREEZES, REGISTER_URL, body, COLLECTED_AT)
    )

    with connection:
        connection.execute(
            """
            INSERT INTO asset_freeze_publication (published_at, record_count, response_identifier)
            VALUES (?, 0, ?)
            """,
            (PUBLISHED_AT.isoformat(), response.identifier),
        )
    connection.close()
    empty = open_before_the_records(tmp_path / "empty.sqlite")
    empty.close()

    # WHEN
    with open_asset_freezes(path) as opened:
        counted = opened.execute("SELECT COUNT(*) FROM asset_freeze_record").fetchone()

    with open_asset_freezes(tmp_path / "empty.sqlite") as opened:
        nothing = opened.execute("SELECT COUNT(*) FROM asset_freeze_record").fetchone()

    # THEN
    assert counted == (0,)
    assert nothing == (0,)
