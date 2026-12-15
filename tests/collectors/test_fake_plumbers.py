import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from identifier_checks import passes_luhn_check
from lacis.collectors.endpoints import BODACC_RECORDS_URL, COMPANY_SEARCH_URL
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from real_api_structure import COMPANY_KEYS, NOTICE_KEYS

ALL_SIRENS = [company.siren for company in FAKE_PLUMBERS_SCENARIO.companies]


@pytest.fixture
def client() -> Iterator[httpx.Client]:
    transport = httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO))

    with httpx.Client(transport=transport) as client:
        yield client


def search(client: httpx.Client, **parameters: str) -> list[dict[str, Any]]:
    response = client.get(COMPANY_SEARCH_URL, params={"per_page": "25", **parameters})
    results: list[dict[str, Any]] = response.json()["results"]

    return results


def names(results: list[dict[str, Any]]) -> list[str]:
    return [result["nom_complet"] for result in results]


def notices_of(client: httpx.Client, siren: str) -> list[dict[str, Any]]:
    response = client.get(
        BODACC_RECORDS_URL,
        params={"where": f'registre="{siren}"', "order_by": "dateparution desc"},
    )
    records: list[dict[str, Any]] = response.json()["results"]

    return records


def identifiers_in(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from identifiers_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from identifiers_in(item)
    elif isinstance(value, str):
        digits = value.replace(" ", "")

        if digits.isdigit() and len(digits) in {9, 14}:
            yield digits
        elif value.startswith("{"):
            yield from identifiers_in(json.loads(value))


@pytest.mark.parametrize(
    ("number", "valid"),
    [
        ("123456782", True),
        ("12345678200002", True),
        ("123456789", False),
        ("12345678200007", False),
    ],
)
def test_the_luhn_check_recognises_valid_and_invalid_numbers(number: str, valid: bool) -> None:
    # WHEN
    passes = passes_luhn_check(number)

    # THEN
    assert passes is valid


def test_every_siren_and_siret_of_the_scenario_fails_the_luhn_check(
    client: httpx.Client,
) -> None:
    # GIVEN
    records: list[object] = []

    # WHEN
    for siren in ALL_SIRENS:
        records.extend(search(client, q=siren))
        records.extend(notices_of(client, siren))

    # THEN
    identifiers = set(identifiers_in(records))
    assert set(ALL_SIRENS) <= identifiers
    assert "11111111100015" in identifiers
    assert [identifier for identifier in identifiers if passes_luhn_check(identifier)] == []


@pytest.mark.parametrize("siren", ALL_SIRENS)
def test_every_company_answers_with_the_structure_of_the_real_api(
    client: httpx.Client, siren: str
) -> None:
    # WHEN
    [result] = search(client, q=siren)

    # THEN
    assert set(result) == COMPANY_KEYS


@pytest.mark.parametrize("siren", ALL_SIRENS)
def test_every_notice_answers_with_the_structure_of_the_real_api(
    client: httpx.Client, siren: str
) -> None:
    # WHEN
    records = notices_of(client, siren)

    # THEN
    assert all(set(record) == NOTICE_KEYS for record in records)


def test_the_shared_address_gathers_both_plumbers(client: httpx.Client) -> None:
    # WHEN
    results = search(client, q="12 rue des lilas toulouse")

    # THEN
    assert names(results) == ["ACME PLOMBERIE", "DUPONT SERVICES"]
    assert [result["etat_administratif"] for result in results] == ["A", "C"]


def test_the_hidden_company_at_the_shared_address_shows_its_city_only(
    client: httpx.Client,
) -> None:
    # WHEN
    [hidden] = search(client, q="999999999")

    # THEN
    assert hidden["siege"]["adresse"] == "31000 TOULOUSE"


def test_a_search_by_city_also_finds_the_hidden_company(client: httpx.Client) -> None:
    # WHEN
    found = names(search(client, q="toulouse"))

    # THEN
    assert found == ["ACME PLOMBERIE", "DUPONT SERVICES", "[NON-DIFFUSIBLE]"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("rue des lilas", ["ACME PLOMBERIE", "DUPONT SERVICES", "LILAS BOULANGERIE"]),
        ("rue des lilas lyon", ["LILAS BOULANGERIE"]),
    ],
)
def test_the_same_street_in_another_city_is_another_address(
    client: httpx.Client, query: str, expected: list[str]
) -> None:
    # WHEN
    found = names(search(client, q=query))

    # THEN
    assert found == expected


def test_a_search_for_plumbers_in_toulouse_finds_acme(client: httpx.Client) -> None:
    # WHEN
    found = names(search(client, q="plomberie toulouse"))

    # THEN
    assert found == ["ACME PLOMBERIE"]


@pytest.mark.parametrize(
    ("first_names", "expected"),
    [
        ("jean", ["ACME PLOMBERIE", "DUPONT SERVICES", "HOLDING DUPONT", "DUPONT RENOVATION"]),
        ("marie", ["AUTRE SOCIETE"]),
    ],
)
def test_jean_dupont_and_his_namesakes_direct_several_companies(
    client: httpx.Client, first_names: str, expected: list[str]
) -> None:
    # WHEN
    found = names(search(client, nom_personne="dupont", prenoms_personne=first_names))

    # THEN
    assert found == expected


def test_acme_is_directed_by_a_person_a_holding_a_foreign_company_and_a_hidden_person(
    client: httpx.Client,
) -> None:
    # WHEN
    [acme] = search(client, q="111111111")

    # THEN
    assert [
        (director.get("nom") or director.get("denomination"), director["qualite"])
        for director in acme["dirigeants"]
    ] == [
        ("DUPONT", "Président"),
        ("HOLDING DUPONT", "Directeur général"),
        ("DUPONT INVEST LTD", "Associé"),
        ("[NON-DIFFUSIBLE]", "Associé"),
    ]
    assert acme["dirigeants"][1]["siren"] == "333333333"
    assert acme["dirigeants"][2]["siren"] is None


def test_the_hidden_director_of_acme_is_not_found_by_name(client: httpx.Client) -> None:
    # WHEN
    found = names(search(client, nom_personne="leroux"))

    # THEN
    assert found == []


@pytest.mark.parametrize(
    ("siren", "families"),
    [
        ("111111111", ["modification", "dpc", "immatriculation"]),
        ("222222222", ["radiation", "collective", "collective"]),
        ("444444444", []),
    ],
)
def test_the_notices_tell_the_history_of_each_company(
    client: httpx.Client, siren: str, families: list[str]
) -> None:
    # WHEN
    records = notices_of(client, siren)

    # THEN
    assert [record["familleavis"] for record in records] == families


def test_a_notice_names_the_court_registry_that_published_it(client: httpx.Client) -> None:
    # WHEN
    records = notices_of(client, "333333333")

    # THEN
    assert [record["tribunal"] for record in records] == [
        "GREFFE DU TRIBUNAL DE COMMERCE DE MARSEILLE"
    ]


def test_the_liquidation_of_dupont_services_is_described_by_its_judgments(
    client: httpx.Client,
) -> None:
    # WHEN
    judgments = [
        json.loads(record["jugement"])["nature"] for record in notices_of(client, "222222222")[1:]
    ]

    # THEN
    assert judgments == [
        "Jugement de clôture pour insuffisance d'actif",
        "Jugement d'ouverture de liquidation judiciaire",
    ]


def test_the_plumbers_publish_figures_and_the_other_company_publishes_none(
    client: httpx.Client,
) -> None:
    # WHEN
    finances = {
        siren: search(client, q=siren)[0]["finances"]
        for siren in ("111111111", "222222222", "333333333", "444444444")
    }

    # THEN
    assert finances == {
        "111111111": {
            "2024": {"ca": 412000, "resultat_net": 18500},
            "2023": {"ca": 236000, "resultat_net": 4200},
        },
        "222222222": {
            "2021": {"ca": 98000, "resultat_net": -36000},
            "2020": {"ca": 254000, "resultat_net": -8100},
            "2019": {"ca": 171000, "resultat_net": -2300},
        },
        "333333333": {"2024": {"ca": 60000, "resultat_net": None}},
        "444444444": None,
    }
