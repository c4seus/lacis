import sqlite3

import pytest

from investigation_builder import InvestigationBuilder
from lacis.graph.drawing import GraphDrawing, GraphNode, graph_drawing
from lacis.graph.filters import GraphFilter
from lacis.identity.homonyms import Confidence
from lacis.review import HomonymEntry, QueueEntity, ReviewQueue, SignalGroup
from lacis.storage.entities import EntityKind
from lacis.storage.tags import TagStore
from lacis.tables import entity_rows


def entity(identifier: str) -> QueueEntity:
    return QueueEntity(identifier, EntityKind.COMPANY, identifier, "")


def node(identifier: str, tags: frozenset[str] = frozenset()) -> GraphNode:
    return GraphNode(identifier, EntityKind.COMPANY, identifier, False, False, 0, 0, tags=tags)


def test_a_tag_filter_is_active() -> None:
    # WHEN
    active = GraphFilter(tag="client").is_active

    # THEN
    assert active


def test_a_tag_filter_shows_only_the_tagged_entities() -> None:
    # GIVEN
    drawing = GraphDrawing((node("a", frozenset({"client"})), node("b")))

    # WHEN
    shown = GraphFilter(tag="client").shown_identifiers(drawing)

    # THEN
    assert shown == {"a"}


def test_a_tag_filter_counts_the_hidden_entities() -> None:
    # GIVEN
    drawing = GraphDrawing((node("a", frozenset({"client"})), node("b")))

    # WHEN
    summary = GraphFilter(tag="client").summary(drawing)

    # THEN
    assert summary == "1 entité masquée"


def test_the_queue_keeps_the_entries_of_the_tagged_entities() -> None:
    # GIVEN
    queue = ReviewQueue(
        (
            SignalGroup("phoenix", "Schéma phénix", (entity("a"), entity("b"))),
            SignalGroup("domiciliation", "Domiciliation", (entity("b"),)),
        ),
        (
            HomonymEntry(entity("c"), entity("a"), Confidence.PROBABLE, ()),
            HomonymEntry(entity("b"), entity("d"), Confidence.PROBABLE, ()),
        ),
        (entity("a"), entity("b")),
    )

    # WHEN
    kept = queue.keeping(frozenset({"a"}))

    # THEN
    assert [group.title for group in kept.signal_groups] == ["Schéma phénix"]
    assert kept.signal_groups[0].entities == (entity("a"),)
    assert [entry.first.identifier for entry in kept.homonyms] == ["c"]
    assert kept.leads == (entity("a"),)


def tagged_acme(builder: InvestigationBuilder) -> tuple[str, str]:
    acme = builder.company("ACME PLOMBERIE")
    dupont = builder.company("DUPONT SERVICES", identifier="company:222222222")
    TagStore(builder.connection).add(acme, "Client")

    return acme, dupont


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


def test_the_drawing_knows_the_tags_of_each_entity(builder: InvestigationBuilder) -> None:
    # GIVEN
    acme, dupont = tagged_acme(builder)

    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert drawing.require_node(acme).tags == frozenset({"client"})
    assert drawing.require_node(dupont).tags == frozenset()


def test_the_table_knows_the_tags_of_each_entity(builder: InvestigationBuilder) -> None:
    # GIVEN
    acme, dupont = tagged_acme(builder)

    # WHEN
    rows = entity_rows(builder.connection, None)

    # THEN
    assert {row.identifier: row.tags for row in rows} == {
        acme: frozenset({"client"}),
        dupont: frozenset(),
    }
