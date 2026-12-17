import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from urllib.parse import quote

from lacis.collectors.bodacc import NOTICE_URL
from lacis.collectors.freeze_records import FrozenRecord
from lacis.collectors.http_client import SOURCE_NAMES
from lacis.graph.associations import is_association
from lacis.graph.drawing import ASSOCIATION_LABEL, is_closed, kind_name
from lacis.graph.expansion import EXPANDED_AT_ATTRIBUTE, PIVOT_KINDS
from lacis.graph.leads import is_known_as_director_only
from lacis.graph.mapping import spaced_siren
from lacis.signals.facts import counted, written_amount
from lacis.signals.signal import Severity, Signal
from lacis.signals.store import SignalReport
from lacis.storage.entities import Attributes, Entity, EntityKind, Link, LinkKind
from lacis.storage.finances import CompanyFinances, FinanceStore
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.graph_store import GraphStore
from lacis.storage.homonym_decisions import HomonymDecision, HomonymDecisionStore
from lacis.storage.notes import EntityNote, NoteStore
from lacis.storage.notices import NoticeFamily, NoticeRole, NoticeStore
from lacis.storage.responses import ResponseStore, ResponseSummary
from lacis.storage.tags import Tag, TagStore
from lacis.storage.verdicts import EntityVerdict, VerdictStore

DIRECTORY_ROOT = "https://annuaire-entreprises.data.gouv.fr"
SHORT_FINGERPRINT_LENGTH = 8
ACTIVE_TEXT = "Active"
CLOSED_COMPANY_TEXT = "Fermée"
OPEN_ESTABLISHMENT_TEXT = "Ouvert"
CLOSED_ESTABLISHMENT_TEXT = "Fermé"
HEAD_OFFICE_TEXT = "Siège"
DIRECTOR_ONLY_TEXT = "Connue comme dirigeante seulement"
DECIDED_LINK_TEXT = "Décision de l'enquêteur"
DECIDED_LINK_SHORT_TEXT = "Décision"
FOREIGN_LAW_TEXT = "Droit étranger"
FROZEN_TEXT = "Gel des avoirs"


class BadgeTone(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    OUTLINE = "outline"


@dataclass(frozen=True)
class Badge:
    text: str
    tone: BadgeTone


@dataclass(frozen=True)
class Reference:
    identifier: str
    kind: EntityKind
    label: str
    association: bool = False


def reference_of(entity: Entity) -> Reference:
    return Reference(entity.identifier, entity.kind, entity.label, is_association(entity))


DECISION_TEXTS = {
    HomonymDecision.SAME_PERSON: "Même personne que",
    HomonymDecision.DIFFERENT_PERSON: "Personne différente de",
}


@dataclass(frozen=True)
class DecisionLine:
    person: Reference
    other: Reference
    decision: HomonymDecision
    decided_at: datetime

    @property
    def text(self) -> str:
        return DECISION_TEXTS[self.decision]

    @property
    def written_date(self) -> str:
        return f"le {written_moment(self.decided_at)}"

    @property
    def spoken(self) -> str:
        return f"{self.text.lower()} {self.other.label}, décision prise {self.written_date}"


FREEZE_DECISION_TEXTS = {
    FreezeDecision.CONFIRMED: "Visée par une mesure de gel",
    FreezeDecision.SET_ASIDE: "Correspondance écartée",
}


@dataclass(frozen=True)
class FreezeLine:
    entity: Reference
    record: FrozenRecord
    decision: FreezeDecision
    decided_at: datetime
    published_at: datetime

    @property
    def text(self) -> str:
        return FREEZE_DECISION_TEXTS[self.decision]

    @property
    def is_confirmed(self) -> bool:
        return self.decision is FreezeDecision.CONFIRMED

    @property
    def listed_name(self) -> str:
        return self.record.full_name or f"Fiche {self.record.identifier}"

    @property
    def regime(self) -> str:
        return " / ".join(self.record.regimes) or "Régime non précisé"

    @property
    def measure(self) -> str:
        basis = self.record.first_basis
        source = (
            f"fiche {self.record.identifier} du registre publié le "
            f"{self.published_at.astimezone():%d/%m/%Y}"
        )

        if basis is None or basis.adopted_on is None:
            return f"Date de la mesure non précisée · {source}"

        return f"Mesure {basis.act} du {basis.adopted_on:%d/%m/%Y} · {source}"

    @property
    def written_date(self) -> str:
        return f"Décision prise le {written_moment(self.decided_at)}"

    @property
    def spoken(self) -> str:
        return (
            f"{self.text}\u00a0: {self.listed_name}, {self.regime}, {self.measure}, "
            f"{self.written_date.lower()}"
        )


@dataclass(frozen=True)
class SignalCard:
    title: str
    severity: Severity
    score: float
    explanation: str
    references: tuple[Reference, ...]

    @property
    def score_value(self) -> str:
        return f"{self.score:.2f}".replace(".", ",")

    @property
    def written_score(self) -> str:
        return f"score {self.score_value}"


@dataclass(frozen=True)
class LinkLine:
    role: str
    reference: Reference
    closed: bool
    sources: tuple["SourceLine", ...] = ()
    decided_on: str = ""

    @property
    def provenance(self) -> str:
        if self.decided_on:
            return DECIDED_LINK_TEXT

        return counted(len(self.sources), "réponse", "réponses")

    @property
    def short_provenance(self) -> str:
        return DECIDED_LINK_SHORT_TEXT if self.decided_on else self.provenance


@dataclass(frozen=True)
class SourceLine:
    response_identifier: int
    source_name: str
    collected_at: datetime
    fingerprint: str
    url: str

    @property
    def written_date(self) -> str:
        return written_moment(self.collected_at)

    @property
    def short_fingerprint(self) -> str:
        start = self.fingerprint[:SHORT_FINGERPRINT_LENGTH]
        end = self.fingerprint[-SHORT_FINGERPRINT_LENGTH:]

        return f"{start}…{end}"


FAMILY_LABELS = {
    NoticeFamily.CREATION: "Création",
    NoticeFamily.REGISTRATION: "Immatriculation",
    NoticeFamily.AMENDMENT: "Modification",
    NoticeFamily.INSOLVENCY: "Procédure collective",
    NoticeFamily.CONCILIATION: "Conciliation",
    NoticeFamily.PROFESSIONAL_RECOVERY: "Rétablissement professionnel",
    NoticeFamily.SALE: "Vente et cession",
    NoticeFamily.ACCOUNTS: "Dépôt des comptes",
    NoticeFamily.REMOVAL: "Radiation",
    NoticeFamily.MISCELLANEOUS: "Divers",
}
ALERT_FAMILIES = frozenset(
    {NoticeFamily.INSOLVENCY, NoticeFamily.PROFESSIONAL_RECOVERY, NoticeFamily.REMOVAL}
)
ROLE_NOTES = {
    NoticeRole.SUBJECT: "",
    NoticeRole.PREVIOUS_OPERATOR: "En tant qu'ancien exploitant",
    NoticeRole.PREVIOUS_OWNER: "En tant qu'ancien propriétaire",
    NoticeRole.MENTIONED: "Mentionnée dans l'annonce",
}


@dataclass(frozen=True)
class NoticeLine:
    identifier: str
    family: NoticeFamily
    published_on: date
    summary: str
    court: str
    judgment: str
    response_identifier: int
    role: NoticeRole
    withdrawn_at: datetime | None = None

    @property
    def written_date(self) -> str:
        return self.published_on.strftime("%d/%m/%Y")

    @property
    def family_label(self) -> str:
        return FAMILY_LABELS[self.family]

    @property
    def is_alert(self) -> bool:
        return self.family in ALERT_FAMILIES

    @property
    def is_withdrawn(self) -> bool:
        return self.withdrawn_at is not None

    @property
    def withdrawn_text(self) -> str:
        if self.withdrawn_at is None:
            return ""
        moment = self.withdrawn_at.astimezone()

        return f"Absente du BODACC au rafraîchissement du {moment:%d/%m/%Y}"

    @property
    def role_note(self) -> str:
        return ROLE_NOTES[self.role]

    @property
    def shown_judgment(self) -> str:
        repeated = self.judgment.casefold() in self.summary.casefold()

        return "" if repeated or not self.judgment else self.judgment

    @property
    def url(self) -> str:
        return NOTICE_URL.format(identifier=self.identifier)


@dataclass(frozen=True)
class FinancialYearLine:
    year: int
    revenue: str
    net_income: str


@dataclass(frozen=True)
class FinanceLines:
    years: tuple[FinancialYearLine, ...]
    source: SourceLine


@dataclass(frozen=True)
class EntityDetails:
    identifier: str
    kind: EntityKind
    name: str
    badges: tuple[Badge, ...]
    facts: tuple[str, ...]
    expanded_on: str
    copy_label: str
    copy_value: str
    directory_url: str
    signals: tuple[SignalCard, ...]
    links: tuple[LinkLine, ...]
    sources: tuple[SourceLine, ...]
    notices: tuple[NoticeLine, ...] = ()
    decisions: tuple[DecisionLine, ...] = ()
    note: EntityNote | None = None
    tags: tuple[Tag, ...] = ()
    verdict: EntityVerdict | None = None
    finances: FinanceLines | None = None
    freezes: tuple[FreezeLine, ...] = ()
    association: bool = False

    @property
    def kind_label(self) -> str:
        return kind_name(self.kind, association=self.association).capitalize()

    @property
    def expandable(self) -> bool:
        return self.kind in PIVOT_KINDS

    @property
    def has_notices(self) -> bool:
        return self.kind is EntityKind.COMPANY

    @property
    def expanded(self) -> bool:
        return bool(self.expanded_on)


def written_day(text: object) -> str:
    if not isinstance(text, str) or not text:
        return ""

    try:
        return date.fromisoformat(text).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def written_moment(moment: datetime) -> str:
    return moment.astimezone().strftime("%d/%m/%Y à %H:%M")


def written_month(text: object) -> str:
    if not isinstance(text, str) or "-" not in text:
        return ""
    year, month = text.split("-", 1)

    return f"{month}/{year}"


def text_of(attributes: Attributes, name: str) -> str:
    value = attributes.get(name)

    return value if isinstance(value, str) else ""


def withheld_directors(count: object) -> str:
    if not isinstance(count, int) or count < 1:
        return ""

    if count == 1:
        return "1 dirigeant non diffusible"

    return f"{count} dirigeants non diffusibles"


def spaced_siret(siret: str) -> str:
    return f"{spaced_siren(siret[:9])} {siret[9:]}"


def country_facts(attributes: Attributes) -> list[str]:
    country = text_of(attributes, "country")

    if not country:
        return []
    source = text_of(attributes, "country_source")

    if not source:
        return [f"Pays {country}"]

    return [f"Pays {country} ({source[0].lower()}{source[1:]})"]


def company_facts(attributes: Attributes) -> list[str]:
    siren = text_of(attributes, "siren")
    facts = [f"SIREN {spaced_siren(siren)}"] if siren else []
    created = written_day(attributes.get("creation_date"))
    closed = written_day(attributes.get("closing_date"))
    activity = text_of(attributes, "activity")
    facts += [f"Créée le {created}"] if created else []
    facts += [f"Fermée le {closed}"] if closed else []
    facts += [f"NAF {activity}"] if activity else []
    facts += country_facts(attributes)
    withheld = withheld_directors(attributes.get("hidden_director_count"))
    facts += [withheld] if withheld else []

    return facts


def establishment_facts(attributes: Attributes) -> list[str]:
    siret = text_of(attributes, "siret")
    facts = [f"SIRET {spaced_siret(siret)}"] if siret else []
    created = written_day(attributes.get("creation_date"))
    closed = written_day(attributes.get("closing_date"))
    activity = text_of(attributes, "activity")
    facts += [f"Créé le {created}"] if created else []
    facts += [f"Fermé le {closed}"] if closed else []
    facts += [f"NAF {activity}"] if activity else []

    return facts


def person_facts(attributes: Attributes) -> list[str]:
    born = written_month(attributes.get("birth_month"))
    nationality = text_of(attributes, "nationality")
    facts = [f"Né en {born}"] if born else []
    facts += [f"Nationalité {nationality}"] if nationality else []

    return facts


def address_facts(attributes: Attributes) -> list[str]:
    postcode = text_of(attributes, "postcode")
    city = text_of(attributes, "city")
    facts = [f"Code postal {postcode}"] if postcode else []
    facts += [f"Commune {city}"] if city else []

    return facts


def foreign_company_facts(attributes: Attributes) -> list[str]:
    country = text_of(attributes, "country")

    return [f"Pays {country}"] if country else []


FACTS = {
    EntityKind.COMPANY: company_facts,
    EntityKind.ESTABLISHMENT: establishment_facts,
    EntityKind.PERSON: person_facts,
    EntityKind.ADDRESS: address_facts,
    EntityKind.FOREIGN_COMPANY: foreign_company_facts,
}


def status_badges(graph_store: GraphStore, entity: Entity) -> list[Badge]:
    attributes = entity.attributes
    badges = []

    if entity.kind is EntityKind.COMPANY:
        if attributes.get("is_active") is True:
            badges.append(Badge(ACTIVE_TEXT, BadgeTone.ACTIVE))
        elif attributes.get("is_active") is False:
            badges.append(Badge(CLOSED_COMPANY_TEXT, BadgeTone.CLOSED))

        if attributes.get("is_under_foreign_law") is True:
            badges.append(Badge(FOREIGN_LAW_TEXT, BadgeTone.OUTLINE))

        if is_known_as_director_only(graph_store, entity):
            badges.append(Badge(DIRECTOR_ONLY_TEXT, BadgeTone.OUTLINE))

    if entity.kind is EntityKind.ESTABLISHMENT:
        if attributes.get("is_head_office") is True:
            badges.append(Badge(HEAD_OFFICE_TEXT, BadgeTone.OUTLINE))

        if is_closed(entity):
            badges.append(Badge(CLOSED_ESTABLISHMENT_TEXT, BadgeTone.CLOSED))
        elif attributes.get("is_open") is True:
            badges.append(Badge(OPEN_ESTABLISHMENT_TEXT, BadgeTone.ACTIVE))

    return badges


def copied(entity: Entity) -> tuple[str, str]:
    if entity.kind is EntityKind.COMPANY and text_of(entity.attributes, "siren"):
        return "Copier le SIREN", text_of(entity.attributes, "siren")

    if entity.kind is EntityKind.ESTABLISHMENT and text_of(entity.attributes, "siret"):
        return "Copier le SIRET", text_of(entity.attributes, "siret")

    if entity.kind is EntityKind.ADDRESS:
        return "Copier l'adresse", entity.label

    return "Copier le nom", entity.label


def directory_url(entity: Entity) -> str:
    siren = text_of(entity.attributes, "siren")
    siret = text_of(entity.attributes, "siret")

    if entity.kind is EntityKind.COMPANY and siren:
        return f"{DIRECTORY_ROOT}/entreprise/{siren}"

    if entity.kind is EntityKind.ESTABLISHMENT and siret:
        return f"{DIRECTORY_ROOT}/etablissement/{siret}"

    if entity.kind in {EntityKind.PERSON, EntityKind.ADDRESS}:
        return f"{DIRECTORY_ROOT}/rechercher?terme={quote(entity.label)}"

    return ""


class References:
    def __init__(self, graph_store: GraphStore) -> None:
        self.graph_store = graph_store

    def of(self, identifier: str) -> Reference:
        return reference_of(self.graph_store.require_entity(identifier))


def signal_cards(
    report: SignalReport | None, identifier: str, references: References
) -> list[SignalCard]:
    if report is None:
        return []
    concerned: list[Signal] = [
        signal
        for signal in report.signals
        if identifier == signal.subject or identifier in signal.justifying_entities
    ]
    ordered = sorted(concerned, key=lambda signal: (-signal.severity.rank, -signal.score))
    cards = []

    for signal in ordered:
        others = [
            other
            for other in dict.fromkeys((signal.subject, *signal.justifying_entities))
            if other != identifier
        ]
        cards.append(
            SignalCard(
                signal.title,
                signal.severity,
                signal.score,
                signal.explanation,
                tuple(references.of(other) for other in others),
            )
        )

    return cards


def link_role(link: Link, identifier: str, *, to_association: bool = False) -> str:
    seen_from_source = link.source == identifier
    roles = {
        LinkKind.ESTABLISHMENT_OF: ("Entreprise", "Établissement"),
        LinkKind.LOCATED_AT: ("Adresse", "Établissement"),
        LinkKind.REGISTERED_OFFICE: ("Siège social", "Siège de"),
        LinkKind.SAME_PERSON: ("Même personne", "Même personne"),
    }

    if link.kind is LinkKind.MANDATE:
        return f"{link.role} de" if seen_from_source else link.role

    if link.kind is LinkKind.ESTABLISHMENT_OF and to_association:
        return ASSOCIATION_LABEL.capitalize()
    from_source, from_target = roles[link.kind]

    return from_source if seen_from_source else from_target


def decided_on(link: Link) -> str:
    if link.kind is not LinkKind.SAME_PERSON:
        return ""

    return f"{DECIDED_LINK_TEXT}, le {written_moment(link.last_collected_at)}"


def link_lines(graph_store: GraphStore, identifier: str) -> list[LinkLine]:
    lines = []

    for link in graph_store.links_of(identifier):
        other = graph_store.require_entity(
            link.target if link.source == identifier else link.source
        )
        sources = [
            source_line(summary) for summary in graph_store.sources_of_link(link.identifier)
        ]
        lines.append(
            LinkLine(
                link_role(link, identifier, to_association=is_association(other)),
                reference_of(other),
                is_closed(other),
                tuple(reversed(sources)),
                decided_on(link),
            )
        )

    return sorted(lines, key=lambda line: (line.role, line.reference.label))


def source_line(summary: ResponseSummary) -> SourceLine:
    return SourceLine(
        summary.identifier,
        SOURCE_NAMES[summary.source],
        summary.collected_at,
        summary.fingerprint,
        summary.url,
    )


def finance_lines(finances: CompanyFinances | None) -> FinanceLines | None:
    if finances is None:
        return None

    return FinanceLines(
        tuple(
            FinancialYearLine(
                item.year, written_amount(item.revenue), written_amount(item.net_income)
            )
            for item in finances.years
        ),
        source_line(finances.response),
    )


def notice_lines(connection: sqlite3.Connection, identifier: str) -> list[NoticeLine]:
    by_family = NoticeStore(connection).notices_of_company(identifier)
    lines = [
        NoticeLine(
            company_notice.notice.identifier,
            company_notice.notice.family,
            company_notice.notice.published_on,
            company_notice.notice.summary,
            company_notice.notice.court,
            company_notice.notice.judgment,
            company_notice.notice.response_identifier,
            company_notice.role,
            company_notice.notice.withdrawn_at,
        )
        for notices in by_family.values()
        for company_notice in notices
    ]

    return sorted(lines, key=lambda line: (line.published_on, line.identifier), reverse=True)


def decision_lines(connection: sqlite3.Connection, identifier: str) -> list[DecisionLine]:
    references = References(GraphStore(connection))
    lines = []

    for recorded in HomonymDecisionStore(connection).decisions():
        people = (recorded.first_person, recorded.second_person)

        if identifier not in people:
            continue
        other = people[1] if people[0] == identifier else people[0]
        lines.append(
            DecisionLine(
                references.of(identifier),
                references.of(other),
                recorded.decision,
                recorded.decided_at,
            )
        )

    return sorted(lines, key=lambda line: line.decided_at, reverse=True)


def freeze_lines(connection: sqlite3.Connection, identifier: str) -> list[FreezeLine]:
    references = References(GraphStore(connection))
    lines = [
        FreezeLine(
            references.of(identifier),
            recorded.record,
            recorded.decision,
            recorded.decided_at,
            recorded.published_at,
        )
        for recorded in FreezeDecisionStore(connection).decisions()
        if recorded.entity == identifier
    ]

    return sorted(lines, key=lambda line: (not line.is_confirmed, line.record.identifier))


def freeze_badges(lines: list[FreezeLine]) -> list[Badge]:
    if any(line.is_confirmed for line in lines):
        return [Badge(FROZEN_TEXT, BadgeTone.CLOSED)]

    return []


def entity_details(
    connection: sqlite3.Connection, identifier: str, report: SignalReport | None
) -> EntityDetails | None:
    graph_store = GraphStore(connection)
    entity = graph_store.entity(identifier)

    if entity is None:
        return None
    copy_label, copy_value = copied(entity)
    expanded_at = entity.attributes.get(EXPANDED_AT_ATTRIBUTE)
    expanded_on = (
        f"Étendue le {written_moment(datetime.fromisoformat(expanded_at))}"
        if isinstance(expanded_at, str) and expanded_at
        else ""
    )
    sources = [source_line(summary) for summary in graph_store.sources_of_entity(identifier)]
    freezes = freeze_lines(connection, identifier)

    return EntityDetails(
        identifier=identifier,
        kind=entity.kind,
        name=entity.label,
        badges=(*freeze_badges(freezes), *status_badges(graph_store, entity)),
        facts=tuple(FACTS[entity.kind](entity.attributes)),
        expanded_on=expanded_on,
        copy_label=copy_label,
        copy_value=copy_value,
        directory_url=directory_url(entity),
        signals=tuple(signal_cards(report, identifier, References(graph_store))),
        links=tuple(link_lines(graph_store, identifier)),
        sources=tuple(reversed(sources)),
        notices=tuple(notice_lines(connection, identifier)),
        decisions=tuple(decision_lines(connection, identifier)),
        note=NoteStore(connection).note(identifier),
        tags=TagStore(connection).tags_of(identifier),
        verdict=VerdictStore(connection).verdict(identifier),
        finances=finance_lines(FinanceStore(connection).finances_of(identifier)),
        freezes=tuple(freezes),
        association=is_association(entity),
    )


def raw_response(connection: sqlite3.Connection, response_identifier: int) -> str:
    body = ResponseStore(connection).read(response_identifier).body

    try:
        return json.dumps(json.loads(body), ensure_ascii=False, indent=2)
    except ValueError:
        return body.decode("utf-8", errors="replace")
