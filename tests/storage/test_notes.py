import sqlite3
from datetime import UTC, datetime

import pytest

from investigation_builder import InvestigationBuilder
from lacis.storage.graph_store import GraphStore
from lacis.storage.notes import EntityNote, NoteStore

FIRST_MOMENT = datetime(2026, 11, 18, 9, 30, tzinfo=UTC)
SECOND_MOMENT = datetime(2026, 11, 19, 14, 5, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.moments = [FIRST_MOMENT]

    def __call__(self) -> datetime:
        return self.moments[-1]


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(builder: InvestigationBuilder, clock: Clock) -> NoteStore:
    return NoteStore(builder.connection, clock)


def test_an_entity_has_no_note_at_first(builder: InvestigationBuilder, store: NoteStore) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")

    # WHEN
    note = store.note(acme)

    # THEN
    assert note is None
    assert store.noted() == frozenset()


def test_a_note_keeps_its_text_and_dates(builder: InvestigationBuilder, store: NoteStore) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")

    # WHEN
    saved = store.save(acme, "Même adresse que **DUPONT SERVICES**.")

    # THEN
    assert saved == EntityNote("Même adresse que **DUPONT SERVICES**.", FIRST_MOMENT, FIRST_MOMENT)
    assert store.note(acme) == saved
    assert store.noted() == frozenset({acme})


def test_a_changed_note_keeps_its_creation_date(
    builder: InvestigationBuilder, store: NoteStore, clock: Clock
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    store.save(acme, "Même adresse que **DUPONT SERVICES**.")
    clock.moments.append(SECOND_MOMENT)

    # WHEN
    changed = store.save(acme, "Même gérant.")

    # THEN
    assert changed == EntityNote("Même gérant.", FIRST_MOMENT, SECOND_MOMENT)
    assert store.note(acme) == changed


def test_saving_the_same_text_keeps_the_date_of_the_last_change(
    builder: InvestigationBuilder, store: NoteStore, clock: Clock
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    store.save(acme, "Même gérant.")
    clock.moments.append(SECOND_MOMENT)

    # WHEN
    saved = store.save(acme, "Même gérant.")

    # THEN
    assert saved == EntityNote("Même gérant.", FIRST_MOMENT, FIRST_MOMENT)


@pytest.mark.parametrize("text", ["", "  \n "])
def test_an_empty_note_is_removed(
    builder: InvestigationBuilder, store: NoteStore, text: str
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    store.save(acme, "À vérifier.")

    # WHEN
    saved = store.save(acme, text)

    # THEN
    assert saved is None
    assert store.note(acme) is None
    assert store.noted() == frozenset()


def test_a_note_never_changes_the_collected_facts(
    builder: InvestigationBuilder, store: NoteStore
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    graph_store = GraphStore(builder.connection)
    before = graph_store.entity(acme)

    # WHEN
    store.save(acme, "Gérant de paille ?")

    # THEN
    assert graph_store.entity(acme) == before


def test_a_note_needs_its_entity(store: NoteStore) -> None:
    # WHEN
    with pytest.raises(sqlite3.IntegrityError) as refusal:
        store.save("company:100000000", "Introuvable.")

    # THEN
    assert str(refusal.value) == "FOREIGN KEY constraint failed"
