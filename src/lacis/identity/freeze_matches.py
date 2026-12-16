from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from lacis.collectors.freeze_records import (
    COMPANY_KEY_PREFIX,
    PERSON_KEY_PREFIX,
    SIREN_KEY_PREFIX,
    FreezeNature,
    FrozenRecord,
)
from lacis.graph.mapping import spaced_siren
from lacis.identity.homonyms import (
    CONFIDENCE_ORDER,
    Confidence,
    FirstNameRelation,
    PersonIdentity,
    first_name_relation,
    written_month,
)
from lacis.identity.nationalities import NationalityAgreement, nationality_agreement
from lacis.storage.asset_freezes import AssetFreezeStore, LocalCopy, open_asset_freezes
from lacis.storage.comparison_keys import company_name_key, person_name_key
from lacis.storage.entities import Entity, EntityKind

CHECKED_KINDS = frozenset({EntityKind.PERSON, EntityKind.COMPANY, EntityKind.FOREIGN_COMPANY})
SHORTEST_SEARCHED_WORD = 3
RELATION_ORDER = (FirstNameRelation.SAME, FirstNameRelation.COMPOUND, FirstNameRelation.UNKNOWN)


class BirthAgreement(StrEnum):
    SAME_MONTH = "month"
    SAME_YEAR = "year"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FreezeMatch:
    entity: str
    label: str
    kind: EntityKind
    record: FrozenRecord
    confidence: Confidence
    reasons: tuple[str, ...]

    @property
    def key(self) -> tuple[str, int]:
        return self.entity, self.record.identifier


@dataclass(frozen=True)
class FreezeCheck:
    local_copy: LocalCopy | None = None
    compared: tuple[str, ...] = ()
    unchecked: tuple[str, ...] = ()
    matches: tuple[FreezeMatch, ...] = ()
    siren_only: tuple[str, ...] = ()


@dataclass(frozen=True)
class NameAgreement:
    relation: FirstNameRelation
    reasons: tuple[str, ...]


def first_names_reason(relation: FirstNameRelation, own: str, listed: str) -> str:
    if relation is FirstNameRelation.SAME:
        return "Mêmes prénoms"

    if relation is FirstNameRelation.COMPOUND:
        shorter, longer = sorted((own, listed), key=len)

        return f"Prénom composé\u00a0: {shorter} / {longer}"

    return "Prénoms inconnus d'un côté"


def listed_name_agreement(person: PersonIdentity, record: FrozenRecord) -> NameAgreement | None:
    if person_name_key(record.name) != person.last_name:
        return None
    agreements = [
        (relation, first_names)
        for first_names in record.first_names or ("",)
        if (relation := first_name_relation(person.first_names, words_of(first_names))) is not None
    ]

    if not agreements:
        return None
    relation, first_names = min(agreements, key=lambda found: RELATION_ORDER.index(found[0]))
    reason = first_names_reason(relation, person.written_first_names, first_names)

    return NameAgreement(relation, ("Même nom de famille", reason))


def words_of(name: str) -> tuple[str, ...]:
    return tuple(person_name_key(name).split())


def name_agreement(person: PersonIdentity, record: FrozenRecord) -> NameAgreement | None:
    listed = listed_name_agreement(person, record)

    if listed is not None:
        return listed

    if not person.first_names:
        return None
    full_name = sorted((*words_of(person.last_name), *person.first_names))

    if not record.first_names and sorted(words_of(record.name)) == full_name:
        return NameAgreement(FirstNameRelation.SAME, ("Même nom complet",))

    for alias in record.aliases:
        if sorted(words_of(alias)) == full_name:
            return NameAgreement(FirstNameRelation.SAME, (f"Alias du registre\u00a0: {alias}",))

    return None


def birth_agreement(birth_month: str | None, record: FrozenRecord) -> BirthAgreement | None:
    year, _, month = (birth_month or "").partition("-")

    if not (year.isdigit() and month.isdigit()) or not record.birth_dates:
        return BirthAgreement.UNKNOWN
    known = {(born.year, born.month) for born in record.birth_dates}

    if (int(year), int(month)) in known:
        return BirthAgreement.SAME_MONTH

    if (int(year), None) in known:
        return BirthAgreement.SAME_YEAR

    return None


def birth_reason(agreement: BirthAgreement, birth_month: str | None) -> str:
    if agreement is BirthAgreement.SAME_MONTH and birth_month:
        return f"Même mois de naissance ({written_month(birth_month)})"

    if agreement is BirthAgreement.SAME_YEAR and birth_month:
        return f"Même année de naissance ({birth_month[:4]})"

    return "Date de naissance inconnue d'un côté"


def nationality_reason(
    agreement: NationalityAgreement, nationality: str, record: FrozenRecord
) -> str:
    countries = ", ".join(record.nationalities)

    if agreement is NationalityAgreement.SAME:
        return f"Même nationalité ({countries})"

    if agreement is NationalityAgreement.DIFFERENT:
        return f"Nationalités différentes\u00a0: {nationality} / {countries}"

    if nationality and countries:
        return f"Nationalités non comparées\u00a0: {nationality} / {countries}"

    return "Nationalité inconnue d'un côté"


def person_confidence(
    names: NameAgreement, birth: BirthAgreement, nationality: NationalityAgreement
) -> Confidence:
    identity_known = names.relation is not FirstNameRelation.UNKNOWN
    same_nationality = nationality is NationalityAgreement.SAME

    if identity_known and birth is BirthAgreement.SAME_MONTH:
        return Confidence.CERTAIN if same_nationality else Confidence.PROBABLE

    if identity_known and birth is BirthAgreement.SAME_YEAR and same_nationality:
        return Confidence.PROBABLE

    return Confidence.WEAK


def person_match(person: Entity, record: FrozenRecord) -> FreezeMatch | None:
    if record.nature != FreezeNature.PERSON:
        return None
    identity = PersonIdentity.of(person)
    names = name_agreement(identity, record)
    birth = birth_agreement(identity.birth_month, record)

    if names is None or birth is None:
        return None
    written_nationality = person.attributes.get("nationality")
    nationality = written_nationality if isinstance(written_nationality, str) else ""
    agreement = nationality_agreement(nationality, record.nationalities)

    return FreezeMatch(
        person.identifier,
        person.label,
        person.kind,
        record,
        person_confidence(names, birth, agreement),
        (
            *names.reasons,
            birth_reason(birth, identity.birth_month),
            nationality_reason(agreement, nationality, record),
        ),
    )


def company_name(company: Entity) -> str:
    if company.attributes.get("diffusible") is False:
        return ""

    return company_name_key(company.label)


def company_siren(company: Entity) -> str:
    siren = company.attributes.get("siren")

    return siren if company.kind is EntityKind.COMPANY and isinstance(siren, str) else ""


def company_name_reason(company: Entity, record: FrozenRecord) -> str:
    name = company_name(company)

    if not name:
        return ""

    if company_name_key(record.name) == name:
        return "Même dénomination"

    for alias in record.aliases:
        if company_name_key(alias) == name:
            return f"Alias du registre\u00a0: {alias}"

    return ""


def other_name_reason(company: Entity, record: FrozenRecord) -> str:
    if not company_name(company):
        return "Dénomination non diffusée"

    return f"Dénominations différentes\u00a0: {company.label} / {record.name}"


def company_match(company: Entity, record: FrozenRecord) -> FreezeMatch | None:
    if record.nature != FreezeNature.ORGANISATION:
        return None
    named = company_name_reason(company, record)
    siren = company_siren(company)

    if siren and record.sirens:
        if siren not in record.sirens:
            return None
        confidence = Confidence.CERTAIN if named else Confidence.PROBABLE
        reasons = (
            f"Même SIREN ({spaced_siren(siren)})",
            named or other_name_reason(company, record),
        )
    elif named:
        confidence = Confidence.WEAK
        reasons = (
            named,
            "SIREN absent de la fiche du registre" if siren else "Pas de SIREN à comparer",
        )
    else:
        return None

    return FreezeMatch(
        company.identifier, company.label, company.kind, record, confidence, reasons
    )


def entity_match(entity: Entity, record: FrozenRecord) -> FreezeMatch | None:
    if entity.kind is EntityKind.PERSON:
        return person_match(entity, record)

    return company_match(entity, record)


def company_search_keys(company: Entity) -> frozenset[str]:
    name, siren = company_name(company), company_siren(company)
    keys = {
        f"{COMPANY_KEY_PREFIX}{name}" if name else "",
        f"{SIREN_KEY_PREFIX}{siren}" if siren else "",
    }

    return frozenset(keys - {""})


def search_keys_of(entity: Entity) -> frozenset[str]:
    if entity.kind is EntityKind.PERSON:
        return person_search_keys(entity)

    return company_search_keys(entity)


def person_search_keys(person: Entity) -> frozenset[str]:
    words = words_of(PersonIdentity.of(person).last_name)
    searched = [word for word in words if len(word) >= SHORTEST_SEARCHED_WORD] or words

    return frozenset(f"{PERSON_KEY_PREFIX}{word}" for word in searched)


def match_order(match: FreezeMatch) -> tuple[int, str, str, int]:
    return (
        CONFIDENCE_ORDER.index(match.confidence),
        match.label.casefold(),
        match.entity,
        match.record.identifier,
    )


def freeze_check(entities: list[Entity], store: AssetFreezeStore | None) -> FreezeCheck:
    checked = [entity for entity in entities if entity.kind in CHECKED_KINDS]
    local_copy = None if store is None else store.local_copy()

    if store is None or local_copy is None:
        return FreezeCheck(unchecked=tuple(entity.identifier for entity in checked))
    keys = {entity.identifier: search_keys_of(entity) for entity in checked}
    found = store.records_found(key for searched in keys.values() for key in searched)
    matches: list[FreezeMatch] = []

    for entity in checked:
        records = {
            record.identifier: record
            for key in keys[entity.identifier]
            for record in found.get(key, ())
        }
        matches.extend(
            match
            for record in records.values()
            if (match := entity_match(entity, record)) is not None
        )

    return FreezeCheck(
        local_copy,
        tuple(entity.identifier for entity in checked if keys[entity.identifier]),
        tuple(entity.identifier for entity in checked if not keys[entity.identifier]),
        tuple(sorted(matches, key=match_order)),
        tuple(
            entity.identifier
            for entity in checked
            if company_siren(entity) and not company_name(entity)
        ),
    )


def measure_of(record: FrozenRecord) -> str:
    regimes = " / ".join(record.regimes) or "Régime non précisé"
    listed_on = record.listed_on

    if listed_on is None:
        return regimes

    return f"{regimes}, depuis le {listed_on:%d/%m/%Y}"


def pending_matches(check: FreezeCheck, decided: set[tuple[str, int]]) -> tuple[FreezeMatch, ...]:
    return tuple(match for match in check.matches if match.key not in decided)


def checked_against(path: Path, entities: list[Entity]) -> FreezeCheck:
    if not path.exists():
        return freeze_check(entities, None)

    with open_asset_freezes(path) as connection:
        return freeze_check(entities, AssetFreezeStore(connection))
