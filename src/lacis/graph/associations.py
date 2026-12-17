from lacis.storage.entities import Entity, EntityKind

ASSOCIATION_CATEGORY_PREFIX = "92"
CATEGORIES_OUTSIDE_ASSOCIATION_LAW = frozenset({"9224", "9240"})


def is_association(entity: Entity) -> bool:
    legal_form = entity.attributes.get("legal_form")

    return (
        entity.kind is EntityKind.COMPANY
        and isinstance(legal_form, str)
        and legal_form.startswith(ASSOCIATION_CATEGORY_PREFIX)
        and legal_form not in CATEGORIES_OUTSIDE_ASSOCIATION_LAW
    )
