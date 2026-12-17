from dataclasses import dataclass

from lacis.signals.context import InvestigationContext
from lacis.signals.facts import written_amount, written_share
from lacis.signals.rule_settings import RuleSettings, Threshold, ThresholdKind
from lacis.signals.signal import Finding
from lacis.storage.entities import EntityKind
from lacis.storage.finances import FinancialYear

MINIMUM_DROP = Threshold("minimum_drop", ThresholdKind.NUMBER, minimum=0.01, maximum=1)


@dataclass(frozen=True)
class RevenueDrop:
    year: int
    earlier_revenue: int
    later_revenue: int

    @property
    def share(self) -> float:
        return (self.earlier_revenue - self.later_revenue) / self.earlier_revenue

    @property
    def explanation(self) -> str:
        return (
            f"Chiffre d'affaires en baisse de {written_share(self.share)}\u00a0: "
            f"{written_amount(self.earlier_revenue)} en {self.year - 1}, puis "
            f"{written_amount(self.later_revenue)} en {self.year}, selon le registre national."
        )


def drops_in(years: tuple[FinancialYear, ...]) -> list[RevenueDrop]:
    revenues = {item.year: item.revenue for item in years if item.revenue is not None}

    return [
        RevenueDrop(year, earlier, revenue)
        for year, revenue in revenues.items()
        if (earlier := revenues.get(year - 1)) is not None and earlier > 0
    ]


@dataclass(frozen=True)
class RevenueDropRule:
    name: str = "revenue_drop"
    title: str = "Chute du chiffre d'affaires"
    thresholds: tuple[Threshold, ...] = (MINIMUM_DROP,)

    def evaluate(self, context: InvestigationContext, settings: RuleSettings) -> list[Finding]:
        minimum = settings.number(MINIMUM_DROP.name)
        findings = []

        for company in context.entities_of(EntityKind.COMPANY):
            drops = [
                drop
                for drop in drops_in(context.financial_years(company.identifier))
                if drop.share >= minimum
            ]

            if not drops:
                continue
            sharpest = max(drops, key=lambda drop: (drop.share, drop.year))
            findings.append(
                Finding(
                    subject=company.identifier,
                    strength=min(1.0, sharpest.share),
                    explanation=sharpest.explanation,
                    justifying_entities=(company.identifier,),
                )
            )

        return findings
