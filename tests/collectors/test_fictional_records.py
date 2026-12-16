import json
from dataclasses import replace

from lacis.collectors.fictional_records import (
    FictionalAddress,
    FictionalCompany,
    FictionalEstablishment,
    FictionalFinancialYear,
    FictionalFreeze,
    FictionalLegalPerson,
    FictionalNaturalPerson,
    FictionalNotice,
    FictionalRegister,
    searchable,
    spaced_siren,
    without_accents,
)

ADDRESS = FictionalAddress(
    "4",
    "RUE",
    "DES ÉCOLES",
    "81600",
    "GAILLAC",
    "81099",
    "Tarn",
    "76",
    "Occitanie",
    "43.9",
    "1.9",
)
COMPANY = FictionalCompany(
    siren="111111111",
    name="ÉCOLE IMAGINAIRE",
    establishments=(
        FictionalEstablishment("00015", ADDRESS, "2020-01-06"),
        FictionalEstablishment("00023", ADDRESS, "2021-01-04", closing_date="2022-01-03"),
    ),
    directors=(
        FictionalNaturalPerson("MARTIN", "Léa", "1984-09", "Gérante"),
        FictionalLegalPerson("FINANCIÈRE IMAGINAIRE", "Associé", "222222222"),
    ),
    creation_date="2020-01-06",
)
LONDON = FictionalAddress(
    "10",
    "",
    "KING STREET",
    "",
    "LONDRES",
    "",
    "",
    "",
    "",
    "",
    "",
    country="ROYAUME-UNI",
    country_code="99132",
)


def test_accents_are_removed_from_text() -> None:
    # WHEN
    text = without_accents("Société Élan")

    # THEN
    assert text == "Societe Elan"


def test_text_is_compared_without_case_or_accents() -> None:
    # WHEN
    text = searchable("Société Élan")

    # THEN
    assert text == "SOCIETE ELAN"


def test_a_siren_is_spaced_in_groups_of_three_digits() -> None:
    # WHEN
    spaced = spaced_siren("111111111")

    # THEN
    assert spaced == "111 111 111"


def test_an_address_gives_its_full_text_and_department() -> None:
    # WHEN
    full_text, department = ADDRESS.full_text, ADDRESS.department

    # THEN
    assert full_text == "4 RUE DES ÉCOLES 81600 GAILLAC"
    assert department == "81"


def test_the_first_establishment_is_the_head_office() -> None:
    # WHEN
    record = COMPANY.record(list(COMPANY.establishments))

    # THEN
    assert record["siege"]["siret"] == "11111111100015"
    assert [item["est_siege"] for item in record["matching_etablissements"]] == [True, False]
    assert [item["etat_administratif"] for item in record["matching_etablissements"]] == [
        "A",
        "F",
    ]
    assert record["nombre_etablissements_ouverts"] == 1


def test_a_closed_company_has_its_closing_date_and_state() -> None:
    # GIVEN
    closed_company = FictionalCompany(
        siren="111111111",
        name="ÉCOLE IMAGINAIRE",
        establishments=COMPANY.establishments,
        directors=(),
        creation_date="2020-01-06",
        closing_date="2022-01-03",
    )

    # WHEN
    record = closed_company.record([])

    # THEN
    assert record["etat_administratif"] == "C"
    assert record["date_fermeture"] == "2022-01-03"


def test_the_searchable_text_holds_names_directors_and_the_address() -> None:
    # WHEN
    text = COMPANY.searchable_text(COMPANY.head_office)

    # THEN
    assert text == (
        "ECOLE IMAGINAIRE  MARTIN LEA FINANCIERE IMAGINAIRE  4 RUE DES ECOLES 81600 GAILLAC"
    )


def test_a_notice_publication_follows_its_family() -> None:
    # WHEN
    publications = {
        family: FictionalNotice(
            "A202000010001", COMPANY, family, family, "2020-01-20", ""
        ).record()["publicationavis"]
        for family in ("immatriculation", "modification", "dpc")
    }

    # THEN
    assert publications == {"immatriculation": "A", "modification": "B", "dpc": "C"}


def test_notice_details_are_kept_as_json_text() -> None:
    # GIVEN
    notice = FictionalNotice(
        "B202200030003",
        COMPANY,
        "modification",
        "Modifications diverses",
        "2022-05-10",
        "GREFFE DU TRIBUNAL DE COMMERCE D'ALBI",
        {"modificationsgenerales": {"descriptif": "Nouvelle gérante : MARTIN Léa"}},
    )

    # WHEN
    record = notice.record()

    # THEN
    assert record["modificationsgenerales"] == ('{"descriptif": "Nouvelle gérante : MARTIN Léa"}')
    assert json.loads(record["listepersonnes"])["personne"]["denomination"] == "ÉCOLE IMAGINAIRE"
    assert record["parution"] == "20220003"
    assert record["numeroannonce"] == 3


def test_a_company_has_the_vat_number_derived_from_its_siren() -> None:
    # WHEN
    vat_number = COMPANY.vat_number

    # THEN
    assert vat_number == "FR23111111111"


def test_the_record_of_a_company_lists_its_vat_number() -> None:
    # WHEN
    record = COMPANY.record([])

    # THEN
    assert record["tva"] == ["FR23111111111"]


def test_a_matching_establishment_gives_its_address_as_text_only() -> None:
    # WHEN
    record = COMPANY.establishment_record(COMPANY.establishments[1])

    # THEN
    assert record["adresse"] == "4 RUE DES ÉCOLES 81600 GAILLAC"
    assert "libelle_voie" not in record
    assert "departement" not in record
    assert record["ancien_siege"] is False


def test_a_foreign_address_ends_with_its_city_and_country() -> None:
    # WHEN
    full_text = LONDON.full_text

    # THEN
    assert full_text == "10 KING STREET LONDRES ROYAUME-UNI"


def test_a_foreign_address_gives_its_city_and_country_like_the_real_api() -> None:
    # GIVEN
    establishment = FictionalEstablishment("00015", LONDON, "2021-06-01")

    # WHEN
    record = establishment.record("121212121", True, True)

    # THEN
    assert record["adresse"] == "10 KING STREET LONDRES ROYAUME-UNI"
    assert record["libelle_commune"] is None
    assert record["libelle_commune_etranger"] == "LONDRES"
    assert record["libelle_pays_etranger"] == "ROYAUME-UNI"
    assert record["code_pays_etranger"] == "99132"
    assert record["code_postal"] is None
    assert record["departement"] is None


def test_a_company_without_figures_has_no_finances() -> None:
    # WHEN
    record = COMPANY.record([])

    # THEN
    assert record["finances"] is None


def test_the_figures_of_a_company_are_given_by_year() -> None:
    # GIVEN
    company = replace(
        COMPANY,
        finances=(
            FictionalFinancialYear(2024, 120000, -3000),
            FictionalFinancialYear(2023, 150000, None),
        ),
    )

    # WHEN
    record = company.record([])

    # THEN
    assert record["finances"] == {
        "2024": {"ca": 120000, "resultat_net": -3000},
        "2023": {"ca": 150000, "resultat_net": None},
    }


def test_a_fictional_register_gives_its_publication_and_its_records() -> None:
    # GIVEN
    register = FictionalRegister(
        "2026-11-28T10:15:00",
        (
            FictionalFreeze(90001, "Personne physique", "EXEMPLE", "Jean"),
            FictionalFreeze(90002, "Personne morale", "SOCIÉTÉ EXEMPLE"),
        ),
    )

    # WHEN
    record = register.record()

    # THEN
    assert record == {
        "Publications": {
            "DatePublication": "2026-11-28T10:15:00",
            "PublicationDetail": [
                {
                    "IdRegistre": 90001,
                    "Nature": "Personne physique",
                    "Nom": "EXEMPLE",
                    "RegistreDetail": [{"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Jean"}]}],
                },
                {
                    "IdRegistre": 90002,
                    "Nature": "Personne morale",
                    "Nom": "SOCIÉTÉ EXEMPLE",
                    "RegistreDetail": [],
                },
            ],
        }
    }


def test_a_fictional_freeze_gives_every_published_detail() -> None:
    # GIVEN
    freeze = FictionalFreeze(
        90001,
        "Personne physique",
        "EXEMPLE",
        "Jean",
        aliases=("Jean EXEMPLE",),
        birth_dates=("1970-04-02", "1971"),
        nationalities=("FRANCE",),
        identifications=(("Numéro SIREN", "987654321"),),
        legal_bases=("Mesure fictive",),
    )

    # WHEN
    record = freeze.record()

    # THEN
    assert record["RegistreDetail"] == [
        {"TypeChamp": "PRENOM", "Valeur": [{"Prenom": "Jean"}]},
        {"TypeChamp": "ALIAS", "Valeur": [{"Alias": "Jean EXEMPLE", "Commentaire": ""}]},
        {
            "TypeChamp": "DATE_DE_NAISSANCE",
            "Valeur": [
                {"Jour": "02", "Mois": "04", "Annee": "1970", "Commentaire": ""},
                {"Jour": "", "Mois": "", "Annee": "1971", "Commentaire": ""},
            ],
        },
        {"TypeChamp": "NATIONALITE", "Valeur": [{"Pays": "FRANCE", "Commentaire": ""}]},
        {
            "TypeChamp": "IDENTIFICATION",
            "Valeur": [{"Identification": "987654321", "Commentaire": "Numéro SIREN"}],
        },
        {
            "TypeChamp": "FONDEMENT_JURIDIQUE",
            "Valeur": [
                {"FondementJuridique": 900010, "FondementJuridiqueLabel": "Mesure fictive"}
            ],
        },
    ]
