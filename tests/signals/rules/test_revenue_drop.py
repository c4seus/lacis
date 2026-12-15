import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.configuration import load_configuration
from lacis.signals.engine import SignalEngine
from lacis.signals.rule_settings import RuleSettings
from lacis.signals.rules import RULES
from lacis.signals.rules.revenue_drop import RevenueDropRule
from lacis.signals.signal import Finding, Severity
from lacis.storage.finances import FinancialYear

RULE = RevenueDropRule()


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def settings() -> RuleSettings:
    return load_configuration(RULES)[RULE.name]


def findings(builder: InvestigationBuilder, settings: RuleSettings) -> list[Finding]:
    return RULE.evaluate(builder.context(), settings)


def company_with(builder: InvestigationBuilder, *years: FinancialYear) -> str:
    company = builder.company("CHAUFFAGE DES TILLEULS")
    builder.finances(company, years)

    return company


def test_the_rule_ships_with_its_default_thresholds() -> None:
    # WHEN
    defaults = load_configuration(RULES)[RULE.name]

    # THEN
    assert RULE in RULES
    assert defaults.enabled
    assert defaults.severity is Severity.LOW
    assert dict(defaults.thresholds) == {"minimum_drop": 0.5}


def test_a_revenue_halved_in_a_year_is_flagged(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company = company_with(
        builder, FinancialYear(2024, 200000, None), FinancialYear(2023, 400000, None)
    )

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.subject == company
    assert finding.justifying_entities == (company,)
    assert finding.strength == 0.5
    assert finding.explanation.startswith("Chiffre d'affaires en baisse de 50\u00a0%")


def test_a_smaller_drop_is_not_flagged(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company_with(builder, FinancialYear(2024, 202000, None), FinancialYear(2023, 400000, None))

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert found == []


@pytest.mark.parametrize(
    "years",
    [
        (),
        (FinancialYear(2024, 10000, None),),
        (FinancialYear(2024, 10000, None), FinancialYear(2022, 400000, None)),
        (FinancialYear(2024, 10000, None), FinancialYear(2023, None, -5000)),
        (FinancialYear(2024, 0, None), FinancialYear(2023, 0, None)),
        (FinancialYear(2024, 400000, None), FinancialYear(2023, 10000, None)),
    ],
    ids=["no figure", "one year", "years apart", "unpublished revenue", "no revenue", "rise"],
)
def test_a_company_without_two_comparable_years_raises_no_signal(
    builder: InvestigationBuilder, settings: RuleSettings, years: tuple[FinancialYear, ...]
) -> None:
    # GIVEN
    company_with(builder, *years)

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert found == []


def test_the_sharpest_drop_of_a_company_is_explained(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company_with(
        builder,
        FinancialYear(2024, 20000, None),
        FinancialYear(2023, 100000, None),
        FinancialYear(2022, 220000, None),
    )

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.strength == 0.8
    assert finding.explanation == (
        "Chiffre d'affaires en baisse de 80\u00a0%\u00a0: 100\u202f000\u00a0€ en 2023, "
        "puis 20\u202f000\u00a0€ en 2024, selon le registre national."
    )


def test_a_revenue_falling_to_nothing_has_the_full_strength(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    company_with(builder, FinancialYear(2024, 0, None), FinancialYear(2023, 90000, None))

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.strength == 1.0


@pytest.mark.parametrize(("minimum_drop", "flagged"), [(0.29, True), (0.3, True), (0.31, False)])
def test_the_minimum_drop_can_be_tuned(
    builder: InvestigationBuilder, settings: RuleSettings, minimum_drop: float, flagged: bool
) -> None:
    # GIVEN
    company_with(builder, FinancialYear(2024, 70000, None), FinancialYear(2023, 100000, None))
    tuned = replace(settings, thresholds={"minimum_drop": minimum_drop})

    # WHEN
    found = findings(builder, tuned)

    # THEN
    assert bool(found) is flagged


def test_a_threshold_set_in_the_file_of_the_user_changes_the_signals(
    builder: InvestigationBuilder, tmp_path: Path
) -> None:
    # GIVEN
    company_with(builder, FinancialYear(2024, 70000, None), FinancialYear(2023, 100000, None))
    user_file = tmp_path / "signals.toml"
    before = SignalEngine.configured(user_path=user_file).signals(builder.context())
    user_file.write_text("[rules.revenue_drop]\nminimum_drop = 0.3\n", encoding="utf-8")

    # WHEN
    after = SignalEngine.configured(user_path=user_file).signals(builder.context())

    # THEN
    assert [signal.rule for signal in before] == []
    assert [signal.rule for signal in after] == [RULE.name]
