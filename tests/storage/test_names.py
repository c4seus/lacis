import pytest

from lacis.storage.errors import InvalidInvestigationNameError
from lacis.storage.names import MAXIMUM_NAME_LENGTH, validate_investigation_name


@pytest.mark.parametrize(
    "name",
    ["faux-plombiers-31", "dossier2026", "a", "x" * MAXIMUM_NAME_LENGTH, "12-rue-des-lilas"],
)
def test_lowercase_letters_digits_and_hyphens_are_accepted(name: str) -> None:
    # WHEN
    validated = validate_investigation_name(name)

    # THEN
    assert validated == name


@pytest.mark.parametrize(
    ("name", "expected_message"),
    [
        ("", "obligatoire"),
        ("x" * (MAXIMUM_NAME_LENGTH + 1), "64 caractères"),
        ("Faux-Plombiers", "minuscules"),
        ("faux plombiers", "minuscules"),
        ("enquête", "sans accent"),
        ("faux_plombiers", "tirets"),
        ("-faux", "début"),
        ("faux-", "fin"),
        ("faux--plombiers", "deux tirets"),
        ("../autre", "minuscules"),
    ],
)
def test_other_names_are_refused_with_a_french_explanation(
    name: str, expected_message: str
) -> None:
    # WHEN
    with pytest.raises(InvalidInvestigationNameError) as refusal:
        validate_investigation_name(name)

    # THEN
    assert expected_message in str(refusal.value)
