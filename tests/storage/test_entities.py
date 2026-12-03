from collections.abc import Callable

import pytest

from lacis.storage.entities import (
    CollectedEntity,
    CollectedLink,
    EntityKind,
    InvalidIdentifierError,
    InvalidLinkError,
    LinkKind,
    address_identifier,
    company_identifier,
    establishment_identifier,
    establishment_of_link,
    foreign_company_identifier,
    kind_of,
    located_at_link,
    mandate_link,
    person_identifier,
    registered_office_link,
    same_person_link,
)


def test_a_company_is_identified_by_its_siren() -> None:
    # WHEN
    identifier = company_identifier("222 222 222")

    # THEN
    assert identifier == "company:222222222"


def test_an_establishment_is_identified_by_its_siret() -> None:
    # WHEN
    identifier = establishment_identifier("222 222 222 00015")

    # THEN
    assert identifier == "establishment:22222222200015"


@pytest.mark.parametrize("siren", ["22222222", "2222222222", "22222222A", ""])
def test_a_malformed_siren_is_refused(siren: str) -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        company_identifier(siren)

    # THEN
    assert "9 digits" in str(refusal.value)


@pytest.mark.parametrize("siret", ["2222222220001", "22222222200015X"])
def test_a_malformed_siret_is_refused(siret: str) -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        establishment_identifier(siret)

    # THEN
    assert "14 digits" in str(refusal.value)


def test_a_person_is_identified_by_name_month_of_birth_and_company() -> None:
    # WHEN
    jean = person_identifier("DUPONT", "Jean", "1980-05", "222222222")

    # THEN
    assert jean.startswith("person:")
    assert jean == person_identifier("Dupont", "jean", "1980-05", "222 222 222")
    assert jean != person_identifier("DUPONT", "Jean Pierre", "1980-05", "222222222")
    assert jean != person_identifier("DUPONT", "Jean", "1980-06", "222222222")
    assert jean != person_identifier("DUPONT", "Jean", None, "222222222")
    assert jean != person_identifier("DUPONT", "Jean", "1980-05", "333333333")


def test_namesakes_without_month_of_birth_in_two_companies_are_two_people() -> None:
    # WHEN
    first = person_identifier("DUPONT", "Jean", None, "222222222")
    second = person_identifier("DUPONT", "Jean", None, "333333333")

    # THEN
    assert first != second


def test_a_person_needs_the_siren_of_their_company() -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        person_identifier("DUPONT", "Jean", "1980-05", "22222222")

    # THEN
    assert "9 digits" in str(refusal.value)


@pytest.mark.parametrize("month_of_birth", ["1980-5", "1980-13", "05/1980", "1980"])
def test_a_malformed_month_of_birth_is_refused(month_of_birth: str) -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        person_identifier("DUPONT", "Jean", month_of_birth, "222222222")

    # THEN
    assert "YYYY-MM" in str(refusal.value)


def test_a_person_needs_a_last_name() -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        person_identifier(" ", "Jean", None, "222222222")

    # THEN
    assert "last name" in str(refusal.value)


def test_an_address_is_identified_by_its_comparison_key() -> None:
    # WHEN
    address = address_identifier("12 rue des Lilas 31000 Toulouse")

    # THEN
    assert address.startswith("address:")
    assert address == address_identifier("12, RUE DES LILAS, 31000 TOULOUSE")
    assert address == address_identifier("12 R DES LILAS 31000 TOULOUSE CEDEX 9")
    assert address != address_identifier("14 rue des Lilas 31000 Toulouse")


def test_an_address_without_words_is_refused() -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        address_identifier(" , ")

    # THEN
    assert str(refusal.value) == "An address cannot be empty"


def test_a_foreign_company_is_identified_by_its_name_and_country() -> None:
    # WHEN
    invest = foreign_company_identifier("DUPONT INVEST LTD", "Royaume-Uni")

    # THEN
    assert invest.startswith("foreign_company:")
    assert invest == foreign_company_identifier("Dupont Invest Ltd.", "ROYAUME UNI")
    assert invest == foreign_company_identifier("DUPONT INVEST LIMITED", "Royaume-Uni")
    assert invest != foreign_company_identifier("DUPONT INVEST LTD", "Irlande")


def test_a_foreign_company_without_a_name_is_refused() -> None:
    # WHEN
    with pytest.raises(InvalidIdentifierError) as refusal:
        foreign_company_identifier("", "Irlande")

    # THEN
    assert str(refusal.value) == "A foreign company needs a name"


@pytest.mark.parametrize(
    ("entity_identifier", "kind"),
    [
        ("company:222222222", EntityKind.COMPANY),
        ("establishment:22222222200015", EntityKind.ESTABLISHMENT),
        (person_identifier("DUPONT", "Jean", "1980-05", "222222222"), EntityKind.PERSON),
        (address_identifier("12 rue des Lilas"), EntityKind.ADDRESS),
        (
            foreign_company_identifier("DUPONT INVEST LTD", "Royaume-Uni"),
            EntityKind.FOREIGN_COMPANY,
        ),
    ],
)
def test_the_kind_is_read_from_the_identifier(entity_identifier: str, kind: EntityKind) -> None:
    # WHEN
    found = kind_of(entity_identifier)

    # THEN
    assert found is kind
    assert CollectedEntity(entity_identifier, "label").kind is kind


JEAN = person_identifier("DUPONT", "Jean", "1980-05", "222222222")
JEAN_PIERRE = person_identifier("DUPONT", "Jean Pierre", "1980-05", "111111111")
DUPONT_SERVICES = company_identifier("222222222")
ACME = company_identifier("111111111")
SIEGE = establishment_identifier("22222222200015")
LILAS = address_identifier("12 rue des Lilas 31000 Toulouse")
INVEST = foreign_company_identifier("DUPONT INVEST LTD", "Royaume-Uni")


@pytest.mark.parametrize(
    ("create_link", "kind"),
    [
        (lambda: mandate_link(JEAN, DUPONT_SERVICES, "Président"), LinkKind.MANDATE),
        (lambda: mandate_link(DUPONT_SERVICES, ACME, "Associé"), LinkKind.MANDATE),
        (lambda: mandate_link(INVEST, ACME, "Associé"), LinkKind.MANDATE),
        (lambda: registered_office_link(DUPONT_SERVICES, LILAS), LinkKind.REGISTERED_OFFICE),
        (lambda: located_at_link(SIEGE, LILAS), LinkKind.LOCATED_AT),
        (lambda: establishment_of_link(SIEGE, DUPONT_SERVICES), LinkKind.ESTABLISHMENT_OF),
        (lambda: same_person_link(JEAN, JEAN_PIERRE), LinkKind.SAME_PERSON),
    ],
    ids=[
        "director of a company",
        "company partner of a company",
        "foreign company partner of a company",
        "registered office",
        "establishment located at an address",
        "establishment of a company",
        "same person",
    ],
)
def test_every_link_kind_connects_its_entity_kinds(
    create_link: Callable[[], CollectedLink], kind: LinkKind
) -> None:
    # WHEN
    link = create_link()

    # THEN
    assert link.kind is kind
    assert link.identifier.startswith("link:")


@pytest.mark.parametrize(
    "create_link",
    [
        lambda: mandate_link(LILAS, DUPONT_SERVICES, "Président"),
        lambda: mandate_link(JEAN, LILAS, "Président"),
        lambda: registered_office_link(SIEGE, LILAS),
        lambda: located_at_link(DUPONT_SERVICES, LILAS),
        lambda: establishment_of_link(ACME, DUPONT_SERVICES),
        lambda: same_person_link(JEAN, DUPONT_SERVICES),
    ],
    ids=[
        "address as director",
        "mandate on an address",
        "registered office of an establishment",
        "company located like an establishment",
        "company as establishment",
        "same person with a company",
    ],
)
def test_a_link_between_the_wrong_entity_kinds_is_refused(
    create_link: Callable[[], CollectedLink],
) -> None:
    # WHEN
    with pytest.raises(InvalidLinkError) as refusal:
        create_link()

    # THEN
    assert "cannot go from" in str(refusal.value)


def test_a_mandate_needs_a_role() -> None:
    # WHEN
    with pytest.raises(InvalidLinkError) as refusal:
        mandate_link(JEAN, DUPONT_SERVICES, "  ")

    # THEN
    assert str(refusal.value) == "A mandate has a role, and only a mandate has one"


def test_a_link_other_than_a_mandate_has_no_role() -> None:
    # WHEN
    with pytest.raises(InvalidLinkError) as refusal:
        CollectedLink(SIEGE, LILAS, LinkKind.LOCATED_AT, "Siège")

    # THEN
    assert str(refusal.value) == "A mandate has a role, and only a mandate has one"


def test_an_entity_cannot_be_linked_to_itself() -> None:
    # WHEN
    with pytest.raises(InvalidLinkError) as refusal:
        same_person_link(JEAN, JEAN)

    # THEN
    assert "two different entities" in str(refusal.value)


def test_the_role_is_part_of_the_mandate_identity() -> None:
    # WHEN
    president = mandate_link(JEAN, DUPONT_SERVICES, "Président")

    # THEN
    assert president.identifier == mandate_link(JEAN, DUPONT_SERVICES, " Président ").identifier
    assert president.identifier == mandate_link(JEAN, DUPONT_SERVICES, "PRESIDENT").identifier
    assert president.identifier != mandate_link(JEAN, DUPONT_SERVICES, "Gérant").identifier


def test_same_person_links_do_not_depend_on_the_order_of_the_people() -> None:
    # WHEN
    forward = same_person_link(JEAN, JEAN_PIERRE)
    backward = same_person_link(JEAN_PIERRE, JEAN)

    # THEN
    assert forward == backward
