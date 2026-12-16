import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from lacis.collectors.fictional_records import FictionalFreeze
from lacis.collectors.freeze_records import FrozenRecord, frozen_record
from lacis.identity.freeze_matches import (
    FreezeCheck,
    checked_against,
    freeze_check,
    person_match,
    person_search_keys,
)
from lacis.identity.homonyms import Confidence
from lacis.storage.asset_freezes import AssetFreezeStore, open_asset_freezes
from lacis.storage.entities import Attributes, Entity, EntityKind, person_identifier
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
PUBLISHED_AT = datetime(2026, 11, 28, 10, 15, tzinfo=UTC)
ACT = "(UE) 2026/9001 du 12/03/2026 (UE Régime fictif - R (UE) 2026/9000)"
REGISTER_URL = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/fichier"


def person(
    last_name: str,
    first_names: str,
    birth_month: str | None,
    nationality: str | None = "Française",
) -> Entity:
    attributes: Attributes = {
        "last_name": last_name,
        "first_names": first_names,
        "birth_month": birth_month,
        "nationality": nationality,
    }
    month = birth_month if birth_month and len(birth_month) == len("1970-04") else None

    return Entity(
        person_identifier(last_name or "INCONNU", first_names, month, "987654321"),
        EntityKind.PERSON,
        f"{first_names} {last_name.upper()}".strip(),
        attributes,
        NOW,
        NOW,
    )


BASE_FREEZE = FictionalFreeze(
    90001,
    "Personne physique",
    "EXEMPLE-FICTIF",
    "Jean",
    birth_dates=("1970-04-02",),
    nationalities=("FRANCE",),
    legal_bases=(ACT,),
)


def listed_freeze(identifier: int = 90001, **changes: Any) -> FictionalFreeze:
    return replace(BASE_FREEZE, identifier=identifier, **changes)


def listed(**changes: Any) -> FrozenRecord:
    record = frozen_record(listed_freeze(**changes).record())

    assert record is not None

    return record


JEAN = person("Exemple-Fictif", "Jean", "1970-04")


def test_an_exact_match_is_certain_and_says_why() -> None:
    # WHEN
    match = person_match(JEAN, listed())

    # THEN
    assert match is not None
    assert match.confidence is Confidence.CERTAIN
    assert match.reasons == (
        "Même nom de famille",
        "Mêmes prénoms",
        "Même mois de naissance (04/1970)",
        "Même nationalité (FRANCE)",
    )
    assert match.key == (JEAN.identifier, 90001)
    assert match.label == "Jean EXEMPLE-FICTIF"


def test_a_homonym_with_another_date_of_birth_is_not_a_match() -> None:
    # WHEN
    match = person_match(JEAN, listed(birth_dates=("1962-07-30",)))

    # THEN
    assert match is None


def test_one_published_date_of_birth_that_agrees_is_enough() -> None:
    # WHEN
    match = person_match(JEAN, listed(birth_dates=("1962-07-30", "1970-04-02")))

    # THEN
    assert match is not None
    assert match.confidence is Confidence.CERTAIN


@pytest.mark.parametrize(
    ("entity", "record"),
    [
        (person("Exemple-Fictif", "Jean", None), listed()),
        (JEAN, listed(birth_dates=())),
        (person("Exemple-Fictif", "Jean", "1970"), listed()),
        (person("Exemple-Fictif", "Jean", None, None), listed(nationalities=())),
    ],
)
def test_a_match_on_the_name_alone_is_never_above_weak(
    entity: Entity, record: FrozenRecord
) -> None:
    # WHEN
    match = person_match(entity, record)

    # THEN
    assert match is not None
    assert match.confidence is Confidence.WEAK
    assert "Date de naissance inconnue d'un côté" in match.reasons


def test_the_same_month_of_birth_without_nationality_is_probable() -> None:
    # WHEN
    match = person_match(person("Exemple-Fictif", "Jean", "1970-04", None), listed())

    # THEN
    assert match is not None
    assert match.confidence is Confidence.PROBABLE
    assert match.reasons[-1] == "Nationalité inconnue d'un côté"


def test_a_different_nationality_lowers_the_confidence_and_is_said() -> None:
    # WHEN
    match = person_match(JEAN, listed(nationalities=("RUSSIE",)))

    # THEN
    assert match is not None
    assert match.confidence is Confidence.PROBABLE
    assert match.reasons[-1] == "Nationalités différentes\u00a0: Française / RUSSIE"


def test_nationalities_that_cannot_be_compared_are_said() -> None:
    # WHEN
    match = person_match(JEAN, listed(nationalities=("ATLANTIDE",)))

    # THEN
    assert match is not None
    assert match.confidence is Confidence.PROBABLE
    assert match.reasons[-1] == "Nationalités non comparées\u00a0: Française / ATLANTIDE"


@pytest.mark.parametrize(
    ("nationalities", "confidence"),
    [(("FRANCE",), Confidence.PROBABLE), ((), Confidence.WEAK)],
)
def test_the_year_of_birth_alone_needs_the_nationality_to_be_probable(
    nationalities: tuple[str, ...], confidence: Confidence
) -> None:
    # WHEN
    match = person_match(JEAN, listed(birth_dates=("1970",), nationalities=nationalities))

    # THEN
    assert match is not None
    assert match.confidence is confidence
    assert match.reasons[2] == "Même année de naissance (1970)"


def test_a_compound_first_name_is_a_match_and_is_said() -> None:
    # WHEN
    match = person_match(JEAN, listed(first_names="Jean Paul"))

    # THEN
    assert match is not None
    assert match.confidence is Confidence.CERTAIN
    assert match.reasons[1] == "Prénom composé\u00a0: Jean / Jean Paul"


def test_unknown_first_names_keep_the_match_weak() -> None:
    # WHEN
    match = person_match(person("Exemple-Fictif", "", "1970-04"), listed())

    # THEN
    assert match is not None
    assert match.confidence is Confidence.WEAK
    assert match.reasons[1] == "Prénoms inconnus d'un côté"


def test_other_first_names_are_not_a_match() -> None:
    # WHEN
    match = person_match(JEAN, listed(first_names="Anne"))

    # THEN
    assert match is None


def test_a_full_name_published_without_first_names_is_a_match() -> None:
    # WHEN
    match = person_match(JEAN, listed(name="Jean EXEMPLE-FICTIF", first_names=""))

    # THEN
    assert match is not None
    assert match.confidence is Confidence.CERTAIN
    assert match.reasons[0] == "Même nom complet"


def test_an_alias_is_a_match_and_is_said() -> None:
    # WHEN
    match = person_match(
        JEAN, listed(name="PRIMEIRO-FICTICIO", aliases=("Outro NOME", "Jean EXEMPLE-FICTIF"))
    )

    # THEN
    assert match is not None
    assert match.confidence is Confidence.CERTAIN
    assert match.reasons[0] == "Alias du registre\u00a0: Jean EXEMPLE-FICTIF"


@pytest.mark.parametrize(
    "record",
    [
        listed(name="PRIMEIRO-FICTICIO", aliases=("Outro NOME",)),
        listed(nature="Personne morale"),
    ],
)
def test_other_names_and_entities_are_not_matches(record: FrozenRecord) -> None:
    # WHEN
    match = person_match(JEAN, record)

    # THEN
    assert match is None


def test_a_person_without_first_names_is_not_matched_on_aliases() -> None:
    # WHEN
    match = person_match(
        person("Exemple-Fictif", "", "1970-04"),
        listed(name="PRIMEIRO-FICTICIO", aliases=("EXEMPLE-FICTIF",)),
    )

    # THEN
    assert match is None


@pytest.mark.parametrize(
    ("last_name", "keys"),
    [
        ("Exemple-Fictif", {"personne:EXEMPLE", "personne:FICTIF"}),
        ("Al Exemple", {"personne:EXEMPLE"}),
        ("Li", {"personne:LI"}),
        ("", set()),
    ],
)
def test_people_are_searched_by_the_meaningful_words_of_their_last_name(
    last_name: str, keys: set[str]
) -> None:
    # WHEN
    searched = person_search_keys(person(last_name, "Jean", "1970-04"))

    # THEN
    assert searched == keys


@pytest.fixture
def register_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with open_asset_freezes(tmp_path / "asset-freezes.sqlite") as connection:
        yield connection


def keep(connection: sqlite3.Connection, *freezes: FictionalFreeze) -> None:
    records = [freeze.record() for freeze in freezes]
    body = json.dumps({"Publications": {"PublicationDetail": records}}).encode()
    response = ResponseStore(connection).save(
        CollectedResponse(ResponseSource.ASSET_FREEZES, REGISTER_URL, body, NOW)
    )
    AssetFreezeStore(connection).keep(PUBLISHED_AT, records, response)


def test_without_register_every_person_is_left_unchecked(
    register_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    entities = [JEAN, person("Modèle-Fictif", "Anne", "1980-01")]

    # WHEN
    without_store = freeze_check(entities, None)
    without_copy = freeze_check(entities, AssetFreezeStore(register_connection))

    # THEN
    assert without_store == without_copy
    assert without_store == FreezeCheck(unchecked=(JEAN.identifier, entities[1].identifier))


def test_the_people_are_compared_with_the_kept_register(
    register_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    keep(
        register_connection,
        listed_freeze(90001, nationalities=()),
        listed_freeze(90002, first_names="Jean Paul"),
        listed_freeze(90003, name="MODÈLE-FICTIF", first_names="Anne", birth_dates=("1962",)),
        listed_freeze(90004, birth_dates=("1955-01-01",)),
    )
    anne = person("Modèle-Fictif", "Anne", "1980-01")
    nameless = person("", "Paul", "1970-04")

    # WHEN
    check = freeze_check([anne, JEAN, nameless], AssetFreezeStore(register_connection))

    # THEN
    assert check.local_copy is not None
    assert check.local_copy.published_at == PUBLISHED_AT
    assert [
        (match.label, match.record.identifier, match.confidence) for match in check.matches
    ] == [
        ("Jean EXEMPLE-FICTIF", 90002, Confidence.CERTAIN),
        ("Jean EXEMPLE-FICTIF", 90001, Confidence.PROBABLE),
    ]
    assert check.compared == (anne.identifier, JEAN.identifier)
    assert check.unchecked == (nameless.identifier,)


def test_a_register_file_that_does_not_exist_is_not_created(tmp_path: Path) -> None:
    # GIVEN
    path = tmp_path / "asset-freezes.sqlite"

    # WHEN
    check = checked_against(path, [JEAN])

    # THEN
    assert check == FreezeCheck(unchecked=(JEAN.identifier,))
    assert not path.exists()


def test_the_register_file_is_opened_to_compare_the_people(tmp_path: Path) -> None:
    # GIVEN
    path = tmp_path / "asset-freezes.sqlite"

    with open_asset_freezes(path) as connection:
        keep(connection, listed_freeze())

    # WHEN
    check = checked_against(path, [JEAN])

    # THEN
    assert [match.key for match in check.matches] == [(JEAN.identifier, 90001)]
