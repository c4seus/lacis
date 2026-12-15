from dataclasses import dataclass

from lacis.signals.context import InvestigationContext
from lacis.signals.facts import written_amount
from lacis.signals.rule_settings import RuleSettings, Threshold, ThresholdKind
from lacis.signals.signal import Finding
from lacis.storage.entities import EntityKind
from lacis.storage.finances import FinancialYear

MINIMUM_YEARS = Threshold("minimum_years", ThresholdKind.WHOLE_NUMBER, minimum=2)


@dataclass(frozen=True)
class LossRun:
    losses: tuple[tuple[int, int], ...]

    @property
    def explanation(self) -> str:
        first, last = self.losses[0][0], self.losses[-1][0]
        amounts = ", ".join(f"{written_amount(loss)} en {year}" for year, loss in self.losses)

        return (
            f"Pertes sur {len(self.losses)} exercices de suite, de {first} à {last}\u00a0: "
            f"{amounts}, selon le registre national."
        )


def loss_runs(years: tuple[FinancialYear, ...]) -> list[LossRun]:
    losses = sorted(
        (item.year, item.net_income)
        for item in years
        if item.net_income is not None and item.net_income < 0
    )
    runs: list[list[tuple[int, int]]] = []

    for loss in losses:
        if runs and runs[-1][-1][0] == loss[0] - 1:
            runs[-1].append(loss)
        else:
            runs.append([loss])

    return [LossRun(tuple(run)) for run in runs]


@dataclass(frozen=True)
class RepeatedLossesRule:
    name: str = "repeated_losses"
    title: str = "Pertes répétées"
    thresholds: tuple[Threshold, ...] = (MINIMUM_YEARS,)

    def evaluate(self, context: InvestigationContext, settings: RuleSettings) -> list[Finding]:
        minimum = settings.whole_number(MINIMUM_YEARS.name)
        findings = []

        for company in context.entities_of(EntityKind.COMPANY):
            runs = [
                run
                for run in loss_runs(context.financial_years(company.identifier))
                if len(run.losses) >= minimum
            ]

            if not runs:
                continue
            longest = max(runs, key=lambda run: (len(run.losses), run.losses[-1][0]))
            findings.append(
                Finding(
                    subject=company.identifier,
                    strength=1.0,
                    explanation=longest.explanation,
                    justifying_entities=(company.identifier,),
                )
            )

        return findings
