import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from investigation_builder import InvestigationBuilder
from lacis.storage.errors import NewerInvestigationError
from lacis.storage.homonym_decisions import HomonymDecisionStore
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.notices import CollectedNotice, NoticeFamily, NoticeStore, OfficeTransfer
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore
from lacis.storage.schema import (
    MIGRATIONS,
    NewerSchemaError,
    create_investigation_table,
    migrate,
    reread_office_transfers,
    schema_version,
)

COLLECTED_AT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
PUBLISHED_ON = date(2025, 3, 4)
STORED_TRANSFERS = {
    "A202500000001": OfficeTransfer("Italie", PUBLISHED_ON, effective_date_stated=False),
    "A202500000002": OfficeTransfer("Belgique", PUBLISHED_ON, effective_date_stated=False),
    "A202500000003": OfficeTransfer("Italie", PUBLISHED_ON, effective_date_stated=False),
}
NEW_ADDRESSES = {
    "A202500000001": "au 12 rue d'Italie, 13100 Aix-en-Provence",
    "A202500000002": "au 1 rue de la Loi, 1000 Bruxelles (Belgique)",
}


def add_note_table(connection: sqlite3.Connection) -> None:
    connection.execute("CREATE TABLE note (text TEXT NOT NULL)")


def fail_after_creating_a_table(connection: sqlite3.Connection) -> None:
    connection.execute("CREATE TABLE half_done (value TEXT)")
    raise RuntimeError("migration failed")


def table_names(database_path: Path) -> set[str]:
    connection = sqlite3.connect(database_path)

    try:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")

        return {name for (name,) in rows}
    finally:
        connection.close()


def stored_version(database_path: Path) -> int:
    connection = sqlite3.connect(database_path)

    try:
        return schema_version(connection)
    finally:
        connection.close()


def test_a_new_investigation_has_the_current_schema_version(tmp_path: Path) -> None:
    # WHEN
    investigation = InvestigationLibrary(tmp_path).create("faux-plombiers-31", "")

    # THEN
    assert stored_version(investigation.database_path) == len(MIGRATIONS)


def test_an_empty_database_gets_every_migration(tmp_path: Path) -> None:
    # GIVEN
    connection = sqlite3.connect(tmp_path / "empty.sqlite3", autocommit=False)

    # WHEN
    try:
        migrate(connection, [create_investigation_table, add_note_table])
        version = schema_version(connection)
    finally:
        connection.close()

    # THEN
    assert version == 2
    assert {"investigation", "note"} <= table_names(tmp_path / "empty.sqlite3")


def test_an_older_investigation_opens_after_migration(tmp_path: Path) -> None:
    # GIVEN
    InvestigationLibrary(tmp_path, migrations=[create_investigation_table]).create(
        "ancienne", "Une question"
    )
    newer_library = InvestigationLibrary(
        tmp_path, migrations=[create_investigation_table, add_note_table]
    )

    # WHEN
    with newer_library.open("ancienne") as opened:
        question = opened.investigation.question
        version = schema_version(opened.connection)

    # THEN
    assert question == "Une question"
    assert version == 2
    assert "note" in table_names(tmp_path / "ancienne" / "investigation.sqlite3")


def test_an_investigation_of_a_newer_version_is_refused_with_a_clear_message(
    tmp_path: Path,
) -> None:
    # GIVEN
    InvestigationLibrary(tmp_path, migrations=[create_investigation_table, add_note_table]).create(
        "future", ""
    )
    older_library = InvestigationLibrary(tmp_path, migrations=[create_investigation_table])

    # WHEN
    with pytest.raises(NewerInvestigationError) as refusal:
        older_library.open("future")

    # THEN
    assert str(refusal.value) == (
        "L'enquête «\u00a0future\u00a0» a été enregistrée par une version plus récente de Lacis "
        "(format 2, alors que cette version lit jusqu'au format 1). "
        "Mettez Lacis à jour pour l'ouvrir."
    )
    assert stored_version(tmp_path / "future" / "investigation.sqlite3") == 2


def test_migrating_a_newer_database_is_refused(tmp_path: Path) -> None:
    # GIVEN
    connection = sqlite3.connect(tmp_path / "future.sqlite3", autocommit=True)
    connection.execute("PRAGMA user_version = 5")

    # WHEN
    try:
        with pytest.raises(NewerSchemaError) as refusal:
            migrate(connection, [create_investigation_table])
    finally:
        connection.close()

    # THEN
    assert (refusal.value.version, refusal.value.supported_version) == (5, 1)


def test_a_failing_migration_leaves_the_investigation_as_it_was(tmp_path: Path) -> None:
    # GIVEN
    InvestigationLibrary(tmp_path, migrations=[create_investigation_table]).create("fragile", "")
    failing_library = InvestigationLibrary(
        tmp_path, migrations=[create_investigation_table, fail_after_creating_a_table]
    )

    # WHEN
    with pytest.raises(RuntimeError) as failure:
        failing_library.open("fragile")

    # THEN
    database_path = tmp_path / "fragile" / "investigation.sqlite3"
    assert str(failure.value) == "migration failed"
    assert stored_version(database_path) == 1
    assert "half_done" not in table_names(database_path)


def test_a_failing_migration_undoes_the_migrations_run_before_it(tmp_path: Path) -> None:
    # GIVEN
    InvestigationLibrary(tmp_path, migrations=[create_investigation_table]).create("fragile", "")
    failing_library = InvestigationLibrary(
        tmp_path,
        migrations=[create_investigation_table, add_note_table, fail_after_creating_a_table],
    )

    # WHEN
    with pytest.raises(RuntimeError) as failure:
        failing_library.open("fragile")

    # THEN
    database_path = tmp_path / "fragile" / "investigation.sqlite3"
    assert str(failure.value) == "migration failed"
    assert stored_version(database_path) == 1
    assert "note" not in table_names(database_path)


def test_the_pending_migrations_are_written_together(tmp_path: Path) -> None:
    # GIVEN
    database_path = tmp_path / "together.sqlite3"
    versions_seen_meanwhile = []

    def look_from_outside(connection: sqlite3.Connection) -> None:
        versions_seen_meanwhile.append(stored_version(database_path))

    connection = sqlite3.connect(database_path, autocommit=False)

    # WHEN
    try:
        migrate(connection, [create_investigation_table, add_note_table, look_from_outside])
    finally:
        connection.close()

    # THEN
    assert versions_seen_meanwhile == [0]
    assert stored_version(database_path) == 3


def test_an_investigation_already_up_to_date_is_left_untouched(tmp_path: Path) -> None:
    # GIVEN
    statements: list[str] = []
    connection = sqlite3.connect(tmp_path / "current.sqlite3", autocommit=False)
    migrate(connection, [create_investigation_table])
    connection.set_trace_callback(statements.append)

    # WHEN
    try:
        migrate(connection, [create_investigation_table])
        version = schema_version(connection)
    finally:
        connection.close()

    # THEN
    assert version == 1
    assert "COMMIT" not in statements
    assert not any(statement.startswith("PRAGMA user_version =") for statement in statements)


def revision_of(connection: sqlite3.Connection) -> int:
    revision: int = connection.execute("SELECT revision FROM investigation").fetchone()[0]

    return revision


def test_every_change_of_the_graph_or_of_decisions_moves_the_revision(
    investigation_connection: sqlite3.Connection,
) -> None:
    # WHEN
    revisions = revisions_after_each_change(investigation_connection)

    # THEN
    assert revisions == sorted(set(revisions))


def revisions_after_each_change(connection: sqlite3.Connection) -> list[int]:
    builder = InvestigationBuilder(connection)
    revisions = [revision_of(connection)]
    company = builder.company("SOCIETE A")
    revisions.append(revision_of(connection))
    director = builder.person("Paul", "MARTIN")
    builder.mandate(director, company)
    revisions.append(revision_of(connection))
    builder.notice(company, NoticeFamily.REMOVAL, date(2025, 1, 20), "Radiation.")
    revisions.append(revision_of(connection))
    other = builder.person("Paul Louis", "MARTIN")
    builder.same_person(director, other)
    revisions.append(revision_of(connection))
    HomonymDecisionStore(connection).withdraw(director, other)
    revisions.append(revision_of(connection))

    return revisions


def test_storing_signals_does_not_move_the_revision(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    before = revision_of(investigation_connection)

    # WHEN
    with investigation_connection:
        investigation_connection.execute(
            "INSERT INTO signal_computation VALUES (0, '2026-11-10', 'x', '2026-11-10T08:00')"
        )

    # THEN
    assert revision_of(investigation_connection) == before


def bodacc_page(new_addresses: dict[str, str]) -> bytes:
    records = [
        {
            "id": identifier,
            "modificationsgenerales": json.dumps(
                {"descriptif": f"Transfert du siège social {new_address}."}
            ),
        }
        for identifier, new_address in new_addresses.items()
    ]

    return json.dumps({"total_count": len(records), "results": records}).encode()


def save_transfers(connection: sqlite3.Connection) -> None:
    responses = ResponseStore(connection)
    page = responses.save(
        CollectedResponse(
            ResponseSource.BODACC,
            "https://bodacc.example",
            bodacc_page(NEW_ADDRESSES),
            COLLECTED_AT,
        )
    )
    empty_page = responses.save(
        CollectedResponse(ResponseSource.BODACC, "https://bodacc.example", b"{}", COLLECTED_AT)
    )
    notices = NoticeStore(connection)

    for identifier, transfer in STORED_TRANSFERS.items():
        notices.save_notice(
            CollectedNotice(
                identifier,
                NoticeFamily.AMENDMENT,
                PUBLISHED_ON,
                "GREFFE DU TRIBUNAL DE COMMERCE DE TOULOUSE",
                "Transfert du siège social",
                office_transfer=transfer,
            ),
            page if identifier in NEW_ADDRESSES else empty_page,
        )


def test_opening_an_older_investigation_reads_its_transfers_abroad_again(
    tmp_path: Path,
) -> None:
    # GIVEN
    before = MIGRATIONS.index(reread_office_transfers)
    older_library = InvestigationLibrary(tmp_path, migrations=MIGRATIONS[:before])
    older_library.create("ancienne", "")

    with older_library.open("ancienne") as opened:
        save_transfers(opened.connection)
        revision_before = revision_of(opened.connection)

    # WHEN
    with InvestigationLibrary(tmp_path).open("ancienne") as opened:
        notices = NoticeStore(opened.connection)
        transfers = {
            identifier: notices.require_notice(identifier).office_transfer
            for identifier in STORED_TRANSFERS
        }
        revision_after = revision_of(opened.connection)

    # THEN
    assert transfers == {
        "A202500000001": None,
        "A202500000002": STORED_TRANSFERS["A202500000002"],
        "A202500000003": STORED_TRANSFERS["A202500000003"],
    }
    assert revision_after == revision_before + 1
