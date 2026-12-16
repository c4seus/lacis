import json
from datetime import date

import pytest

from lacis.collectors.fictional_records import FictionalFreeze
from lacis.collectors.freeze_records import (
    BirthDate,
    FrozenRecord,
    LegalBasis,
    frozen_record,
    legal_basis,
    published_record,
    published_register,
    search_keys,
    sirens_in,
)

FIRST_ACT = "(UE) 2026/9001 du 12/03/2026 (UE Régime fictif - R (UE) 2026/9000)"
SECOND_ACT = "(UE) 2026/9050 du 01/09/2026 (UE Régime fictif - R (UE) 2026/9000)"


def test_a_published_person_gives_its_names_birth_dates_and_nationalities() -> None:
    # GIVEN
    freeze = FictionalFreeze(
        90001,
        "Personne physique",
        "EXEMPLE-FICTIF",
        "Jean Paul",
        aliases=("Jean EXEMPLE",),
        birth_dates=("1970-04-02", "1971"),
        nationalities=("FRANCE", "BELGIQUE"),
        legal_bases=(SECOND_ACT, FIRST_ACT),
    )

    # WHEN
    record = frozen_record(freeze.record())

    # THEN
    assert record == FrozenRecord(
        90001,
        "Personne physique",
        "EXEMPLE-FICTIF",
        ("Jean Paul",),
        ("Jean EXEMPLE",),
        (BirthDate(1970, 4, 2), BirthDate(1971)),
        ("FRANCE", "BELGIQUE"),
        (),
        (legal_basis(SECOND_ACT), legal_basis(FIRST_ACT)),
    )
    assert record.full_name == "EXEMPLE-FICTIF Jean Paul"
    assert record.listed_on == date(2026, 3, 12)
    assert record.regimes == ("UE Régime fictif - R (UE) 2026/9000",)
    assert (
        record.url == "https://gels-avoirs.dgtresor.gouv.fr/Gels/RegistreDetail?idRegistre=90001"
    )
    assert json.loads(record.published) == freeze.record()


def test_a_published_company_gives_its_french_identifiers() -> None:
    # GIVEN
    freeze = FictionalFreeze(
        90002,
        "Personne morale",
        "  NÉGOCE   FICTIF ",
        identifications=(
            ("Numéro d'immatriculation (SIREN)", "987 654 321"),
            ("", "immatriculée au RCS sous le numéro SIRET 1234567890012"),
            ("Numéro d'enregistrement", "1027700000000"),
        ),
    )

    # WHEN
    record = frozen_record(freeze.record())

    # THEN
    assert record is not None
    assert record.name == "NÉGOCE FICTIF"
    assert record.full_name == "NÉGOCE FICTIF"
    assert record.sirens == {"987654321", "123456789"}
    assert record.listed_on is None


@pytest.mark.parametrize(
    ("text", "sirens"),
    [
        ("SIREN : 987 654 321", {"987654321"}),
        ("siret n° 987.654.321.00015", {"987654321"}),
        ("SIREN 1234", set()),
        ("Numéro OGRN 1027700000000", set()),
        ("SIRENE 987654321", set()),
    ],
)
def test_french_identifiers_are_read_after_their_label(text: str, sirens: set[str]) -> None:
    # WHEN
    found = sirens_in(text)

    # THEN
    assert found == sirens


@pytest.mark.parametrize(
    ("label", "basis"),
    [
        (
            "Décision du comité de sanction des Nations unies du 02/03/2016 "
            "(ONU Corée du Nord fictive - RCSNU 1718 (2006) et R (UE) 2017/1509)",
            LegalBasis(
                "Décision du comité de sanction des Nations unies du 02/03/2016 "
                "(ONU Corée du Nord fictive - RCSNU 1718 (2006) et R (UE) 2017/1509)",
                "Décision du comité de sanction des Nations unies",
                date(2016, 3, 2),
                "ONU Corée du Nord fictive - RCSNU 1718 (2006) et R (UE) 2017/1509",
            ),
        ),
        (
            "(UE) 2026/9001 du 31/02/2026 (UE Régime fictif )",
            LegalBasis(
                "(UE) 2026/9001 du 31/02/2026 (UE Régime fictif )",
                "(UE) 2026/9001",
                None,
                "UE Régime fictif",
            ),
        ),
        (
            "Mesure nationale fictive",
            LegalBasis("Mesure nationale fictive", regime="Mesure nationale fictive"),
        ),
    ],
)
def test_a_legal_basis_gives_its_act_its_date_and_its_regime(
    label: str, basis: LegalBasis
) -> None:
    # WHEN
    read = legal_basis(label)

    # THEN
    assert read == basis


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ({"Jour": "02", "Mois": "04", "Annee": "1970"}, BirthDate(1970, 4, 2)),
        ({"Jour": "", "Mois": "04", "Annee": "1970"}, BirthDate(1970, 4)),
        ({"Jour": "", "Mois": "", "Annee": "1970"}, BirthDate(1970)),
        ({"Jour": "02", "Mois": "13", "Annee": "1970"}, BirthDate(1970)),
        ({"Jour": "", "Mois": "", "Annee": "vers 1970"}, None),
    ],
)
def test_a_birth_date_keeps_only_what_is_published(
    parts: dict[str, str], expected: BirthDate | None
) -> None:
    # GIVEN
    data = {
        "IdRegistre": 90001,
        "Nature": "Personne physique",
        "Nom": "EXEMPLE",
        "RegistreDetail": [{"TypeChamp": "DATE_DE_NAISSANCE", "Valeur": [parts]}],
    }

    # WHEN
    record = frozen_record(data)

    # THEN
    assert record is not None
    assert record.birth_dates == (() if expected is None else (expected,))


@pytest.mark.parametrize(
    ("birth_date", "written"),
    [
        (BirthDate(1970, 4, 2), "02/04/1970"),
        (BirthDate(1970, 4), "04/1970"),
        (BirthDate(1970), "1970"),
    ],
)
def test_a_birth_date_is_written_with_what_is_known(birth_date: BirthDate, written: str) -> None:
    # WHEN
    text = birth_date.written

    # THEN
    assert text == written


@pytest.mark.parametrize(
    "data",
    [
        "texte",
        {"IdRegistre": True, "Nature": "Personne physique", "Nom": "EXEMPLE"},
        {"IdRegistre": "A12", "Nature": "Personne physique", "Nom": "EXEMPLE"},
        {"IdRegistre": 90001, "Nature": None, "Nom": "EXEMPLE"},
        {"IdRegistre": 90001, "Nature": "Personne physique", "Nom": 3},
    ],
)
def test_a_record_without_identifier_nature_or_name_is_unreadable(data: object) -> None:
    # WHEN
    record = frozen_record(data)

    # THEN
    assert record is None


def test_malformed_details_are_left_out() -> None:
    # GIVEN
    data = {
        "IdRegistre": "90001",
        "Nature": "Personne physique",
        "Nom": "EXEMPLE",
        "RegistreDetail": [
            "texte",
            {"TypeChamp": "PRENOM", "Valeur": "Jean"},
            {"TypeChamp": "PRENOM", "Valeur": ["Jean", {"Prenom": 3}, {"Prenom": " Anne "}]},
        ],
    }

    # WHEN
    record = frozen_record(data)

    # THEN
    assert record is not None
    assert record.identifier == 90001
    assert record.first_names == ("Anne",)
    assert frozen_record({**data, "RegistreDetail": None}) == FrozenRecord(
        90001, "Personne physique", "EXEMPLE"
    )


def test_a_stored_record_is_read_back_with_its_published_text() -> None:
    # GIVEN
    text = json.dumps(FictionalFreeze(90001, "Navire", "NAVIRE FICTIF").record())

    # WHEN
    record = published_record(text)

    # THEN
    assert record is not None
    assert record.published == text
    assert published_record("{") is None
    assert published_record("[]") is None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'{"Publications": {"DatePublication": "2026-12-14", "PublicationDetail": [1]}}', True),
        (b'{"Publications": {"DatePublication": 3, "PublicationDetail": []}}', True),
        (b"<html></html>", False),
        (b'{"Publications": {"PublicationDetail": 3}}', False),
    ],
)
def test_a_register_body_gives_its_publication_date_and_records(
    body: bytes, expected: bool
) -> None:
    # WHEN
    register = published_register(body)

    # THEN
    assert (register is not None) is expected


def test_a_register_without_date_still_gives_its_records() -> None:
    # WHEN
    register = published_register(b'{"Publications": {"PublicationDetail": [{"Nom": "A"}]}}')

    # THEN
    assert register is not None
    assert register.published_at is None
    assert register.records == ({"Nom": "A"},)


def test_people_are_found_by_every_word_of_their_names_and_aliases() -> None:
    # GIVEN
    record = FrozenRecord(
        90001, "Personne physique", "EXEMPLE-FICTIF", ("Jean",), ("Jean EXEMPLE", "Жан")
    )

    # WHEN
    keys = search_keys(record)

    # THEN
    assert keys == {"personne:EXEMPLE", "personne:FICTIF", "personne:JEAN"}


def test_companies_are_found_by_name_aliases_and_siren() -> None:
    # GIVEN
    record = FrozenRecord(
        90002,
        "Personne morale",
        "NÉGOCE FICTIF SAS",
        aliases=("Négoce fictif", "Негоце"),
        identifications=("SIREN 987654321",),
    )

    # WHEN
    keys = search_keys(record)

    # THEN
    assert keys == {"entreprise:NEGOCE FICTIF", "siren:987654321"}


def test_vessels_are_never_searched() -> None:
    # GIVEN
    record = FrozenRecord(90003, "Navire", "NAVIRE FICTIF")

    # WHEN
    keys = search_keys(record)

    # THEN
    assert keys == frozenset()
