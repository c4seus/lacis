import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.configuration import SignalConfigurationError, load_configuration
from lacis.signals.engine import SignalEngine
from lacis.signals.rule_settings import RuleSettings
from lacis.signals.rules import RULES
from lacis.signals.rules.repeated_losses import RepeatedLossesRule
from lacis.signals.signal import Finding, Severity
from lacis.storage.finances import FinancialYear

RULE = RepeatedLossesRule()


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def settings() -> RuleSettings:
    return load_configuration(RULES)[RULE.name]


def findings(builder: InvestigationBuilder, settings: RuleSettings) -> list[Finding]:
    return RULE.evaluate(builder.context(), settings)


def company_with(builder: InvestigationBuilder, *net_incomes: tuple[int, int | None]) -> str:
    company = builder.company("CHAUFFAGE DES TILLEULS")
    builder.finances(
        company, tuple(FinancialYear(year, 100000, income) for year, income in net_incomes)
    )

    return company


def test_the_rule_ships_with_its_default_thresholds() -> None:
    # WHEN
    defaults = load_configuration(RULES)[RULE.name]

    # THEN
    assert RULE in RULES
    assert defaults.enabled
    assert defaults.severity is Severity.LOW
    assert dict(defaults.thresholds) == {"minimum_years": 3}


def test_three_losses_in_a_row_are_flagged(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company = company_with(builder, (2024, -1000), (2023, -2000), (2022, -3000))

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.subject == company
    assert finding.justifying_entities == (company,)
    assert finding.strength == 1.0
    assert finding.explanation.startswith("Pertes sur 3 exercices de suite, de 2022 à 2024")


@pytest.mark.parametrize(
    "net_incomes",
    [
        (),
        ((2024, -1000),),
        ((2024, -1000), (2023, -2000)),
        ((2024, -1000), (2023, -2000), (2022, 500), (2021, -4000)),
        ((2024, -1000), (2023, None), (2022, -3000)),
        ((2024, -1000), (2022, -2000), (2020, -3000)),
        ((2024, 0), (2023, -2000), (2022, -3000)),
    ],
    ids=["no figure", "one year", "two losses", "profit between", "unpublished", "gaps", "zero"],
)
def test_losses_that_do_not_follow_each_other_raise_no_signal(
    builder: InvestigationBuilder,
    settings: RuleSettings,
    net_incomes: tuple[tuple[int, int | None], ...],
) -> None:
    # GIVEN
    company_with(builder, *net_incomes)

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert found == []


def test_the_longest_run_of_losses_is_explained(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company_with(
        builder,
        (2024, -1000),
        (2023, -1000),
        (2022, -1000),
        (2021, 2000),
        (2020, -1000),
        (2019, -1000),
        (2018, -1000),
        (2017, -1000),
    )

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.explanation == (
        "Pertes sur 4 exercices de suite, de 2017 à 2020\u00a0: \u22121\u202f000\u00a0€ en "
        "2017, \u22121\u202f000\u00a0€ en 2018, \u22121\u202f000\u00a0€ en 2019, "
        "\u22121\u202f000\u00a0€ en 2020, selon le registre national."
    )


@pytest.mark.parametrize(("minimum_years", "flagged"), [(3, True), (4, True), (5, False)])
def test_the_minimum_number_of_losses_can_be_tuned(
    builder: InvestigationBuilder, settings: RuleSettings, minimum_years: int, flagged: bool
) -> None:
    # GIVEN
    company_with(builder, (2024, -1000), (2023, -1000), (2022, -1000), (2021, -1000))
    tuned = replace(settings, thresholds={"minimum_years": minimum_years})

    # WHEN
    found = findings(builder, tuned)

    # THEN
    assert bool(found) is flagged


def test_two_losses_in_a_row_are_flagged_when_the_minimum_is_two(
    builder: InvestigationBuilder, settings: RuleSettings, tmp_path: Path
) -> None:
    # GIVEN
    company_with(builder, (2024, -1000), (2023, -1000))
    user_file = tmp_path / "signals.toml"
    user_file.write_text("[rules.repeated_losses]\nminimum_years = 2\n", encoding="utf-8")

    # WHEN
    signals = SignalEngine.configured(user_path=user_file).signals(builder.context())

    # THEN
    assert [signal.rule for signal in signals] == [RULE.name]


def test_a_single_loss_is_refused_as_a_minimum(tmp_path: Path) -> None:
    # GIVEN
    user_file = tmp_path / "signals.toml"
    user_file.write_text("[rules.repeated_losses]\nminimum_years = 1\n", encoding="utf-8")

    # WHEN
    with pytest.raises(SignalConfigurationError) as refusal:
        load_configuration(RULES, user_file)

    # THEN
    assert "minimum_years" in str(refusal.value)
    assert "d'au moins 2" in str(refusal.value)


def test_the_losses_of_an_association_are_not_flagged(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    association = company_with(builder, (2024, -1000), (2023, -2000), (2022, -3000))
    builder.legal_category(association, "9220")

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert found == []
