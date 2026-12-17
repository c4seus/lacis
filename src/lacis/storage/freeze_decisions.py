import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from lacis.collectors.freeze_records import FrozenRecord, published_record


class FreezeDecision(StrEnum):
    CONFIRMED = "gel confirmé"
    SET_ASIDE = "correspondance écartée"


class FreezeDecisionNotFoundError(LookupError):
    def __init__(self) -> None:
        super().__init__("Aucune décision n'a été prise sur cette fiche du registre des gels.")


@dataclass(frozen=True)
class RecordedFreezeDecision:
    entity: str
    record: FrozenRecord
    published_at: datetime
    decision: FreezeDecision
    decided_at: datetime

    @property
    def key(self) -> tuple[str, int]:
        return self.entity, self.record.identifier


def current_time() -> datetime:
    return datetime.now(UTC)


DECISION_COLUMNS = "entity, record_identifier, record, published_at, decision, decided_at"


def decision_from_row(row: tuple[str, int, str, str, str, str]) -> RecordedFreezeDecision:
    entity, record_identifier, text, published_at, decision, decided_at = row
    record = published_record(text) or FrozenRecord(record_identifier, "", "", published=text)

    return RecordedFreezeDecision(
        entity,
        record,
        datetime.fromisoformat(published_at),
        FreezeDecision(decision),
        datetime.fromisoformat(decided_at),
    )


class FreezeDecisionStore:
    def __init__(
        self, connection: sqlite3.Connection, now: Callable[[], datetime] = current_time
    ) -> None:
        self.connection = connection
        self.now = now

    def record(
        self,
        entity: str,
        record: FrozenRecord,
        published_at: datetime,
        decision: FreezeDecision,
    ) -> RecordedFreezeDecision:
        return self.restore(
            RecordedFreezeDecision(entity, record, published_at, decision, self.now())
        )

    def restore(self, recorded: RecordedFreezeDecision) -> RecordedFreezeDecision:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO freeze_decision (
                    entity, record_identifier, record, published_at, decision, decided_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (entity, record_identifier) DO UPDATE SET
                    record = excluded.record,
                    published_at = excluded.published_at,
                    decision = excluded.decision,
                    decided_at = excluded.decided_at
                """,
                (
                    recorded.entity,
                    recorded.record.identifier,
                    recorded.record.published,
                    recorded.published_at.isoformat(),
                    recorded.decision.value,
                    recorded.decided_at.isoformat(),
                ),
            )

        return recorded

    def decision_on(self, entity: str, record_identifier: int) -> RecordedFreezeDecision | None:
        row = self.connection.execute(
            f"""
            SELECT {DECISION_COLUMNS} FROM freeze_decision
            WHERE entity = ? AND record_identifier = ?
            """,
            (entity, record_identifier),
        ).fetchone()

        return decision_from_row(row) if row is not None else None

    def decisions(self) -> list[RecordedFreezeDecision]:
        rows = self.connection.execute(
            f"""
            SELECT {DECISION_COLUMNS} FROM freeze_decision
            ORDER BY decided_at, entity, record_identifier
            """
        ).fetchall()

        return [decision_from_row(row) for row in rows]

    def withdraw(self, entity: str, record_identifier: int) -> RecordedFreezeDecision:
        with self.connection:
            row = self.connection.execute(
                f"""
                DELETE FROM freeze_decision WHERE entity = ? AND record_identifier = ?
                RETURNING {DECISION_COLUMNS}
                """,
                (entity, record_identifier),
            ).fetchone()

        if row is None:
            raise FreezeDecisionNotFoundError

        return decision_from_row(row)
