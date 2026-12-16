import pytest

from lacis.identity.nationalities import NationalityAgreement, countries_of, nationality_agreement


@pytest.mark.parametrize(
    ("nationality", "countries"),
    [
        ("Française", {"FRANCE"}),
        ("Français", {"FRANCE"}),
        ("FRANCAISE", {"FRANCE"}),
        ("France", {"FRANCE"}),
        ("Canadien", {"CANADA"}),
        ("Turc", {"TURQUIE"}),
        ("Congolaise", {"CONGO", "REPUBLIQUE DEMOCRATIQUE DU CONGO"}),
        ("Atlante", set()),
        ("", set()),
    ],
)
def test_a_nationality_gives_the_countries_named_by_the_register(
    nationality: str, countries: set[str]
) -> None:
    # WHEN
    found = countries_of(nationality)

    # THEN
    assert found == countries


@pytest.mark.parametrize(
    ("nationality", "countries", "agreement"),
    [
        ("Française", ("FRANCE",), NationalityAgreement.SAME),
        ("Française", ("RUSSIE", "FRANCE"), NationalityAgreement.SAME),
        ("Française", ("RUSSIE",), NationalityAgreement.DIFFERENT),
        ("Française", ("ATLANTIDE",), NationalityAgreement.UNKNOWN),
        ("Atlante", ("FRANCE",), NationalityAgreement.UNKNOWN),
        ("", ("FRANCE",), NationalityAgreement.UNKNOWN),
        ("Française", (), NationalityAgreement.UNKNOWN),
    ],
)
def test_nationalities_differ_only_when_both_sides_are_known(
    nationality: str, countries: tuple[str, ...], agreement: NationalityAgreement
) -> None:
    # WHEN
    found = nationality_agreement(nationality, countries)

    # THEN
    assert found is agreement
