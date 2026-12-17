import sqlite3
from dataclasses import replace
from datetime import date

import pytest

from investigation_builder import InvestigationBuilder
from lacis.signals.configuration import load_configuration
from lacis.signals.engine import SignalEngine
from lacis.signals.rule_settings import RuleSettings
from lacis.signals.rules import RULES
from lacis.signals.rules.creation_burst import (
    BurstLimits,
    CreationBurstRule,
    burst_strength,
    densest_burst,
    department_of,
)
from lacis.signals.signal import Finding, Severity
from lacis.storage.entities import CollectedEntity, EntityKind

RULE = CreationBurstRule()
PLUMBING = "43.22A"
BURST_DATES = (date(2025, 1, 10), date(2025, 2, 1), date(2025, 3, 15))
SPREAD_DATES = (date(2024, 1, 10), date(2024, 6, 1), date(2025, 3, 15))


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def settings() -> RuleSettings:
    return load_configuration(RULES)[RULE.name]


@pytest.fixture
def without_activity(settings: RuleSettings) -> RuleSettings:
    return replace(
        settings, thresholds={**settings.thresholds, "by_activity_and_department": False}
    )


def findings(builder: InvestigationBuilder, settings: RuleSettings) -> list[Finding]:
    return RULE.evaluate(builder.context(), settings)


def created(
    builder: InvestigationBuilder,
    dates: tuple[date, ...],
    activity: str | None = None,
    prefix: str = "SOCIETE",
) -> list[str]:
    return [
        builder.company(f"{prefix} {chr(ord('A') + position)}", day, activity)
        for position, day in enumerate(dates)
    ]


def directed_by(builder: InvestigationBuilder, director: str, companies: list[str]) -> None:
    for company in companies:
        builder.mandate(director, company)


def test_the_rule_ships_with_its_default_thresholds() -> None:
    # WHEN
    defaults = load_configuration(RULES)[RULE.name]

    # THEN
    assert RULE in RULES
    assert defaults.severity is Severity.LOW
    assert defaults.whole_number("minimum_companies") == 3
    assert defaults.whole_number("window_days") == 90
    assert defaults.switch("by_activity_and_department")
    assert defaults.whole_number("activity_minimum_companies") == 5
    assert defaults.whole_number("activity_window_days") == 30
    assert defaults.texts("excluded_legal_forms") == ()


def test_a_director_creating_companies_in_a_burst_is_flagged(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    companies = created(builder, BURST_DATES)
    directed_by(builder, director, companies)

    # WHEN
    [finding] = findings(builder, without_activity)

    # THEN
    assert finding.subject == director
    assert finding.justifying_entities == tuple(companies)
    assert finding.severity is None
    assert finding.explanation == (
        "3 entreprises créées en 65 jours, du 10/01/2025 au 15/03/2025, sous la direction de "
        "Paul MARTIN\u00a0: SOCIETE A, SOCIETE B, SOCIETE C."
    )


def test_creations_spread_over_time_are_not_flagged(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    directed_by(builder, director, created(builder, SPREAD_DATES))
    directed_by(builder, director, [builder.company("SANS DATE")])

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert found == []


def test_two_creations_are_not_a_burst(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    directed_by(builder, director, created(builder, BURST_DATES[:2]))

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert found == []


def test_creations_on_the_same_day_say_so(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    directed_by(builder, director, created(builder, (date(2025, 5, 2),) * 3))

    # WHEN
    [finding] = findings(builder, without_activity)

    # THEN
    assert finding.explanation.startswith(
        "3 entreprises créées le même jour, le 02/05/2025, sous la direction de Paul MARTIN"
    )


@pytest.mark.parametrize(
    ("configured", "raised"),
    [
        (Severity.LOW, Severity.MEDIUM),
        (Severity.MEDIUM, Severity.HIGH),
        (Severity.HIGH, Severity.HIGH),
    ],
)
def test_twice_the_minimum_raises_the_configured_severity(
    builder: InvestigationBuilder,
    without_activity: RuleSettings,
    configured: Severity,
    raised: Severity,
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    directed_by(builder, director, created(builder, BURST_DATES * 2))

    # WHEN
    [finding] = findings(builder, replace(without_activity, severity=configured))

    # THEN
    assert finding.severity is raised


def test_a_burst_at_one_address_keeps_the_configured_severity(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    address = builder.address("5 rue de la Gare 31000 Toulouse", postcode="31000")

    for company in created(builder, BURST_DATES):
        builder.registered_office(company, address)

    # WHEN
    [finding] = findings(builder, without_activity)

    # THEN
    assert finding.severity is None


def test_a_company_directing_new_companies_is_flagged(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    holding = builder.company("HOLDING MARTIN", date(2015, 1, 1))
    directed_by(builder, holding, created(builder, BURST_DATES))

    # WHEN
    [finding] = findings(builder, without_activity)

    # THEN
    assert finding.subject == holding
    assert "sous la direction de HOLDING MARTIN" in finding.explanation


def test_auditors_are_not_directors_of_a_burst(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    auditor = builder.person("Claire", "AUDIT")

    for company in created(builder, BURST_DATES):
        builder.mandate(auditor, company, "Commissaire aux comptes")

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert found == []


def test_companies_created_together_at_one_address_are_flagged(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    address = builder.address("5 rue de la Gare 31000 Toulouse", postcode="31000")
    companies = created(builder, BURST_DATES)

    for company in companies:
        builder.registered_office(company, address)

    # WHEN
    [finding] = findings(builder, without_activity)

    # THEN
    assert finding.subject == address
    assert finding.explanation.endswith("à cette adresse\u00a0: SOCIETE A, SOCIETE B, SOCIETE C.")


def activity_burst(builder: InvestigationBuilder, count: int, postcode: str = "31000") -> None:
    dates = tuple(date(2025, 3, 1 + 5 * (position % 6)) for position in range(count))

    for position, company in enumerate(created(builder, dates, PLUMBING)):
        address = builder.address(f"{position} rue Haute {postcode} Ville", postcode=postcode)
        builder.registered_office(company, address)


def test_creations_in_one_activity_and_department_are_flagged(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    activity_burst(builder, 5)

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.severity is None
    assert finding.explanation.startswith(
        "5 entreprises créées en 21 jours, du 01/03/2025 au 21/03/2025, dans l'activité "
        "43.22A du département 31\u00a0: "
    )
    assert len(finding.justifying_entities) == 4


def test_twice_as_many_creations_in_one_activity_are_more_severe(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    activity_burst(builder, 10)

    # WHEN
    [finding] = findings(builder, settings)

    # THEN
    assert finding.severity is Severity.MEDIUM


def test_the_activity_burst_can_be_switched_off(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    activity_burst(builder, 5)

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert found == []


def test_creations_in_several_departments_are_not_an_activity_burst(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    activity_burst(builder, 3, "31000")
    activity_burst(builder, 2, "69001")
    unknown = builder.company("SANS ADRESSE", date(2025, 3, 2), PLUMBING)
    builder.registered_office(unknown, builder.address("Lieu-dit sans code"))

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert found == []


@pytest.mark.parametrize(
    ("postcode", "department"),
    [
        ("31000", "31"),
        ("20090", "2A"),
        ("20200", "2B"),
        ("97400", "974"),
        ("1000", None),
        ("BRUXELLES", None),
        (None, None),
    ],
)
def test_departments_come_from_postcodes(postcode: str | None, department: str | None) -> None:
    # WHEN
    found = department_of(postcode)

    # THEN
    assert found == department


def test_the_densest_window_is_kept(builder: InvestigationBuilder) -> None:
    # GIVEN
    created(builder, (date(2025, 1, 1), date(2025, 5, 1), date(2025, 5, 2), date(2025, 5, 3)))
    companies = list(builder.context().entities.values())

    # WHEN
    burst = densest_burst(companies, BurstLimits(3, 90))

    # THEN
    assert burst is not None
    assert (burst.first, burst.last, burst.count) == (date(2025, 5, 1), date(2025, 5, 3), 3)


def test_a_burst_is_stronger_when_its_companies_are_closer_in_time(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    created(builder, (date(2025, 5, 1), date(2025, 5, 2), date(2025, 5, 3)))
    burst = densest_burst(list(builder.context().entities.values()), BurstLimits(3, 90))
    assert burst is not None

    # WHEN
    strength = burst_strength(burst, BurstLimits(3, 90))

    # THEN
    assert strength == pytest.approx(0.5 * (0.7 + 0.3 * (1 - 3 / 91)))


def test_the_engine_gives_the_signal_with_its_title(builder: InvestigationBuilder) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    directed_by(builder, director, created(builder, BURST_DATES))

    # WHEN
    [signal] = SignalEngine.configured().signals(builder.context())

    # THEN
    assert signal.title == "Rafale de créations"
    assert signal.severity is Severity.LOW


def test_a_holding_creating_three_companies_on_one_day_gives_a_low_signal(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    holding = builder.company("HOLDING MARTIN", date(2015, 1, 1))
    directed_by(builder, holding, created(builder, (date(2025, 5, 2),) * 3, prefix="SCI"))

    # WHEN
    [signal] = SignalEngine.configured().signals(builder.context())

    # THEN
    assert (signal.subject, signal.severity) == (holding, Severity.LOW)


def test_a_holding_creating_six_companies_in_a_burst_gives_a_medium_signal(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    holding = builder.company("HOLDING MARTIN", date(2015, 1, 1))
    directed_by(builder, holding, created(builder, (date(2025, 5, 2),) * 6, prefix="SCI"))

    # WHEN
    [signal] = SignalEngine.configured().signals(builder.context())

    # THEN
    assert (signal.subject, signal.severity) == (holding, Severity.MEDIUM)


def with_legal_form(builder: InvestigationBuilder, companies: list[str], code: str) -> None:
    for company in companies:
        entity = builder.graph_store.require_entity(company)
        builder.graph_store.save_entity(
            CollectedEntity(company, entity.label, {"legal_form": code}), builder.response
        )


def sci_burst(builder: InvestigationBuilder) -> str:
    holding = builder.company("HOLDING MARTIN", date(2015, 1, 1))
    companies = created(builder, (date(2025, 5, 2),) * 3, prefix="SCI")
    with_legal_form(builder, companies, "6540")
    directed_by(builder, holding, companies)

    return holding


def test_companies_of_every_legal_form_count_by_default(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    holding = sci_burst(builder)

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert [finding.subject for finding in found] == [holding]


def test_legal_forms_can_be_left_out_of_every_burst(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    bursts_of_two_legal_forms(builder)
    excluding = replace(
        settings, thresholds={**settings.thresholds, "excluded_legal_forms": ["6540", "5710"]}
    )

    # WHEN
    found = findings(builder, excluding)

    # THEN
    assert found == []


def test_bursts_of_two_legal_forms_are_flagged_by_default(
    builder: InvestigationBuilder, settings: RuleSettings
) -> None:
    # GIVEN
    bursts_of_two_legal_forms(builder)

    # WHEN
    found = findings(builder, settings)

    # THEN
    assert len(found) == 3


def bursts_of_two_legal_forms(builder: InvestigationBuilder) -> None:
    sci_burst(builder)
    address = builder.address("5 rue de la Gare 31000 Toulouse", postcode="31000")

    for entity in builder.context().entities_of(EntityKind.COMPANY):
        if entity.label.startswith("SCI"):
            builder.registered_office(entity.identifier, address)
    activity_companies = created(builder, (date(2025, 3, 1),) * 5, PLUMBING, prefix="PLOMBERIE")
    with_legal_form(builder, activity_companies, "5710")

    for position, company in enumerate(activity_companies):
        builder.registered_office(
            company, builder.address(f"{position} rue Haute 31000 Ville", postcode="31000")
        )


def test_associations_created_in_a_burst_are_not_flagged(
    builder: InvestigationBuilder, without_activity: RuleSettings
) -> None:
    # GIVEN
    director = builder.person("Paul", "MARTIN")
    associations = created(builder, BURST_DATES, prefix="AMICALE")

    for association in associations:
        builder.legal_category(association, "9220")
    directed_by(builder, director, associations)

    # WHEN
    found = findings(builder, without_activity)

    # THEN
    assert found == []
