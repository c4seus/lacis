import sqlite3

import pytest

from investigation_builder import InvestigationBuilder
from lacis.storage.graph_store import GraphStore
from lacis.storage.tags import Tag, TagStore, tag_key, written_tag


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def store(builder: InvestigationBuilder) -> TagStore:
    return TagStore(builder.connection)


def test_a_tag_is_trimmed() -> None:
    # WHEN
    written = written_tag("  réseau   Dupont ")

    # THEN
    assert written == "réseau Dupont"


def test_the_key_of_a_tag_is_trimmed_and_ignores_case() -> None:
    # WHEN
    key = tag_key("  Réseau   DUPONT ")

    # THEN
    assert key == "réseau dupont"


def test_an_entity_has_no_tag_at_first(builder: InvestigationBuilder, store: TagStore) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")

    # WHEN
    tags = store.tags_of(acme)

    # THEN
    assert tags == ()
    assert store.tags() == ()
    assert store.tagged() == {}


def test_a_tag_is_added_with_its_written_form(
    builder: InvestigationBuilder, store: TagStore
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")

    # WHEN
    added = store.add(acme, " réseau  Dupont ")

    # THEN
    assert added == Tag("réseau dupont", "réseau Dupont")
    assert store.tagged() == {acme: frozenset({"réseau dupont"})}


def test_tags_are_sorted(builder: InvestigationBuilder, store: TagStore) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    store.add(acme, " réseau  Dupont ")

    # WHEN
    store.add(acme, "à recontacter")

    # THEN
    assert store.tags_of(acme) == (
        Tag("réseau dupont", "réseau Dupont"),
        Tag("à recontacter", "à recontacter"),
    )
    assert store.tagged() == {acme: frozenset({"réseau dupont", "à recontacter"})}


def test_the_same_tag_in_another_case_is_the_same_tag(
    builder: InvestigationBuilder, store: TagStore
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    store.add(acme, "Client")

    # WHEN
    added = store.add(acme, "CLIENT")

    # THEN
    assert added == Tag("client", "Client")
    assert store.tags_of(acme) == (Tag("client", "Client"),)


def test_a_tag_keeps_its_first_spelling_on_another_entity(
    builder: InvestigationBuilder, store: TagStore
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    dupont = builder.company("DUPONT SERVICES", identifier="company:222222222")
    store.add(acme, "Client")

    # WHEN
    added = store.add(dupont, "client")

    # THEN
    assert added == Tag("client", "Client")
    assert store.tags() == (Tag("client", "Client"),)
    assert store.tagged() == {acme: frozenset({"client"}), dupont: frozenset({"client"})}


@pytest.mark.parametrize("text", ["", "   "])
def test_an_empty_tag_is_not_added(
    builder: InvestigationBuilder, store: TagStore, text: str
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")

    # WHEN
    added = store.add(acme, text)

    # THEN
    assert added is None
    assert store.tags_of(acme) == ()


def test_a_tag_is_removed_from_one_entity(builder: InvestigationBuilder, store: TagStore) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    dupont = builder.company("DUPONT SERVICES", identifier="company:222222222")
    store.add(acme, "client")
    store.add(dupont, "client")

    # WHEN
    store.remove(acme, "client")

    # THEN
    assert store.tags_of(acme) == ()
    assert store.tagged() == {dupont: frozenset({"client"})}


def test_tags_never_change_the_collected_facts(
    builder: InvestigationBuilder, store: TagStore
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    graph_store = GraphStore(builder.connection)
    before = graph_store.entity(acme)

    # WHEN
    store.add(acme, "client")

    # THEN
    assert graph_store.entity(acme) == before


def test_a_tag_needs_its_entity(store: TagStore) -> None:
    # WHEN
    with pytest.raises(sqlite3.IntegrityError) as refusal:
        store.add("company:100000000", "client")

    # THEN
    assert str(refusal.value) == "FOREIGN KEY constraint failed"
