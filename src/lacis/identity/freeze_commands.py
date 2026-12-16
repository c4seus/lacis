from datetime import datetime
from typing import Protocol

from PySide6.QtGui import QUndoCommand

from lacis.collectors.freeze_records import FrozenRecord
from lacis.storage.freeze_decisions import (
    FreezeDecision,
    FreezeDecisionNotFoundError,
    RecordedFreezeDecision,
)

FREEZE_DECISION_ACTION_NAME = "la décision sur le registre des gels"
FREEZE_WITHDRAWAL_ACTION_NAME = "le retrait de la décision sur le registre des gels"


class FreezeDecisions(Protocol):
    def record(
        self,
        entity: str,
        record: FrozenRecord,
        published_at: datetime,
        decision: FreezeDecision,
    ) -> RecordedFreezeDecision: ...

    def restore(self, recorded: RecordedFreezeDecision) -> RecordedFreezeDecision: ...

    def withdraw(self, entity: str, record_identifier: int) -> RecordedFreezeDecision: ...

    def decision_on(
        self, entity: str, record_identifier: int
    ) -> RecordedFreezeDecision | None: ...


class RecordFreezeDecisionCommand(QUndoCommand):
    def __init__(
        self,
        store: FreezeDecisions,
        entity: str,
        record: FrozenRecord,
        published_at: datetime,
        decision: FreezeDecision,
    ) -> None:
        super().__init__(FREEZE_DECISION_ACTION_NAME)
        self.store = store
        self.decided = (entity, record, published_at, decision)
        self.previous = store.decision_on(entity, record.identifier)
        self.recorded: RecordedFreezeDecision | None = None

    def redo(self) -> None:
        if self.recorded is not None:
            self.store.restore(self.recorded)

            return
        self.recorded = self.store.record(*self.decided)

    def undo(self) -> None:
        entity, record, _, _ = self.decided

        if self.previous is not None:
            self.store.restore(self.previous)

            return
        self.store.withdraw(entity, record.identifier)


class WithdrawFreezeDecisionCommand(QUndoCommand):
    def __init__(self, store: FreezeDecisions, entity: str, record_identifier: int) -> None:
        super().__init__(FREEZE_WITHDRAWAL_ACTION_NAME)
        withdrawn = store.decision_on(entity, record_identifier)

        if withdrawn is None:
            raise FreezeDecisionNotFoundError
        self.store = store
        self.withdrawn = withdrawn
        self.withdrawal_done = False

    def redo(self) -> None:
        if self.withdrawal_done:
            return
        self.store.withdraw(*self.withdrawn.key)
        self.withdrawal_done = True

    def undo(self) -> None:
        self.store.restore(self.withdrawn)
        self.withdrawal_done = False
