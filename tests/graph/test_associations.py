from datetime import UTC, datetime

import pytest

from lacis.graph.associations import is_association
from lacis.storage.entities import Attributes, Entity, EntityKind

COLLECTED_AT = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)


def entity_of(kind: EntityKind, attributes: Attributes) -> Entity:
    return Entity("entity:1", kind, "AMICALE FICTIVE", attributes, COLLECTED_AT, COLLECTED_AT)


@pytest.mark.parametrize("legal_form", ["9210", "9220", "9221", "9222", "9223", "9230", "9260"])
def test_a_company_of_the_category_92_is_an_association(legal_form: str) -> None:
    # GIVEN
    company = entity_of(EntityKind.COMPANY, {"legal_form": legal_form})

    # WHEN
    found = is_association(company)

    # THEN
    assert found


@pytest.mark.parametrize(
    "attributes",
    [
        {"legal_form": "5710"},
        {"legal_form": "9224"},
        {"legal_form": "9240"},
        {"legal_form": None},
        {},
    ],
)
def test_a_company_outside_the_associations_is_not_one(attributes: Attributes) -> None:
    # GIVEN
    company = entity_of(EntityKind.COMPANY, attributes)

    # WHEN
    found = is_association(company)

    # THEN
    assert not found


def test_an_entity_other_than_a_company_is_never_an_association() -> None:
    # GIVEN
    establishment = entity_of(EntityKind.ESTABLISHMENT, {"legal_form": "9220"})

    # WHEN
    found = is_association(establishment)

    # THEN
    assert not found
