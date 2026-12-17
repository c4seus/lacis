import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from fake_time import FakeWallClock
from freeze_registers import PUBLISHED_AT, listed_person
from investigation_builder import InvestigationBuilder
from lacis.collectors.freeze_records import FrozenRecord, frozen_record
from lacis.storage.freeze_decisions import (
    FreezeDecision,
    FreezeDecisionNotFoundError,
    FreezeDecisionStore,
    RecordedFreezeDecision,
    current_time,
)

DECIDED_AT = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)


def listed(identifier: int, last_name: str, first_names: str) -> FrozenRecord:
    record = frozen_record(listed_person(identifier, last_name, first_names).record())

    assert record is not None

    return record


PAUL = listed(90001, "MARTIN", "Paul")
ANNE = listed(90002, "LEFÈVRE", "Anne")


@pytest.fixture
def wall_clock() -> FakeWallClock:
    return FakeWallClock(DECIDED_AT)


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def store(
    investigation_connection: sqlite3.Connection, wall_clock: FakeWallClock
) -> FreezeDecisionStore:
    return FreezeDecisionStore(investigation_connection, now=wall_clock.now)


def test_a_decision_is_recorded_with_the_record_and_its_publication(
    builder: InvestigationBuilder, store: FreezeDecisionStore
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")

    # WHEN
    recorded = store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)

    # THEN
    assert recorded == RecordedFreezeDecision(
        paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED, DECIDED_AT
    )
    assert recorded.key == (paul, 90001)
    found = store.decision_on(paul, 90001)
    assert found == recorded
    assert found is not None
    assert found.record.published == PAUL.published
    assert store.decisions() == [recorded]


def test_a_new_decision_on_the_same_record_replaces_the_previous_one(
    builder: InvestigationBuilder, store: FreezeDecisionStore, wall_clock: FakeWallClock
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)
    wall_clock.advance(timedelta(hours=1))

    # WHEN
    store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.SET_ASIDE)

    # THEN
    [recorded] = store.decisions()
    assert recorded.decision is FreezeDecision.SET_ASIDE
    assert recorded.decided_at == DECIDED_AT + timedelta(hours=1)


def test_decisions_are_listed_in_the_order_they_were_taken(
    builder: InvestigationBuilder, store: FreezeDecisionStore, wall_clock: FakeWallClock
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    anne = builder.person("Anne", "LEFÈVRE")
    store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)
    wall_clock.advance(timedelta(minutes=5))
    store.record(anne, ANNE, PUBLISHED_AT, FreezeDecision.SET_ASIDE)

    # WHEN
    decisions = store.decisions()

    # THEN
    assert [recorded.key for recorded in decisions] == [(paul, 90001), (anne, 90002)]


def test_a_withdrawn_decision_is_given_back_and_forgotten(
    builder: InvestigationBuilder, store: FreezeDecisionStore
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    recorded = store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)

    # WHEN
    withdrawn = store.withdraw(paul, 90001)

    # THEN
    assert withdrawn == recorded
    assert store.decision_on(paul, 90001) is None


def test_withdrawing_a_decision_that_was_never_taken_is_refused(
    builder: InvestigationBuilder, store: FreezeDecisionStore
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")

    # WHEN
    with pytest.raises(FreezeDecisionNotFoundError) as refused:
        store.withdraw(paul, 90001)

    # THEN
    assert str(refused.value) == (
        "Aucune décision n'a été prise sur cette fiche du registre des gels."
    )


def test_a_decision_whose_record_cannot_be_read_keeps_its_record_number(
    builder: InvestigationBuilder,
    store: FreezeDecisionStore,
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    store.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)

    with investigation_connection:
        investigation_connection.execute("UPDATE freeze_decision SET record = '{'")

    # WHEN
    [recorded] = store.decisions()

    # THEN
    assert recorded.record == FrozenRecord(90001, "", "")
    assert recorded.decision is FreezeDecision.CONFIRMED


def test_decisions_are_dated_in_utc() -> None:
    # WHEN
    now = current_time()

    # THEN
    assert now.tzinfo is UTC
