from dataclasses import dataclass, field, replace
from datetime import datetime

from lacis.collectors.freeze_records import FrozenRecord
from lacis.graph.descriptions import spoken_label
from lacis.graph.drawing import kind_name
from lacis.graph.expansion import ExpansionReport
from lacis.graph.progress import ExpansionProgress
from lacis.identity.freeze_matches import FreezeMatch, measure_of
from lacis.identity.homonyms import Confidence, HomonymProposal
from lacis.overview import InvestigationOverview
from lacis.signals.facts import counted
from lacis.signals.signal import Signal
from lacis.storage.entities import EntityKind, kind_of

CONFIDENCE_LABELS = {
    Confidence.CERTAIN: "Certain",
    Confidence.PROBABLE: "Probable",
    Confidence.WEAK: "Faible",
}
EVIDENCE_PREFIX = "Indice du signal sur "
NO_SIGNAL_TEXT = "Aucun signal"
NO_HOMONYM_TEXT = "Aucun rapprochement en attente"
NO_FREEZE_TEXT = "Aucune correspondance en attente"
NO_REGISTER_TEXT = (
    "Registre des gels non téléchargé\u00a0: mettez-le à jour dans la fenêtre Sources du "
    "menu Édition."
)
NO_LEAD_TEXT = "Aucune piste à étendre"
UNAVAILABLE_SIGNALS_PREFIX = "Signaux indisponibles\u00a0: "
STARTING_TEXT = "Démarrage…"
CANCELLING_TEXT = "Annulation en cours…"


@dataclass(frozen=True)
class QueueEntity:
    identifier: str
    kind: EntityKind
    label: str
    explanation: str
    score: float | None = None
    association: bool = False

    @property
    def kind_label(self) -> str:
        return kind_name(self.kind, association=self.association)

    @property
    def written_score(self) -> str:
        return "" if self.score is None else f"{self.score:.2f}".replace(".", ",")


@dataclass(frozen=True)
class SignalGroup:
    rule: str
    title: str
    entities: tuple[QueueEntity, ...]


@dataclass(frozen=True)
class HomonymEntry:
    first: QueueEntity
    second: QueueEntity
    confidence: Confidence
    reasons: tuple[str, ...]

    @property
    def confidence_label(self) -> str:
        return CONFIDENCE_LABELS[self.confidence]

    @property
    def title(self) -> str:
        return f"{self.first.label} ↔ {self.second.label}"


@dataclass(frozen=True)
class FreezeEntry:
    entity: QueueEntity
    record: FrozenRecord
    published_at: datetime
    confidence: Confidence
    reasons: tuple[str, ...]

    @property
    def confidence_label(self) -> str:
        return CONFIDENCE_LABELS[self.confidence]

    @property
    def title(self) -> str:
        return f"{self.entity.label} ↔ {self.record.full_name}"

    @property
    def is_person(self) -> bool:
        return self.entity.kind is EntityKind.PERSON


def kept_entities(
    entities: tuple[QueueEntity, ...], identifiers: frozenset[str]
) -> tuple[QueueEntity, ...]:
    return tuple(entity for entity in entities if entity.identifier in identifiers)


@dataclass(frozen=True)
class ReviewQueue:
    signal_groups: tuple[SignalGroup, ...]
    homonyms: tuple[HomonymEntry, ...]
    leads: tuple[QueueEntity, ...]
    signal_problem: str = ""
    freezes: tuple[FreezeEntry, ...] = ()
    freezes_available: bool = False

    def keeping(self, identifiers: frozenset[str]) -> "ReviewQueue":
        groups = tuple(
            replace(group, entities=kept)
            for group in self.signal_groups
            if (kept := kept_entities(group.entities, identifiers))
        )
        homonyms = tuple(
            entry
            for entry in self.homonyms
            if {entry.first.identifier, entry.second.identifier} & identifiers
        )
        leads = tuple(lead for lead in self.leads if lead.identifier in identifiers)
        freezes = tuple(entry for entry in self.freezes if entry.entity.identifier in identifiers)

        return replace(self, signal_groups=groups, homonyms=homonyms, leads=leads, freezes=freezes)


class EntityLabels:
    def __init__(self, overview: InvestigationOverview) -> None:
        self.nodes = {node.identifier: node for node in overview.drawing.nodes}

    def entity(
        self, identifier: str, explanation: str, score: float | None, fallback_label: str = ""
    ) -> QueueEntity:
        node = self.nodes.get(identifier)

        if node is None:
            label = fallback_label or identifier

            return QueueEntity(identifier, kind_of(identifier), label, explanation, score)

        return QueueEntity(
            identifier, node.kind, spoken_label(node), explanation, score, node.association
        )

    def label(self, identifier: str) -> str:
        node = self.nodes.get(identifier)

        return spoken_label(node) if node is not None else identifier


def signal_group(rule: str, signals: list[Signal], labels: EntityLabels) -> SignalGroup:
    ordered = sorted(signals, key=lambda signal: (-signal.severity.rank, -signal.score))
    strongest = ordered[0]
    title = f"{strongest.title} · {strongest.severity.label.lower()}"
    entities: dict[str, QueueEntity] = {}

    for signal in ordered:
        entities.setdefault(
            signal.subject, labels.entity(signal.subject, signal.explanation, signal.score)
        )

    for signal in ordered:
        evidence = f"{EVIDENCE_PREFIX}{labels.label(signal.subject)}"

        for identifier in signal.justifying_entities:
            entities.setdefault(identifier, labels.entity(identifier, evidence, signal.score))

    return SignalGroup(rule, title, tuple(entities.values()))


def signal_groups(
    overview: InvestigationOverview, labels: EntityLabels
) -> tuple[SignalGroup, ...]:
    if overview.report is None:
        return ()
    by_rule: dict[str, list[Signal]] = {}

    for signal in overview.report.signals:
        by_rule.setdefault(signal.rule, []).append(signal)
    groups = [signal_group(rule, signals, labels) for rule, signals in by_rule.items()]
    strongest = {
        rule: max((signal.severity.rank, signal.score) for signal in signals)
        for rule, signals in by_rule.items()
    }

    return tuple(
        sorted(
            groups,
            key=lambda group: (
                -strongest[group.rule][0],
                -strongest[group.rule][1],
                group.title,
            ),
        )
    )


def homonym_entry(proposal: HomonymProposal, labels: EntityLabels) -> HomonymEntry:
    reasons = " · ".join(proposal.reasons)
    pair = proposal.pair
    first = labels.entity(pair.first.identifier, reasons, None, pair.first.label)
    second = labels.entity(pair.second.identifier, reasons, None, pair.second.label)

    return HomonymEntry(first, second, proposal.confidence, proposal.reasons)


def freeze_entry(match: FreezeMatch, published_at: datetime, labels: EntityLabels) -> FreezeEntry:
    record = match.record
    details = (
        *match.reasons,
        f"Mesure\u00a0: {measure_of(record)}",
        f"Fiche {record.identifier} du registre",
    )
    entity = labels.entity(match.entity, " · ".join(details), None, match.label)

    return FreezeEntry(entity, record, published_at, match.confidence, match.reasons)


def freeze_entries(
    overview: InvestigationOverview, labels: EntityLabels
) -> tuple[FreezeEntry, ...]:
    local_copy = overview.freezes.local_copy

    if local_copy is None:
        return ()

    return tuple(
        freeze_entry(match, local_copy.published_at, labels) for match in overview.freeze_proposals
    )


def review_queue(overview: InvestigationOverview) -> ReviewQueue:
    labels = EntityLabels(overview)

    return ReviewQueue(
        signal_groups(overview, labels),
        tuple(homonym_entry(proposal, labels) for proposal in overview.proposals),
        tuple(
            labels.entity(lead.identifier, lead.reason, None, lead.label)
            for lead in overview.unexpanded
        ),
        overview.signal_problem,
        freeze_entries(overview, labels),
        overview.freezes.local_copy is not None,
    )


def expansion_message(label: str, report: ExpansionReport) -> str:
    added = len(report.changes.new_entities)
    found = counted(added, "entité ajoutée", "entités ajoutées") if added else "rien de nouveau"
    message = f"Extension de {label} terminée\u00a0: {found}"

    if report.cap_reached:
        message = f"{message}. {report.cap_message}"

    if report.truncated_searches:
        message = f"{message}. {report.truncation_message}"

    if report.failures:
        failures = counted(len(report.failures), "source en échec", "sources en échec")
        message = f"{message} ({failures})"

    return message


def notices_message(label: str, report: ExpansionReport) -> str:
    new = len(report.changes.new_notices)
    withdrawn = len(report.changes.withdrawn_notices)
    parts = []

    if new:
        parts.append(counted(new, "nouvelle annonce", "nouvelles annonces"))

    if withdrawn:
        parts.append(counted(withdrawn, "annonce retirée", "annonces retirées"))
    found = ", ".join(parts) if parts else "rien de nouveau"

    return f"Annonces de {label} rafraîchies\u00a0: {found}"


def expansion_cancelled_message(label: str, report: ExpansionReport | None) -> str:
    added = 0 if report is None else len(report.changes.new_entities)

    if not added:
        return f"Extension de {label} annulée\u00a0: rien n'a été ajouté"
    found = counted(added, "entité ajoutée", "entités ajoutées")

    return f"Extension de {label} annulée\u00a0: {found} avant l'arrêt"


def notices_cancelled_message(label: str, report: ExpansionReport | None) -> str:
    return f"Rafraîchissement des annonces de {label} annulé"


@dataclass(frozen=True)
class RunningCollection:
    identifier: str
    title: str
    progress: ExpansionProgress = field(default_factory=ExpansionProgress)
    cancelling: bool = False

    @property
    def status_text(self) -> str:
        if self.cancelling:
            return CANCELLING_TEXT

        if self.progress == ExpansionProgress():
            return STARTING_TEXT

        return self.progress.summary

    @property
    def cancel_name(self) -> str:
        return f"Annuler\u00a0: {self.title}"


NEWS_PREFIX = "À examiner\u00a0: "


@dataclass(frozen=True)
class ReviewNews:
    signals: frozenset[tuple[str, str]] = frozenset()
    homonyms: frozenset[tuple[str, str]] = frozenset()
    freezes: frozenset[tuple[str, int]] = frozenset()

    def __or__(self, other: "ReviewNews") -> "ReviewNews":
        return ReviewNews(
            self.signals | other.signals,
            self.homonyms | other.homonyms,
            self.freezes | other.freezes,
        )

    @property
    def message(self) -> str:
        parts = []

        if self.signals:
            parts.append(
                counted(len(self.signals), "nouveau signal d'alerte", "nouveaux signaux d'alerte")
            )

        if self.homonyms:
            parts.append(
                counted(
                    len(self.homonyms),
                    "nouvel homonyme à vérifier",
                    "nouveaux homonymes à vérifier",
                )
            )

        if self.freezes:
            parts.append(
                counted(
                    len(self.freezes),
                    "nouvelle correspondance au registre des gels",
                    "nouvelles correspondances au registre des gels",
                )
            )

        return f"{NEWS_PREFIX}{' et '.join(parts)}." if parts else ""


def signal_keys(overview: InvestigationOverview) -> frozenset[tuple[str, str]]:
    signals = overview.report.signals if overview.report is not None else ()

    return frozenset((signal.rule, signal.subject) for signal in signals)


def homonym_keys(overview: InvestigationOverview) -> frozenset[tuple[str, str]]:
    return frozenset(proposal.pair.people for proposal in overview.proposals)


def freeze_keys(overview: InvestigationOverview) -> frozenset[tuple[str, int]]:
    return frozenset(match.key for match in overview.freeze_proposals)


def review_news(previous: InvestigationOverview, current: InvestigationOverview) -> ReviewNews:
    signals = (
        signal_keys(current) - signal_keys(previous)
        if previous.report is not None
        else frozenset()
    )

    return ReviewNews(
        signals,
        homonym_keys(current) - homonym_keys(previous),
        freeze_keys(current) - freeze_keys(previous),
    )
