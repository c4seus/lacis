import sqlite3

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.configuration import load_configuration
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


def test_the_rule_ships_enabled_with_a_low_severity() -> None:
    # WHEN
    defaults = load_configuration(RULES)[RULE.name]

    # THEN
    assert RULE in RULES
    assert defaults.enabled
    assert defaults.severity is Severity.LOW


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
    assert finding.explanation.startswith("Pertes sur 4 exercices de suite, de 2017 à 2020")
