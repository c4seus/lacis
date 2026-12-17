import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum

from lacis.collectors.endpoints import FROZEN_RECORD_URL
from lacis.storage.comparison_keys import company_name_key, person_name_key

PUBLICATIONS_KEY = "Publications"
PUBLICATION_DATE_KEY = "DatePublication"
RECORDS_KEY = "PublicationDetail"
LEGAL_BASIS_PATTERN = re.compile(
    r"^(?P<act>.+?) du (?P<day>\d{2})/(?P<month>\d{2})/(?P<year>\d{4}) \((?P<regime>.+)\)$"
)
FRENCH_IDENTIFIER_PATTERN = re.compile(
    r"\b(?:SIREN|SIRET)\b\D{0,40}?(\d(?:[\s.]?\d){8,13})", re.IGNORECASE
)
SIREN_LENGTH = 9
LAST_MONTH = 12
PERSON_KEY_PREFIX = "personne:"
COMPANY_KEY_PREFIX = "entreprise:"
SIREN_KEY_PREFIX = "siren:"

type Values = list[dict[str, object]]


class FreezeNature(StrEnum):
    PERSON = "Personne physique"
    ORGANISATION = "Personne morale"


@dataclass(frozen=True)
class BirthDate:
    year: int
    month: int | None = None
    day: int | None = None

    @property
    def written(self) -> str:
        if self.month is None:
            return str(self.year)
        month = f"{self.month:02d}/{self.year}"

        return month if self.day is None else f"{self.day:02d}/{month}"


@dataclass(frozen=True)
class LegalBasis:
    label: str
    act: str = ""
    adopted_on: date | None = None
    regime: str = ""


@dataclass(frozen=True)
class FrozenRecord:
    identifier: int
    nature: str
    name: str
    first_names: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    birth_dates: tuple[BirthDate, ...] = ()
    nationalities: tuple[str, ...] = ()
    identifications: tuple[str, ...] = ()
    legal_bases: tuple[LegalBasis, ...] = ()
    published: str = field(default="", compare=False, repr=False)

    @property
    def full_name(self) -> str:
        first_names = self.first_names[0] if self.first_names else ""

        return " ".join(part for part in (self.name, first_names) if part)

    @property
    def url(self) -> str:
        return FROZEN_RECORD_URL.format(identifier=self.identifier)

    @property
    def regimes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(basis.regime for basis in self.legal_bases))

    @property
    def first_basis(self) -> LegalBasis | None:
        dated = [basis for basis in self.legal_bases if basis.adopted_on is not None]

        return min(dated, key=lambda basis: basis.adopted_on or date.max, default=None)

    @property
    def listed_on(self) -> date | None:
        basis = self.first_basis

        return None if basis is None else basis.adopted_on

    @property
    def sirens(self) -> frozenset[str]:
        return frozenset(siren for text in self.identifications for siren in sirens_in(text))


@dataclass(frozen=True)
class PublishedRegister:
    published_at: str | None
    records: tuple[object, ...]


def published_register(body: bytes) -> PublishedRegister | None:
    try:
        publications = json.loads(body)[PUBLICATIONS_KEY]
        records = publications[RECORDS_KEY]
    except (KeyError, TypeError, ValueError):
        return None

    if not isinstance(records, list):
        return None
    published_at = publications.get(PUBLICATION_DATE_KEY)

    return PublishedRegister(
        published_at if isinstance(published_at, str) else None, tuple(records)
    )


def sirens_in(text: str) -> set[str]:
    return {
        re.sub(r"\D", "", found[1])[:SIREN_LENGTH]
        for found in FRENCH_IDENTIFIER_PATTERN.finditer(text)
    }


def values_of(data: dict[str, object], field_type: str) -> Values:
    details = data.get("RegistreDetail")
    values: Values = []

    if not isinstance(details, list):
        return values

    for detail in details:
        if not isinstance(detail, dict) or detail.get("TypeChamp") != field_type:
            continue
        items = detail.get("Valeur")

        if isinstance(items, list):
            values.extend(item for item in items if isinstance(item, dict))

    return values


def text_of(item: dict[str, object], key: str) -> str:
    value = item.get(key)

    return " ".join(value.split()) if isinstance(value, str) else ""


def texts_of(data: dict[str, object], field_type: str, key: str) -> tuple[str, ...]:
    return tuple(text for item in values_of(data, field_type) if (text := text_of(item, key)))


def number_in(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def birth_date(item: dict[str, object]) -> BirthDate | None:
    year = number_in(text_of(item, "Annee"))

    if year is None:
        return None
    month = number_in(text_of(item, "Mois"))

    if month is None or not 1 <= month <= LAST_MONTH:
        return BirthDate(year)

    return BirthDate(year, month, number_in(text_of(item, "Jour")))


def legal_basis(label: str) -> LegalBasis:
    found = LEGAL_BASIS_PATTERN.match(label)

    if found is None:
        return LegalBasis(label, regime=label)

    try:
        adopted_on: date | None = date(int(found["year"]), int(found["month"]), int(found["day"]))
    except ValueError:
        adopted_on = None

    return LegalBasis(label, found["act"].strip(), adopted_on, found["regime"].strip())


def identification_of(item: dict[str, object]) -> str:
    parts = (text_of(item, "Commentaire"), text_of(item, "Identification"))

    return " ".join(part for part in parts if part)


def record_identifier(value: object) -> int | None:
    if isinstance(value, bool):
        return None

    if isinstance(value, int):
        return value

    return int(value) if isinstance(value, str) and value.isdigit() else None


def frozen_record(data: object) -> FrozenRecord | None:
    if not isinstance(data, dict):
        return None
    identifier = record_identifier(data.get("IdRegistre"))
    nature, name = data.get("Nature"), data.get("Nom")

    if identifier is None or not isinstance(nature, str) or not isinstance(name, str):
        return None
    births = [birth_date(item) for item in values_of(data, "DATE_DE_NAISSANCE")]
    identifications = [identification_of(item) for item in values_of(data, "IDENTIFICATION")]

    return FrozenRecord(
        identifier,
        " ".join(nature.split()),
        " ".join(name.split()),
        texts_of(data, "PRENOM", "Prenom"),
        texts_of(data, "ALIAS", "Alias"),
        tuple(birth for birth in births if birth is not None),
        texts_of(data, "NATIONALITE", "Pays"),
        tuple(text for text in identifications if text),
        tuple(
            legal_basis(label)
            for label in texts_of(data, "FONDEMENT_JURIDIQUE", "FondementJuridiqueLabel")
        ),
        json.dumps(data, ensure_ascii=False),
    )


def published_record(text: str) -> FrozenRecord | None:
    try:
        record = frozen_record(json.loads(text))
    except ValueError:
        return None

    return None if record is None else replace(record, published=text)


def search_keys(record: FrozenRecord) -> frozenset[str]:
    names = (record.name, *record.aliases)

    if record.nature == FreezeNature.PERSON:
        return frozenset(
            f"{PERSON_KEY_PREFIX}{word}"
            for name in names
            for word in person_name_key(name).split()
        )

    if record.nature != FreezeNature.ORGANISATION:
        return frozenset()
    company_keys = {company_name_key(name) for name in names} - {""}

    return frozenset(
        {
            *(f"{COMPANY_KEY_PREFIX}{key}" for key in company_keys),
            *(f"{SIREN_KEY_PREFIX}{siren}" for siren in record.sirens),
        }
    )
