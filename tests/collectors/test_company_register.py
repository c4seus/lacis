import json
from collections.abc import Callable, Iterator

import httpx
import pytest

from fake_time import FakeTime
from lacis.collectors.company_register import (
    NON_DIFFUSIBLE,
    Company,
    CompanyRegister,
    Identifier,
    IdentifierKind,
    InvalidQueryError,
    LegalPersonDirector,
    NaturalPersonDirector,
    company_from,
    disclosed,
    financial_years_from,
    identifier_in,
)
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.fictional_records import (
    FictionalAddress,
    FictionalCompany,
    FictionalEstablishment,
    FictionalFinancialYear,
    FictionalScenario,
)
from lacis.collectors.http_client import CollectionError, CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.storage.collection_log import CollectionLog
from lacis.storage.finances import FinancialYear
from lacis.storage.responses import ResponseStore

Handler = Callable[[httpx.Request], httpx.Response]
RegisterFactory = Callable[..., CompanyRegister]


@pytest.fixture
def fake_api() -> FakeApi:
    return FakeApi(FAKE_PLUMBERS_SCENARIO)


@pytest.fixture
def register_factory(
    fake_api: FakeApi, response_store: ResponseStore, collection_log: CollectionLog
) -> Iterator[RegisterFactory]:
    http_clients: list[CollectorHttpClient] = []

    def create(handler: Handler = fake_api, results_per_page: int = 25) -> CompanyRegister:
        fake_time = FakeTime()
        http_client = CollectorHttpClient(
            response_store,
            collection_log,
            httpx.MockTransport(handler),
            CollectorTiming(
                rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
                monotonic=fake_time.clock,
            ),
        )
        http_clients.append(http_client)

        return CompanyRegister(http_client, results_per_page)

    yield create

    for http_client in http_clients:
        http_client.close()


@pytest.fixture
def register(register_factory: RegisterFactory) -> CompanyRegister:
    return register_factory()


def names(companies: tuple[Company, ...]) -> list[object]:
    return [company.name for company in companies]


def sirets(company: Company) -> list[str]:
    return [establishment.siret for establishment in company.matching_establishments]


def search_payload(results: list[dict[str, str]] | None) -> bytes:
    page = {"results": results, "page": 1, "per_page": 25, "total_results": 1, "total_pages": 1}

    return json.dumps(page).encode()


def sent_parameters(fake_api: FakeApi) -> list[dict[str, str]]:
    return [dict(request.url.params) for request in fake_api.requests]


@pytest.mark.parametrize(
    ("text", "identifier"),
    [
        ("111111111", Identifier(IdentifierKind.SIREN, "111111111")),
        (" 111 111 111 ", Identifier(IdentifierKind.SIREN, "111111111")),
        ("111\u00a0111\u202f111", Identifier(IdentifierKind.SIREN, "111111111")),
        ("111.111.111", Identifier(IdentifierKind.SIREN, "111111111")),
        ("111 111 111 00015", Identifier(IdentifierKind.SIRET, "11111111100015")),
        ("111-111-111-00015", Identifier(IdentifierKind.SIRET, "11111111100015")),
        ("12345", None),
        ("1111111111", None),
        ("ACME", None),
        ("", None),
    ],
)
def test_a_siren_or_siret_typed_with_spaces_is_recognised(
    text: str, identifier: Identifier | None
) -> None:
    # WHEN
    recognised = identifier_in(text)

    # THEN
    assert recognised == identifier


def test_a_search_by_name_reads_the_company_its_head_office_and_directors(
    register: CompanyRegister,
) -> None:
    # WHEN
    [acme] = register.search("acme plomberie").companies

    # THEN
    assert acme.siren == "111111111"
    assert acme.name == "ACME PLOMBERIE"
    assert acme.acronym is None
    assert acme.is_active
    assert acme.legal_form == "5710"
    assert acme.activity == "43.22A"
    assert acme.creation_date == "2022-11-10"
    assert acme.closing_date is None
    assert acme.establishment_count == 1
    assert acme.open_establishment_count == 1
    assert acme.head_office is not None
    assert acme.head_office.siret == "11111111100015"
    assert acme.head_office.is_head_office
    assert acme.head_office.is_open
    assert acme.head_office.address.full_text == "12 RUE DES LILAS 31000 TOULOUSE"
    assert acme.head_office.address.number == "12"
    assert acme.head_office.address.street_type == "RUE"
    assert acme.head_office.address.street_name == "DES LILAS"
    assert acme.head_office.address.postcode == "31000"
    assert acme.head_office.address.city == "TOULOUSE"
    assert acme.head_office.address.city_code == "31555"
    assert acme.directors[0] == NaturalPersonDirector(
        "DUPONT", "Jean Pierre", "1980-05", "Président", "Française"
    )
    assert acme.directors[1] == LegalPersonDirector(
        "HOLDING DUPONT", "333333333", "Directeur général"
    )
    assert acme.directors[2] == LegalPersonDirector("DUPONT INVEST LTD", None, "Associé")


def test_a_closed_company_is_read_as_closed(register: CompanyRegister) -> None:
    # WHEN
    [dupont_services] = register.search("dupont services").companies

    # THEN
    assert not dupont_services.is_active
    assert dupont_services.closing_date == "2023-01-15"
    assert dupont_services.head_office is not None
    assert not dupont_services.head_office.is_open


def test_a_siren_typed_with_spaces_is_sent_as_digits(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # WHEN
    [acme] = register.search("111 111 111").companies

    # THEN
    assert acme.siren == "111111111"
    assert sent_parameters(fake_api) == [{"q": "111111111", "page": "1", "per_page": "25"}]


def test_a_siret_typed_with_spaces_finds_its_establishment(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # WHEN
    [dupont_services] = register.search("222 222 222 00015").companies

    # THEN
    assert sirets(dupont_services) == ["22222222200015"]
    assert sent_parameters(fake_api)[0]["q"] == "22222222200015"


def test_a_search_by_address_finds_the_companies_at_that_address(
    register: CompanyRegister,
) -> None:
    # WHEN
    search_page = register.search("12 rue des lilas toulouse")

    # THEN
    assert names(search_page.companies) == ["ACME PLOMBERIE", "DUPONT SERVICES"]
    assert sirets(search_page.companies[0]) == ["11111111100015"]


def test_a_search_by_director_finds_the_companies_they_direct(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # WHEN
    jean_dupont = register.search_director(" dupont ", " jean ")

    # THEN
    assert names(jean_dupont.companies) == [
        "ACME PLOMBERIE",
        "DUPONT SERVICES",
        "HOLDING DUPONT",
        "DUPONT RENOVATION",
    ]
    assert sent_parameters(fake_api) == [
        {"nom_personne": "dupont", "prenoms_personne": "jean", "page": "1", "per_page": "25"}
    ]


def test_a_search_by_last_name_alone_finds_every_namesake(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # WHEN
    every_dupont = register.search_director("dupont")

    # THEN
    assert "AUTRE SOCIETE" in names(every_dupont.companies)
    assert sent_parameters(fake_api) == [{"nom_personne": "dupont", "page": "1", "per_page": "25"}]


def test_search_results_are_read_page_by_page(register_factory: RegisterFactory) -> None:
    # GIVEN
    register = register_factory(results_per_page=2)

    # WHEN
    first_page = register.search_director("dupont")

    # THEN
    assert len(first_page.companies) == 2
    assert first_page.page == 1
    assert first_page.per_page == 2
    assert first_page.total_results == 5
    assert first_page.total_pages == 3
    assert first_page.has_next_page


def test_the_last_page_of_results_has_no_next_page(register_factory: RegisterFactory) -> None:
    # GIVEN
    register = register_factory(results_per_page=2)

    # WHEN
    last_page = register.search_director("dupont", page=3)

    # THEN
    assert names(last_page.companies) == ["DUPONT RENOVATION"]
    assert not last_page.has_next_page


def test_every_result_appears_on_exactly_one_page(register_factory: RegisterFactory) -> None:
    # GIVEN
    register = register_factory(results_per_page=2)

    # WHEN
    pages = [register.search_director("dupont", page=page) for page in (1, 2, 3)]

    # THEN
    sirens = [company.siren for page in pages for company in page.companies]
    assert len(sirens) == len(set(sirens)) == 5


def test_an_unknown_company_gives_an_empty_page(register: CompanyRegister) -> None:
    # WHEN
    search_page = register.search("boulangerie marseille")

    # THEN
    assert search_page.companies == ()
    assert search_page.total_results == 0
    assert not search_page.has_next_page


@pytest.mark.parametrize(
    ("search", "message"),
    [
        (
            lambda register: register.search("  "),
            "Saisissez un nom, un SIREN, un SIRET, un dirigeant ou une adresse.",
        ),
        (lambda register: register.search_director(" "), "Saisissez le nom du dirigeant."),
        (
            lambda register: register.search("acme", page=0),
            "La page 0 n'existe pas\u00a0: les pages commencent à 1.",
        ),
    ],
)
def test_an_invalid_search_is_refused_before_any_request(
    register: CompanyRegister,
    fake_api: FakeApi,
    search: Callable[[CompanyRegister], object],
    message: str,
) -> None:
    # WHEN
    with pytest.raises(InvalidQueryError) as refusal:
        search(register)

    # THEN
    assert str(refusal.value) == message
    assert fake_api.requests == []


def test_every_search_page_keeps_its_stored_response(
    register: CompanyRegister, response_store: ResponseStore
) -> None:
    # WHEN
    search_page = register.search("acme")

    # THEN
    assert response_store.summaries() == [search_page.response]
    assert search_page.response.parameters == {"q": "acme", "page": "1", "per_page": "25"}


def test_a_repeated_search_is_served_from_the_cache(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # GIVEN
    register.search("acme")

    # WHEN
    register.search("acme")

    # THEN
    assert len(fake_api.requests) == 1


def test_a_refreshed_search_queries_the_api_again(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # GIVEN
    register.search("acme")
    register.search("acme")

    # WHEN
    register.search("acme", refresh=True)

    # THEN
    assert len(fake_api.requests) == 2


@pytest.mark.parametrize(
    "body",
    [
        b"<html>maintenance</html>",
        b"{}",
        search_payload([{"nom_complet": "SANS SIREN"}]),
        search_payload(None),
    ],
)
def test_an_unreadable_response_reaches_the_caller_with_a_french_message(
    register_factory: RegisterFactory, body: bytes
) -> None:
    # GIVEN
    register = register_factory(lambda request: httpx.Response(200, content=body))

    # WHEN
    with pytest.raises(CollectionError) as failure:
        register.search("acme")

    # THEN
    assert str(failure.value) == (
        "La réponse du service Recherche d'entreprises est illisible. Réessayez plus tard."
    )
    assert failure.value.http_status is None


def test_a_company_is_fetched_by_its_siren_with_every_establishment(
    register: CompanyRegister, fake_api: FakeApi
) -> None:
    # WHEN
    acme = register.company("111 111 111")

    # THEN
    assert acme is not None
    assert acme.name == "ACME PLOMBERIE"
    assert sirets(acme) == ["11111111100015"]
    assert acme.establishment_count == len(acme.matching_establishments)
    assert len(acme.directors) == 4
    assert sent_parameters(fake_api) == [{"q": "111111111", "page": "1", "per_page": "25"}]


def test_an_unknown_siren_gives_no_company(register: CompanyRegister) -> None:
    # WHEN
    company = register.company("123456780")

    # THEN
    assert company is None


def test_a_company_with_another_siren_in_the_answer_is_not_taken_for_the_one_asked(
    register_factory: RegisterFactory,
) -> None:
    # GIVEN
    body = search_payload([{"siren": "222222222"}])
    register = register_factory(lambda request: httpx.Response(200, content=body))

    # WHEN
    company = register.company("111111111")

    # THEN
    assert company is None


@pytest.mark.parametrize("siren", ["1234", "111 111 111 00015", "ACME", ""])
def test_a_company_is_only_fetched_by_a_siren(
    register: CompanyRegister, fake_api: FakeApi, siren: str
) -> None:
    # WHEN
    with pytest.raises(InvalidQueryError) as refusal:
        register.company(siren)

    # THEN
    assert (
        str(refusal.value)
        == f"«\u00a0{siren.strip()}\u00a0» n'est pas un SIREN\u00a0: il faut 9 chiffres."
    )
    assert fake_api.requests == []


def test_a_company_with_more_establishments_than_listed_keeps_their_number() -> None:
    # WHEN
    company = company_from(
        {
            "siren": "111111111",
            "nombre_etablissements": 3,
            "matching_etablissements": [{"siret": "11111111100015"}],
        }
    )

    # THEN
    assert (company.establishment_count, len(company.matching_establishments)) == (3, 1)
    assert company.head_office is None
    assert company.name is None
    assert company.directors == ()


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("[NON-DIFFUSIBLE]", NON_DIFFUSIBLE),
        ("DUPONT", "DUPONT"),
        (12, "12"),
        ("", None),
        (None, None),
    ],
)
def test_a_non_diffusible_value_is_marked_as_such(value: object, shown: object) -> None:
    # WHEN
    marked = disclosed(value)

    # THEN
    assert marked == shown


def test_a_non_diffusible_company_is_marked_without_guessing_hidden_fields(
    register: CompanyRegister,
) -> None:
    # WHEN
    hidden = register.company("999999999")

    # THEN
    assert hidden is not None
    assert not hidden.diffusible
    assert hidden.name is NON_DIFFUSIBLE
    assert hidden.acronym is None
    assert hidden.directors == (
        NaturalPersonDirector(NON_DIFFUSIBLE, NON_DIFFUSIBLE, None, "Entrepreneur", None),
    )
    assert not hidden.directors[0].diffusible
    assert hidden.head_office is not None
    assert not hidden.head_office.diffusible
    address = hidden.head_office.address
    assert address.street_withheld
    assert address.number is NON_DIFFUSIBLE
    assert address.street_name is NON_DIFFUSIBLE
    assert address.postcode == "31000"
    assert address.city == "TOULOUSE"
    assert address.full_text == "31000 TOULOUSE"
    assert hidden.head_office.trade_name is None


def test_a_non_diffusible_company_leaks_no_hidden_field(register: CompanyRegister) -> None:
    # WHEN
    hidden = register.company("999999999")

    # THEN
    assert "BLANC" not in repr(hidden).upper()
    assert "HUGO" not in repr(hidden).upper()
    assert "1992" not in repr(hidden)


def test_a_non_diffusible_company_is_not_found_by_its_hidden_name(
    register: CompanyRegister,
) -> None:
    # WHEN
    search_page = register.search("blanc hugo")

    # THEN
    assert search_page.companies == ()


def test_a_non_diffusible_director_of_a_diffusible_company_is_marked_as_such(
    register: CompanyRegister,
) -> None:
    # WHEN
    acme = register.company("111111111")

    # THEN
    assert acme is not None
    assert acme.diffusible
    hidden_partner = acme.directors[3]
    assert hidden_partner == NaturalPersonDirector(
        NON_DIFFUSIBLE, NON_DIFFUSIBLE, None, "Associé", None
    )
    assert isinstance(hidden_partner, NaturalPersonDirector)
    assert not hidden_partner.diffusible
    assert isinstance(acme.directors[0], NaturalPersonDirector)
    assert acme.directors[0].diffusible
    assert acme.head_office is not None
    assert not acme.head_office.address.street_withheld
    assert "LEROUX" not in repr(acme)


def test_a_matching_establishment_gives_its_address_without_street_details(
    register: CompanyRegister,
) -> None:
    # WHEN
    acme = register.company("111111111")

    # THEN
    assert acme is not None
    [establishment] = acme.matching_establishments
    assert establishment.address.full_text == "12 RUE DES LILAS 31000 TOULOUSE"
    assert establishment.address.postcode == "31000"
    assert establishment.address.city == "TOULOUSE"
    assert establishment.address.street_name is None
    assert not establishment.address.street_withheld


def test_a_company_is_fetched_with_the_response_it_was_read_from(
    register: CompanyRegister, response_store: ResponseStore
) -> None:
    # WHEN
    sourced_company = register.sourced_company("111111111")

    # THEN
    assert sourced_company is not None
    assert sourced_company.company.name == "ACME PLOMBERIE"
    assert response_store.summaries() == [sourced_company.response]


def test_an_unknown_siren_gives_no_sourced_company(register: CompanyRegister) -> None:
    # WHEN
    sourced_company = register.sourced_company("123456780")

    # THEN
    assert sourced_company is None


FINANCIAL_ESTABLISHMENT = FictionalEstablishment(
    "00011",
    FictionalAddress(
        "8",
        "AVENUE",
        "DES TILLEULS",
        "81600",
        "GAILLAC",
        "81099",
        "Tarn",
        "76",
        "Occitanie",
        "43.9",
        "1.9",
    ),
    "2018-03-01",
)
FINANCIAL_SCENARIO = FictionalScenario(
    (
        FictionalCompany(
            siren="333333333",
            name="CHAUFFAGE DES TILLEULS",
            establishments=(FINANCIAL_ESTABLISHMENT,),
            directors=(),
            creation_date="2018-03-01",
            finances=(
                FictionalFinancialYear(2022, 410000, 12000),
                FictionalFinancialYear(2024, 380000, -25000),
                FictionalFinancialYear(2023, 395000, None),
            ),
        ),
        FictionalCompany(
            siren="444444444",
            name="ATELIER DES TILLEULS",
            establishments=(FINANCIAL_ESTABLISHMENT,),
            directors=(),
            creation_date="2018-03-01",
            finances=(FictionalFinancialYear(2024, 98000, 4100),),
        ),
        FictionalCompany(
            siren="555555555",
            name="REPOS DES TILLEULS",
            establishments=(FINANCIAL_ESTABLISHMENT,),
            directors=(),
            creation_date="2018-03-01",
        ),
    ),
    (),
)


@pytest.mark.parametrize(
    ("siren", "financial_years"),
    [
        (
            "333333333",
            (
                FinancialYear(2024, 380000, -25000),
                FinancialYear(2023, 395000, None),
                FinancialYear(2022, 410000, 12000),
            ),
        ),
        ("444444444", (FinancialYear(2024, 98000, 4100),)),
        ("555555555", ()),
    ],
)
def test_a_company_is_read_with_its_financial_years_newest_first(
    register_factory: RegisterFactory, siren: str, financial_years: tuple[FinancialYear, ...]
) -> None:
    # GIVEN
    register = register_factory(FakeApi(FINANCIAL_SCENARIO))

    # WHEN
    company = register.company(siren)

    # THEN
    assert company is not None
    assert company.financial_years == financial_years


@pytest.mark.parametrize(
    "finances",
    [
        None,
        [],
        {"2024": None},
        {"2024": {"ca": None, "resultat_net": None}},
        {"2024": {"ca": "beaucoup", "resultat_net": True}},
        {"dernier": {"ca": 1000, "resultat_net": 10}},
    ],
)
def test_financial_figures_that_cannot_be_read_are_left_out(finances: object) -> None:
    # WHEN
    financial_years = financial_years_from(finances)

    # THEN
    assert financial_years == ()


def test_financial_figures_are_read_as_whole_euros() -> None:
    # WHEN
    financial_years = financial_years_from({"2024": {"ca": 1250.6, "resultat_net": -10.4}})

    # THEN
    assert financial_years == (FinancialYear(2024, 1251, -10),)
