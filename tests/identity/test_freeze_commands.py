import pytest
from PySide6.QtWidgets import QApplication

from freeze_registers import PUBLISHED_AT, listed_person
from investigation_builder import InvestigationBuilder
from lacis.collectors.freeze_records import FrozenRecord, frozen_record
from lacis.identity.freeze_commands import (
    RecordFreezeDecisionCommand,
    WithdrawFreezeDecisionCommand,
)
from lacis.identity.library_decisions import LibraryFreezeDecisions
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionNotFoundError
from lacis.storage.investigations import InvestigationLibrary
from sample_investigation import INVESTIGATION_NAME


def listed(identifier: int) -> FrozenRecord:
    record = frozen_record(listed_person(identifier, "MARTIN", "Paul").record())

    assert record is not None

    return record


PAUL = listed(90001)


@pytest.fixture
def paul(library: InvestigationLibrary) -> str:
    with library.open(INVESTIGATION_NAME) as opened:
        return InvestigationBuilder(opened.connection).person("Paul", "MARTIN")


@pytest.fixture
def decisions(library: InvestigationLibrary) -> LibraryFreezeDecisions:
    return LibraryFreezeDecisions(library, INVESTIGATION_NAME)


def decision_of(decisions: LibraryFreezeDecisions, paul: str) -> FreezeDecision | None:
    recorded = decisions.decision_on(paul, 90001)

    return None if recorded is None else recorded.decision


def test_a_freeze_decision_is_saved_in_the_investigation_and_given_back(
    decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # WHEN
    recorded = decisions.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)

    # THEN
    assert decisions.decision_on(paul, 90001) == recorded
    assert decisions.withdraw(paul, 90001) == recorded
    assert decisions.decision_on(paul, 90001) is None
    assert decisions.restore(recorded) == recorded
    assert decision_of(decisions, paul) is FreezeDecision.CONFIRMED


def test_a_recorded_freeze_decision_can_be_undone_and_redone(
    qapp: QApplication, decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # GIVEN
    command = RecordFreezeDecisionCommand(
        decisions, paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED
    )
    command.redo()
    recorded = decisions.decision_on(paul, 90001)

    # WHEN
    command.undo()
    undone = decision_of(decisions, paul)
    command.redo()

    # THEN
    assert command.text() == "la décision sur le registre des gels"
    assert undone is None
    assert decisions.decision_on(paul, 90001) == recorded


def test_undoing_a_changed_decision_brings_the_previous_one_back(
    qapp: QApplication, decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # GIVEN
    previous = decisions.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.SET_ASIDE)
    command = RecordFreezeDecisionCommand(
        decisions, paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED
    )
    command.redo()
    changed = decision_of(decisions, paul)

    # WHEN
    command.undo()

    # THEN
    assert changed is FreezeDecision.CONFIRMED
    assert decisions.decision_on(paul, 90001) == previous


def test_undoing_a_decision_withdrawn_elsewhere_is_refused(
    qapp: QApplication, decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # GIVEN
    command = RecordFreezeDecisionCommand(
        decisions, paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED
    )
    command.redo()
    decisions.withdraw(paul, 90001)

    # WHEN
    with pytest.raises(FreezeDecisionNotFoundError):
        command.undo()

    # THEN
    assert decision_of(decisions, paul) is None


def test_a_withdrawn_freeze_decision_can_be_brought_back(
    qapp: QApplication, decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # GIVEN
    recorded = decisions.record(paul, PAUL, PUBLISHED_AT, FreezeDecision.CONFIRMED)
    command = WithdrawFreezeDecisionCommand(decisions, paul, 90001)
    command.redo()
    command.redo()
    withdrawn = decisions.decision_on(paul, 90001)

    # WHEN
    command.undo()

    # THEN
    assert command.text() == "le retrait de la décision sur le registre des gels"
    assert withdrawn is None
    assert decisions.decision_on(paul, 90001) == recorded


def test_a_freeze_decision_that_was_never_taken_cannot_be_withdrawn(
    decisions: LibraryFreezeDecisions, paul: str
) -> None:
    # WHEN
    with pytest.raises(FreezeDecisionNotFoundError) as refused:
        WithdrawFreezeDecisionCommand(decisions, paul, 90001)

    # THEN
    assert "registre des gels" in str(refused.value)
