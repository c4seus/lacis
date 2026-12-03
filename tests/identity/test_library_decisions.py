import sqlite3
import threading

import pytest

from investigation_builder import InvestigationBuilder
from lacis.identity.library_decisions import LibraryDecisionStore
from lacis.storage.entities import LinkKind
from lacis.storage.graph_store import GraphStore
from lacis.storage.homonym_decisions import HomonymDecision, HomonymDecisionNotFoundError
from lacis.storage.investigations import DATABASE_FILE_NAME, InvestigationLibrary
from sample_investigation import INVESTIGATION_NAME


@pytest.fixture
def people(library: InvestigationLibrary) -> tuple[str, str]:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)

        return builder.person("Jean", "DUPONT"), builder.person("Jean Pierre", "DUPONT")


def same_person_links(library: InvestigationLibrary) -> int:
    with library.open(INVESTIGATION_NAME) as opened:
        links = GraphStore(opened.connection).links()

    return sum(1 for link in links if link.kind is LinkKind.SAME_PERSON)


def test_a_pair_starts_without_decision(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    store = LibraryDecisionStore(library, INVESTIGATION_NAME)

    # WHEN
    decision = store.decision_between(*people)

    # THEN
    assert decision is None


def test_a_recorded_decision_is_saved_in_the_investigation(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    store = LibraryDecisionStore(library, INVESTIGATION_NAME)

    # WHEN
    recorded = store.record(*people, HomonymDecision.SAME_PERSON)

    # THEN
    assert store.decision_between(*people) == recorded
    assert same_person_links(library) == 1


def test_a_withdrawn_decision_is_removed_from_the_investigation(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    store = LibraryDecisionStore(library, INVESTIGATION_NAME)
    recorded = store.record(*people, HomonymDecision.SAME_PERSON)

    # WHEN
    withdrawn = store.withdraw(*people)

    # THEN
    assert withdrawn == recorded
    assert store.decision_between(*people) is None
    assert same_person_links(library) == 0


def test_a_restored_decision_is_saved_again_in_the_investigation(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    store = LibraryDecisionStore(library, INVESTIGATION_NAME)
    recorded = store.record(*people, HomonymDecision.SAME_PERSON)
    store.withdraw(*people)

    # WHEN
    restored = store.restore(recorded)

    # THEN
    assert restored == recorded
    assert same_person_links(library) == 1


def test_withdrawing_a_missing_decision_fails(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # WHEN
    with pytest.raises(HomonymDecisionNotFoundError) as refusal:
        LibraryDecisionStore(library, INVESTIGATION_NAME).withdraw(*people)

    # THEN
    assert str(refusal.value) == "Aucune décision n'a été prise sur ces deux personnes."


def test_a_decision_is_withdrawn_once_another_writer_has_finished(
    library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    store = LibraryDecisionStore(library, INVESTIGATION_NAME)
    store.record(*people, HomonymDecision.SAME_PERSON)
    writer = sqlite3.connect(
        library.directory_of(INVESTIGATION_NAME) / DATABASE_FILE_NAME,
        autocommit=True,
        check_same_thread=False,
    )
    writer.execute("BEGIN IMMEDIATE")
    finishing = threading.Timer(0.3, lambda: writer.execute("COMMIT"))
    finishing.start()

    # WHEN
    try:
        withdrawn = store.withdraw(*people)
    finally:
        finishing.join()
        writer.close()

    # THEN
    assert withdrawn.decision is HomonymDecision.SAME_PERSON
    assert store.decision_between(*people) is None
    assert same_person_links(library) == 0
