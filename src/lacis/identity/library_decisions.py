from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from lacis.collectors.freeze_records import FrozenRecord
from lacis.storage.freeze_decisions import (
    FreezeDecision,
    FreezeDecisionStore,
    RecordedFreezeDecision,
)
from lacis.storage.homonym_decisions import (
    HomonymDecision,
    HomonymDecisionStore,
    RecordedDecision,
)
from lacis.storage.investigations import InvestigationLibrary


class LibraryDecisionStore:
    def __init__(self, library: InvestigationLibrary, name: str) -> None:
        self.library = library
        self.name = name

    @contextmanager
    def store(self) -> Iterator[HomonymDecisionStore]:
        with self.library.open(self.name) as opened:
            opened.connection.rollback()
            yield HomonymDecisionStore(opened.connection)

    def record(
        self, first_person: str, second_person: str, decision: HomonymDecision
    ) -> RecordedDecision:
        with self.store() as store:
            return store.record(first_person, second_person, decision)

    def restore(self, recorded: RecordedDecision) -> RecordedDecision:
        with self.store() as store:
            return store.restore(recorded)

    def withdraw(self, first_person: str, second_person: str) -> RecordedDecision:
        with self.store() as store:
            return store.withdraw(first_person, second_person)

    def decision_between(self, first_person: str, second_person: str) -> RecordedDecision | None:
        with self.store() as store:
            return store.decision_between(first_person, second_person)


class LibraryFreezeDecisions:
    def __init__(self, library: InvestigationLibrary, name: str) -> None:
        self.library = library
        self.name = name

    @contextmanager
    def store(self) -> Iterator[FreezeDecisionStore]:
        with self.library.open(self.name) as opened:
            opened.connection.rollback()
            yield FreezeDecisionStore(opened.connection)

    def record(
        self,
        entity: str,
        record: FrozenRecord,
        published_at: datetime,
        decision: FreezeDecision,
    ) -> RecordedFreezeDecision:
        with self.store() as store:
            return store.record(entity, record, published_at, decision)

    def restore(self, recorded: RecordedFreezeDecision) -> RecordedFreezeDecision:
        with self.store() as store:
            return store.restore(recorded)

    def withdraw(self, entity: str, record_identifier: int) -> RecordedFreezeDecision:
        with self.store() as store:
            return store.withdraw(entity, record_identifier)

    def decision_on(self, entity: str, record_identifier: int) -> RecordedFreezeDecision | None:
        with self.store() as store:
            return store.decision_on(entity, record_identifier)
