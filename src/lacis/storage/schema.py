import json
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date, datetime

from lacis.collectors.bodacc_records import notice_record_in, office_transfer_in
from lacis.collectors.company_register import financial_years_from
from lacis.storage.entities import IDENTIFIER_SEPARATOR, EntityKind, company_identifier
from lacis.storage.finances import CollectedFinances, replace_finances
from lacis.storage.notices import office_transfer_columns
from lacis.storage.people_by_company import split_people_by_company
from lacis.storage.responses import ResponseSource

Migration = Callable[[sqlite3.Connection], None]


class NewerSchemaError(Exception):
    def __init__(self, version: int, supported_version: int) -> None:
        super().__init__(f"Schema version {version} is newer than {supported_version}")
        self.version = version
        self.supported_version = supported_version


def create_investigation_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE investigation (
            question TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )


def create_entity_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity (
            identifier TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            label TEXT NOT NULL,
            attributes TEXT NOT NULL,
            first_collected_at TEXT NOT NULL,
            last_collected_at TEXT NOT NULL
        )
        """
    )
    connection.execute("CREATE INDEX entity_by_kind ON entity (kind)")


def create_link_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE link (
            identifier TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            source TEXT NOT NULL REFERENCES entity (identifier),
            target TEXT NOT NULL REFERENCES entity (identifier),
            role TEXT NOT NULL,
            first_collected_at TEXT NOT NULL,
            last_collected_at TEXT NOT NULL
        )
        """
    )
    connection.execute("CREATE INDEX link_by_source ON link (source)")
    connection.execute("CREATE INDEX link_by_target ON link (target)")


def create_response_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE response (
            identifier INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            url TEXT NOT NULL,
            parameters TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            body BLOB NOT NULL
        )
        """
    )
    connection.execute("CREATE INDEX response_by_url ON response (url, collected_at)")


def create_provenance_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity_source (
            entity_identifier TEXT NOT NULL REFERENCES entity (identifier),
            response_identifier INTEGER NOT NULL REFERENCES response (identifier),
            PRIMARY KEY (entity_identifier, response_identifier)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE link_source (
            link_identifier TEXT NOT NULL REFERENCES link (identifier),
            response_identifier INTEGER NOT NULL REFERENCES response (identifier),
            PRIMARY KEY (link_identifier, response_identifier)
        )
        """
    )


def create_notice_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE notice (
            identifier TEXT PRIMARY KEY,
            family TEXT NOT NULL,
            published_on TEXT NOT NULL,
            court TEXT NOT NULL,
            judgment TEXT NOT NULL,
            summary TEXT NOT NULL,
            response_identifier INTEGER NOT NULL REFERENCES response (identifier),
            first_collected_at TEXT NOT NULL,
            last_collected_at TEXT NOT NULL
        )
        """
    )


def create_notice_company_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE notice_company (
            notice_identifier TEXT NOT NULL REFERENCES notice (identifier),
            company_identifier TEXT NOT NULL REFERENCES entity (identifier),
            role TEXT NOT NULL,
            PRIMARY KEY (notice_identifier, company_identifier)
        )
        """
    )
    connection.execute(
        "CREATE INDEX notice_company_by_company ON notice_company (company_identifier)"
    )


def add_notice_withdrawal(connection: sqlite3.Connection) -> None:
    connection.execute("ALTER TABLE notice ADD COLUMN withdrawn_at TEXT")


def add_notice_office_transfer(connection: sqlite3.Connection) -> None:
    connection.execute("ALTER TABLE notice ADD COLUMN office_transfer_country TEXT")
    connection.execute("ALTER TABLE notice ADD COLUMN office_transfer_effective_on TEXT")
    connection.execute("ALTER TABLE notice ADD COLUMN office_transfer_date_stated INTEGER")


REVISED_TABLES = ("entity", "link", "notice", "notice_company", "homonym_decision")
REVISING_EVENTS = ("INSERT", "UPDATE", "DELETE")


def revise_after_changes_of(connection: sqlite3.Connection, table: str) -> None:
    for event in REVISING_EVENTS:
        connection.execute(
            f"""
            CREATE TRIGGER revise_after_{table}_{event.lower()}
            AFTER {event} ON {table}
            BEGIN
                UPDATE investigation SET revision = revision + 1;
            END
            """
        )


def track_revisions_and_signals(connection: sqlite3.Connection) -> None:
    connection.execute("ALTER TABLE investigation ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")

    for table in REVISED_TABLES:
        revise_after_changes_of(connection, table)
    connection.execute(
        """
        CREATE TABLE signal_computation (
            revision INTEGER NOT NULL,
            computed_on TEXT NOT NULL,
            configuration TEXT NOT NULL,
            computed_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE signal (
            position INTEGER PRIMARY KEY,
            rule TEXT NOT NULL,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            severity TEXT NOT NULL,
            score REAL NOT NULL,
            explanation TEXT NOT NULL,
            justifying_entities TEXT NOT NULL
        )
        """
    )


def create_collection_log_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE collection_log (
            identifier INTEGER PRIMARY KEY AUTOINCREMENT,
            requested_at TEXT NOT NULL,
            source TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            http_status INTEGER,
            duration_milliseconds INTEGER NOT NULL,
            served_from_cache INTEGER NOT NULL,
            error TEXT NOT NULL,
            response_identifier INTEGER REFERENCES response (identifier)
        )
        """
    )
    connection.execute(
        "CREATE INDEX collection_log_by_date ON collection_log (requested_at, identifier)"
    )


def create_homonym_decision_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE homonym_decision (
            first_person TEXT NOT NULL REFERENCES entity (identifier) ON DELETE CASCADE,
            second_person TEXT NOT NULL REFERENCES entity (identifier) ON DELETE CASCADE,
            decision TEXT NOT NULL,
            decided_at TEXT NOT NULL,
            PRIMARY KEY (first_person, second_person),
            CHECK (first_person < second_person)
        )
        """
    )


def create_entity_position_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity_position (
            entity_identifier TEXT PRIMARY KEY
                REFERENCES entity (identifier) ON DELETE CASCADE,
            x REAL NOT NULL,
            y REAL NOT NULL,
            moved_by_investigator INTEGER NOT NULL
        )
        """
    )


def create_entity_note_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity_note (
            entity_identifier TEXT PRIMARY KEY
                REFERENCES entity (identifier) ON DELETE CASCADE,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            changed_at TEXT NOT NULL
        )
        """
    )


def create_entity_tag_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity_tag (
            entity_identifier TEXT NOT NULL
                REFERENCES entity (identifier) ON DELETE CASCADE,
            tag_key TEXT NOT NULL,
            label TEXT NOT NULL,
            PRIMARY KEY (entity_identifier, tag_key)
        )
        """
    )
    connection.execute("CREATE INDEX entity_tag_by_key ON entity_tag (tag_key)")


def create_entity_verdict_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE entity_verdict (
            entity_identifier TEXT PRIMARY KEY
                REFERENCES entity (identifier) ON DELETE CASCADE,
            verdict TEXT NOT NULL
                CHECK (verdict IN ('to_check', 'suspect', 'dismissed', 'confirmed')),
            reason TEXT NOT NULL,
            decided_at TEXT NOT NULL
        )
        """
    )


def create_expansion_log_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE expansion_log (
            identifier INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            operation TEXT NOT NULL CHECK (operation IN ('added', 'expanded', 'refreshed')),
            entity_identifier TEXT NOT NULL,
            label TEXT NOT NULL,
            depth INTEGER NOT NULL,
            new_entities INTEGER NOT NULL,
            cap INTEGER,
            cancelled INTEGER NOT NULL,
            failures INTEGER NOT NULL
        )
        """
    )


def reread_office_transfers(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        """
        SELECT notice.identifier, notice.published_on, notice.office_transfer_country,
            notice.office_transfer_effective_on, notice.office_transfer_date_stated, response.body
        FROM notice JOIN response ON response.identifier = notice.response_identifier
        WHERE notice.office_transfer_effective_on IS NOT NULL
        """
    ).fetchall()

    for identifier, published_on, *stored_columns, body in rows:
        record = notice_record_in(body, identifier)

        if record is None:
            continue
        columns = office_transfer_columns(
            office_transfer_in(record, date.fromisoformat(published_on))
        )

        if list(columns) != stored_columns:
            connection.execute(
                """
                UPDATE notice SET office_transfer_country = ?, office_transfer_effective_on = ?,
                    office_transfer_date_stated = ?
                WHERE identifier = ?
                """,
                (*columns, identifier),
            )


def stored_finances_in(body: bytes, siren: str) -> CollectedFinances | None:
    try:
        results = json.loads(body)["results"]
    except (KeyError, TypeError, ValueError):
        return None

    for record in results if isinstance(results, list) else []:
        if isinstance(record, dict) and str(record.get("siren")) == siren:
            return CollectedFinances(
                company_identifier(siren), financial_years_from(record.get("finances"))
            )

    return None


def create_finance_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE company_finances (
            company_identifier TEXT PRIMARY KEY REFERENCES entity (identifier),
            response_identifier INTEGER NOT NULL REFERENCES response (identifier),
            collected_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE financial_year (
            company_identifier TEXT NOT NULL REFERENCES company_finances (company_identifier),
            year INTEGER NOT NULL,
            revenue INTEGER,
            net_income INTEGER,
            PRIMARY KEY (company_identifier, year)
        )
        """
    )
    revise_after_changes_of(connection, "company_finances")
    revise_after_changes_of(connection, "financial_year")
    rows = connection.execute(
        """
        SELECT entity_source.entity_identifier, response.identifier, response.collected_at,
            response.body
        FROM entity_source JOIN response ON response.identifier = entity_source.response_identifier
        WHERE entity_source.entity_identifier LIKE :companies AND response.source = :source
        ORDER BY response.collected_at, response.identifier
        """,
        {
            "companies": f"{EntityKind.COMPANY}{IDENTIFIER_SEPARATOR}%",
            "source": ResponseSource.COMPANY_REGISTER,
        },
    ).fetchall()

    for company, response_identifier, collected_at, body in rows:
        siren = company.split(IDENTIFIER_SEPARATOR, 1)[1]
        finances = stored_finances_in(body, siren)

        if finances is not None:
            replace_finances(
                connection, finances, response_identifier, datetime.fromisoformat(collected_at)
            )


def create_freeze_decision_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE freeze_decision (
            entity TEXT NOT NULL REFERENCES entity (identifier) ON DELETE CASCADE,
            record_identifier INTEGER NOT NULL,
            record TEXT NOT NULL,
            published_at TEXT NOT NULL,
            decision TEXT NOT NULL,
            decided_at TEXT NOT NULL,
            PRIMARY KEY (entity, record_identifier)
        )
        """
    )


MIGRATIONS: tuple[Migration, ...] = (
    create_investigation_table,
    create_entity_table,
    create_link_table,
    create_response_table,
    create_provenance_tables,
    create_notice_table,
    create_notice_company_table,
    add_notice_withdrawal,
    create_collection_log_table,
    create_homonym_decision_table,
    add_notice_office_transfer,
    track_revisions_and_signals,
    create_entity_position_table,
    reread_office_transfers,
    split_people_by_company,
    create_entity_note_table,
    create_entity_tag_table,
    create_entity_verdict_table,
    create_expansion_log_table,
    create_finance_tables,
    create_freeze_decision_table,
)


def schema_version(connection: sqlite3.Connection) -> int:
    version: int = connection.execute("PRAGMA user_version").fetchone()[0]

    return version


def migrate(connection: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS) -> None:
    version = schema_version(connection)

    if version > len(migrations):
        raise NewerSchemaError(version, len(migrations))

    if version == len(migrations):
        return

    with connection:
        for migration in migrations[version:]:
            migration(connection)
        connection.execute(f"PRAGMA user_version = {len(migrations):d}")
