import sqlite3
from datetime import date

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.context import InvestigationContext
from lacis.storage.entities import EntityKind, LinkKind
from lacis.storage.notices import NoticeFamily
from signal_rules import (
    ACME,
    DUPONT_SERVICES,
    JEAN_DUPONT,
    LILAS_ADDRESS,
    LILAS_BOULANGERIE,
    fill_small_investigation,
)

TODAY = date(2026, 11, 10)


@pytest.fixture
def context(investigation_connection: sqlite3.Connection) -> InvestigationContext:
    fill_small_investigation(investigation_connection)

    return InvestigationContext(investigation_connection, TODAY)


def test_the_context_gives_the_day_of_the_computation(context: InvestigationContext) -> None:
    # WHEN
    today = context.today

    # THEN
    assert today == TODAY


def test_the_context_gives_entities_by_identifier_and_kind(
    context: InvestigationContext,
) -> None:
    # WHEN
    acme = context.entity(ACME)

    # THEN
    assert acme is not None
    assert acme.label == "ACME PLOMBERIE"
    assert context.entity("company:999999999") is None
    assert {entity.identifier for entity in context.entities_of(EntityKind.COMPANY)} == {
        ACME,
        DUPONT_SERVICES,
        LILAS_BOULANGERIE,
    }


def test_the_context_gives_every_link_of_the_investigation(
    context: InvestigationContext,
) -> None:
    # WHEN
    links = context.links

    # THEN
    assert len(links) == 4


def test_the_context_gives_the_links_of_an_entity(context: InvestigationContext) -> None:
    # WHEN
    links = context.links_of(ACME)

    # THEN
    assert {link.kind for link in links} == {LinkKind.MANDATE, LinkKind.REGISTERED_OFFICE}


def test_the_context_gives_the_links_of_an_entity_of_one_kind(
    context: InvestigationContext,
) -> None:
    # WHEN
    links = context.links_of(JEAN_DUPONT, LinkKind.MANDATE)

    # THEN
    assert {link.target for link in links} == {ACME, DUPONT_SERVICES}


def test_an_entity_without_link_has_none_in_the_context(context: InvestigationContext) -> None:
    # WHEN
    links = context.links_of(LILAS_BOULANGERIE)

    # THEN
    assert links == []


def test_the_context_gives_the_neighbours_of_an_entity(context: InvestigationContext) -> None:
    # WHEN
    neighbours = context.neighbours(LILAS_ADDRESS)

    # THEN
    assert {entity.identifier for entity in neighbours} == {ACME, DUPONT_SERVICES}


@pytest.mark.parametrize(
    ("kind", "identifiers"),
    [(EntityKind.PERSON, [JEAN_DUPONT]), (EntityKind.ADDRESS, [])],
)
def test_the_context_gives_the_neighbours_of_one_kind_through_one_link_kind(
    context: InvestigationContext, kind: EntityKind, identifiers: list[str]
) -> None:
    # WHEN
    neighbours = context.neighbours(ACME, LinkKind.MANDATE, kind)

    # THEN
    assert [entity.identifier for entity in neighbours] == identifiers


def test_the_context_gives_the_notices_of_a_company(context: InvestigationContext) -> None:
    # WHEN
    notices = context.notices_of(DUPONT_SERVICES)

    # THEN
    assert [notice.notice.identifier for notice in notices[NoticeFamily.REMOVAL]] == [
        "B202300150001"
    ]
    assert context.notices_of(ACME) == {}


def test_the_context_computes_each_kind_of_identities_once(
    context: InvestigationContext,
) -> None:
    # WHEN
    confirmed = context.identities(include_probable=False)

    # THEN
    assert context.identities(include_probable=False) is confirmed
    assert context.identities(include_probable=True) is not confirmed


def test_the_context_leaves_the_associations_and_their_links_out(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    builder = InvestigationBuilder(investigation_connection)
    address = builder.address("8 PLACE DES ASSOCIATIONS 31000 TOULOUSE")
    club = builder.company("AMICALE FICTIVE DES PECHEURS")
    builder.legal_category(club, "9220")
    company = builder.company("ACME PLOMBERIE")
    president = builder.person("Jean", "DUPONT")
    builder.registered_office(club, address)
    builder.registered_office(company, address)
    builder.mandate(president, club, "Président")

    # WHEN
    context = builder.context()

    # THEN
    assert context.entity(club) is None
    assert [entity.identifier for entity in context.entities_of(EntityKind.COMPANY)] == [company]
    assert [entity.identifier for entity in context.neighbours(address)] == [company]
    assert context.links_of(president) == []
