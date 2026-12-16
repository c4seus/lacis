import re
from pathlib import Path
from urllib.parse import urlencode

from lacis.collectors.freeze_records import FrozenRecord
from lacis.collectors.http_client import SOURCE_NAMES
from lacis.details import written_moment
from lacis.exports.report import (
    VERDICT_ORDER,
    Finding,
    FreezeChecks,
    ReportContent,
    ReportedEntity,
    ReportedFinances,
    ReportedFreezeDecision,
    ReportedFreezeMatch,
    ReportedNote,
    ReportedSignal,
)
from lacis.exports.sections import ReportSection
from lacis.identity.homonyms import Confidence
from lacis.signals.facts import counted, written_amount
from lacis.storage.expansion_log import ExpansionOperation, RecordedExpansion
from lacis.storage.responses import ResponseSource, ResponseSummary

SUB_ITEM = "    - "
MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>|#~])")
SOURCE_DESCRIPTIONS = {
    ResponseSource.COMPANY_REGISTER: (
        "l'API Recherche d'entreprises de l'État, qui publie le registre national des "
        "entreprises\u00a0: identité, établissements, dirigeants, chiffres clés"
    ),
    ResponseSource.BODACC: (
        "le Bulletin officiel des annonces civiles et commerciales\u00a0: créations, "
        "modifications, procédures collectives et radiations"
    ),
    ResponseSource.ASSET_FREEZES: (
        "le registre national des gels de la Direction générale du Trésor\u00a0: les personnes, "
        "entités et navires visés par une mesure de gel des avoirs en vigueur en France"
    ),
}
EVIDENCE_ANCHOR = "preuve-"
NO_EVIDENCE = "aucune réponse enregistrée"
NO_EVIDENCE_TO_APPEND = (
    "Aucun constat, chiffre clé ni signal de ce rapport ne cite de réponse des sources\u00a0: "
    "il n'y a pas de preuve à annexer."
)
SIGNALS_COMPUTATION_HEADING = "### Calcul des signaux"
APPENDIX_INTRODUCTION = (
    "Chaque constat, chaque chiffre clé et chaque signal de ce rapport renvoie aux réponses "
    "des sources sur lesquelles il repose. L'empreinte SHA-256 permet de vérifier qu'une "
    "réponse conservée par Lacis n'a pas été modifiée."
)
SIGNALS_INTRODUCTION = (
    "Les signaux sont calculés par des règles explicables. Un signal est une piste qui "
    "mérite un examen, pas une accusation\u00a0: il ne prouve aucune fraude."
)
FINANCES_INTRODUCTION = (
    "Les chiffres clés sont ceux que le registre national publie pour les entreprises de ce "
    "rapport, tels qu'il les donne, du dernier exercice au plus ancien."
)
FINANCES_TABLE_HEAD = (
    "| Exercice | Chiffre d'affaires | Résultat net |",
    "| --- | ---: | ---: |",
)
NO_COMPANY_TEXT = "Aucune entreprise ne figure dans ce rapport."
FREEZES_INTRODUCTION = (
    "Les personnes et les entreprises de ce rapport sont comparées au registre national des gels "
    "de la Direction générale du Trésor, sur leurs noms, leurs dates de naissance, leurs "
    "nationalités et leurs SIREN. Une correspondance n'est retenue ou écartée que par une "
    "décision de l'enquêteur."
)
NO_REGISTER_TEXT = (
    "Le registre national des gels n'a pas été téléchargé\u00a0: aucune personne ni entreprise "
    "de ce rapport n'a été comparée à ses mesures."
)
NO_FREEZE_MATCH_TEXT = (
    "Aucune correspondance n'a été trouvée pour les entités comparées. Ce n'est pas la preuve "
    "qu'aucune n'est visée par une mesure de gel\u00a0: la comparaison s'arrête aux noms, aux "
    "dates de naissance, aux nationalités et aux SIREN publiés."
)
NO_REGISTER_RESERVE = (
    "Faute de copie locale du registre national des gels, ces personnes et entreprises n'ont "
    "pas été comparées à ses mesures\u00a0: "
)
UNCHECKED_RESERVE = (
    "Faute de nom ou de SIREN à comparer, ces entités n'ont pas été comparées au registre des "
    "gels\u00a0: "
)
SIREN_ONLY_RESERVE = (
    "Leur nom n'étant pas diffusé, ces entreprises n'ont été comparées au registre des gels que "
    "sur leur SIREN\u00a0: "
)
CONFIDENCE_WORDS = {
    Confidence.CERTAIN: "certaine",
    Confidence.PROBABLE: "probable",
    Confidence.WEAK: "faible",
}
FINDINGS_INTRODUCTION = (
    "Les constats sont les verdicts posés par l'enquêteur sur les entités, avec leurs raisons."
)
NO_RECORDED_EXPANSION = (
    "Aucune extension n'est enregistrée pour cette enquête\u00a0: Lacis ne les enregistrait pas "
    "encore quand elle a été construite."
)
PUBLIC_DATA_RESERVE = (
    "Les données viennent de registres publics et décrivent leur état aux dates de "
    "collecte\u00a0: elles ont pu changer depuis."
)
SIGNAL_RESERVE = (
    "Les signaux sont des pistes calculées par des règles\u00a0: chacun demande un retour aux "
    "sources avant toute conclusion."
)
GROWTH_SENTENCE = (
    "Elle s'étend ensuite de proche en proche, en suivant les liens jusqu'à la profondeur "
    "choisie à chaque extension."
)
NO_VERDICT_SINGULAR = "entité n'a"
NO_VERDICT_PLURAL = "entités n'ont"
EXPANDED_CLAUSES = {0: "aucune n'a été étendue", 1: "1 a été étendue"}
LEAD_SINGULAR = "reste une piste, dont les liens n'ont pas été recherchés"
LEAD_PLURAL = "restent des pistes, dont les liens n'ont pas été recherchés"
ESTABLISHMENT_SINGULAR = "établissement, décrit par son entreprise"
ESTABLISHMENT_PLURAL = "établissements, décrits par leur entreprise"
FOREIGN_COMPANY_SINGULAR = "entreprise étrangère, hors des registres français"
FOREIGN_COMPANY_PLURAL = "entreprises étrangères, hors des registres français"
UNEXPANDED_SINGULAR = "entité n'a pas été étendue\u00a0: ses autres liens restent inconnus"
UNEXPANDED_PLURAL = "entités n'ont pas été étendues\u00a0: leurs autres liens restent inconnus"
FILTERED_RESERVE = (
    "Ce rapport ne couvre que la vue filtrée du graphe\u00a0: les entités masquées par les "
    "filtres n'y figurent pas."
)


def escaped(text: str) -> str:
    return MARKDOWN_SPECIAL.sub(r"\\\1", text)


def quoted(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.strip().splitlines()]


def written_depth(depth: int) -> str:
    return counted(depth, "niveau", "niveaux") if depth else ""


def within_sentence(fact: str) -> str:
    if fact[:2].isupper():
        return fact

    return fact[:1].lower() + fact[1:]


def entity_heading(entity: ReportedEntity) -> str:
    facts = [within_sentence(fact) for fact in entity.facts]

    return ", ".join([f"**{escaped(entity.label)}**", entity.kind_label, *facts])


def unbroken(text: str) -> str:
    return text.replace(" ", "\u00a0")


def remarks_of(expansion: RecordedExpansion) -> str:
    remarks = []

    if expansion.cap is not None:
        remarks.append(f"limite de {expansion.cap} nouvelles entités atteinte")

    if expansion.cancelled:
        remarks.append("annulée")

    if expansion.failures:
        remarks.append(counted(expansion.failures, "échec", "échecs"))

    return ", ".join(remarks)


def expansions_table(expansions: tuple[RecordedExpansion, ...]) -> list[str]:
    remarks = [remarks_of(expansion) for expansion in expansions]
    headers = ["Date", "Entité", "Opération", "Profondeur", "Nouvelles entités"]
    alignments = ["---", "---", "---", "---:", "---:"]
    with_remarks = any(remarks)

    if with_remarks:
        headers.append("Remarques")
        alignments.append("---")
    lines = [f"| {' | '.join(headers)} |", f"| {' | '.join(alignments)} |"]

    for expansion, remark in zip(expansions, remarks, strict=True):
        cells = [
            unbroken(written_moment(expansion.started_at)),
            escaped(expansion.label),
            expansion.operation.label,
            written_depth(expansion.depth),
            str(expansion.new_entities),
        ]

        if with_remarks:
            cells.append(remark)
        lines.append(f"| {' | '.join(cells)} |")

    return lines


def written_measure(record: FrozenRecord) -> str:
    regime = escaped(" / ".join(record.regimes)) or "régime non précisé"
    basis = record.first_basis

    if basis is None or basis.adopted_on is None:
        return regime

    return f"{regime}\u00a0; mesure {escaped(basis.act)} du {basis.adopted_on:%d/%m/%Y}"


def listed_entity(entity: ReportedEntity, record: FrozenRecord) -> str:
    same_name = record.full_name.casefold() in {"", entity.label.casefold()}
    listed_name = "" if same_name else f" ({escaped(record.full_name)})"

    return (
        f"- **{escaped(entity.label)}**, {entity.kind_label}\u00a0: fiche {record.identifier} "
        f"du registre{listed_name}"
    )


def freeze_decision_line(reported: ReportedFreezeDecision) -> str:
    recorded = reported.decision

    return (
        f"{listed_entity(reported.entity, recorded.record)}, {written_measure(recorded.record)}. "
        f"Décision prise le {written_moment(recorded.decided_at)}, sur la publication du "
        f"{recorded.published_at.astimezone():%d/%m/%Y}."
    )


def freeze_match_line(reported: ReportedFreezeMatch) -> str:
    match = reported.match
    reasons = "\u00a0; ".join(within_sentence(escaped(reason)) for reason in match.reasons)

    return (
        f"{listed_entity(reported.entity, match.record)}, {written_measure(match.record)}. "
        f"Confiance {CONFIDENCE_WORDS[match.confidence]}\u00a0: {reasons}."
    )


def names_of(entities: tuple[ReportedEntity, ...]) -> str:
    return ", ".join(escaped(entity.label) for entity in entities)


def written_tags(tags: tuple[str, ...]) -> str:
    return ", ".join(escaped(tag) for tag in tags)


class MarkdownReport:
    def __init__(self, content: ReportContent) -> None:
        self.content = content
        self.numbers = {
            response.identifier: number
            for number, response in enumerate(content.evidence, start=1)
        }

    def references(self, sources: tuple[ResponseSummary, ...]) -> str:
        numbers = [self.numbers[source.identifier] for source in sources]
        cited = [f"[R{number}](#{EVIDENCE_ANCHOR}{number})" for number in numbers]

        return ", ".join(cited) or NO_EVIDENCE

    def text(self) -> str:
        shows = self.content.shows
        lines = [
            *self.title(),
            *(self.summary() if shows(ReportSection.SUMMARY) else []),
            *(self.method() if shows(ReportSection.METHOD) else []),
            *(self.findings() if shows(ReportSection.FINDINGS) else []),
            *(self.finances() if shows(ReportSection.FINANCES) else []),
            *(self.freezes() if shows(ReportSection.ASSET_FREEZES) else []),
            *(self.signals() if shows(ReportSection.SIGNALS) else []),
            *(self.notes() if shows(ReportSection.NOTES) else []),
            *self.reserves(),
            *(self.appendix() if shows(ReportSection.EVIDENCE) else []),
        ]

        return "\n".join(lines).rstrip() + "\n"

    def title(self) -> list[str]:
        content = self.content
        investigation = content.investigation
        produced = (
            f"Rapport produit le {written_moment(content.produced_at)} par Lacis "
            f"{content.version}, à partir de l'enquête créée le "
            f"{written_moment(investigation.created_at)}."
        )

        lines = [f"# Rapport d'enquête\u00a0: {escaped(investigation.name)}", ""]

        if investigation.question.strip():
            lines += [f"**Question\u00a0:** {escaped(investigation.question)}", ""]

        return [*lines, f"{produced} {self.coverage()}", ""]

    def coverage(self) -> str:
        size = self.content.size
        entities = counted(size.entities, "entité", "entités")
        links = counted(size.links, "lien", "liens")

        if self.content.filtered:
            return (
                f"Il couvre la vue filtrée du graphe\u00a0: {entities} sur {size.total_entities}, "
                f"et {links} entre elles."
            )

        return f"Il couvre toute l'enquête\u00a0: {entities} et {links}."

    def summary(self) -> list[str]:
        content = self.content
        verdicts = [
            f"{verdict.label}\u00a0: {len(found)}"
            for verdict in VERDICT_ORDER
            if (found := content.findings_with(verdict))
        ]
        items = []

        if content.shows(ReportSection.FINDINGS):
            items.append(
                f"Constats\u00a0: {', '.join(verdicts)}" if verdicts else "Aucun constat."
            )

        if content.shows(ReportSection.ASSET_FREEZES):
            items.append(self.freezes_summary())

        if content.shows(ReportSection.SIGNALS):
            items.append(counted(len(content.signals), "signal", "signaux"))

        if content.shows(ReportSection.NOTES):
            items.append(counted(len(content.notes), "note", "notes"))

        if not items:
            return []

        return ["## Synthèse", "", *(f"- {item}" for item in items), ""]

    def method(self) -> list[str]:
        lines = ["## Méthode", ""]
        dates = self.content.collection_dates

        if dates is None:
            lines += ["Aucune donnée n'a encore été collectée pour cette enquête.", ""]
        else:
            first, last = dates
            period = f"du {written_moment(first)} au {written_moment(last)}"
            lines += [f"Les données viennent de sources publiques, collectées {period}.", ""]

        return [*lines, *self.sources(), *self.expansions(), *self.computation()]

    def sources(self) -> list[str]:
        if not self.content.sources:
            return []
        lines = ["### Sources", ""]
        lines += [
            f"- **{SOURCE_NAMES[use.source]}** : {SOURCE_DESCRIPTIONS[use.source]}."
            for use in self.content.sources
        ]
        lines += [
            "",
            "| Source | Requêtes | Échecs | Réponses conservées | Période de collecte |",
            "| --- | ---: | ---: | ---: | --- |",
        ]

        for use in self.content.sources:
            period = (
                f"du {written_moment(use.first_collected_at)} au "
                f"{written_moment(use.last_collected_at)}"
                if use.first_collected_at and use.last_collected_at
                else "aucune réponse"
            )
            lines.append(
                f"| {SOURCE_NAMES[use.source]} | {use.requests} | {use.failures} | "
                f"{use.responses} | {period} |"
            )

        return [*lines, ""]

    def expansions(self) -> list[str]:
        lines = ["### Extensions", ""]
        expansions = self.content.expansions

        if not expansions:
            lines += [NO_RECORDED_EXPANSION, ""]
        else:
            starts = sum(item.operation is ExpansionOperation.ADDED for item in expansions)
            added = counted(starts, "entité ajoutée", "entités ajoutées")
            lines += [
                f"L'enquête part de {added} depuis la recherche. {GROWTH_SENTENCE}",
                "",
                *expansions_table(expansions),
                "",
            ]
        size = self.content.size

        if size.expanded or size.leads:
            sentences = [self.expandable_sentence(), self.unexpandable_sentence()]
            lines += [" ".join(sentence for sentence in sentences if sentence), ""]

        return lines

    def expandable_sentence(self) -> str:
        size = self.content.size
        entities = counted(size.entities, "entité", "entités")
        clauses = [EXPANDED_CLAUSES.get(size.expanded, f"{size.expanded} ont été étendues")]

        if size.leads:
            clauses.append(counted(size.leads, LEAD_SINGULAR, LEAD_PLURAL))

        return f"Le rapport compte {entities}\u00a0: {' et '.join(clauses)}."

    def unexpandable_sentence(self) -> str:
        size = self.content.size
        unexpandable = size.establishments + size.foreign_companies
        reasons = []

        if size.establishments:
            reasons.append(
                counted(size.establishments, ESTABLISHMENT_SINGULAR, ESTABLISHMENT_PLURAL)
            )

        if size.foreign_companies:
            reasons.append(
                counted(size.foreign_companies, FOREIGN_COMPANY_SINGULAR, FOREIGN_COMPANY_PLURAL)
            )

        if not reasons:
            return ""
        subject = (
            "La dernière ne peut pas être étendue"
            if unexpandable == 1
            else f"Les {unexpandable} autres ne peuvent pas être étendues"
        )

        return f"{subject}\u00a0: {', et '.join(reasons)}."

    def computation(self) -> list[str]:
        computed_at = self.content.signals_computed_at

        if computed_at is None:
            text = (
                "Les signaux n'ont pas pu être calculés\u00a0: le fichier de configuration des "
                "signaux n'est pas valide."
            )
        else:
            text = f"Les signaux ont été calculés le {written_moment(computed_at)}."

        return [SIGNALS_COMPUTATION_HEADING, "", text, ""]

    def findings(self) -> list[str]:
        content = self.content
        lines = ["## Constats", "", FINDINGS_INTRODUCTION, ""]

        if not content.findings:
            return [*lines, "Aucune entité n'a encore de verdict.", ""]

        for verdict in VERDICT_ORDER:
            found = content.findings_with(verdict)

            if not found:
                continue
            lines += [f"### {verdict.label} ({len(found)})", ""]

            for finding in found:
                lines += self.finding(finding)
            lines.append("")

        if content.without_verdict:
            undecided = counted(content.without_verdict, NO_VERDICT_SINGULAR, NO_VERDICT_PLURAL)
            lines += [f"{undecided} pas encore de verdict.", ""]

        return lines

    def finding(self, finding: Finding) -> list[str]:
        verdict = finding.verdict
        lines = [f"- {entity_heading(finding.entity)}"]
        reason = escaped(verdict.reason.strip()) or "aucune raison donnée"
        lines.append(f"{SUB_ITEM}Raison\u00a0: {reason}")

        if finding.entity.tags:
            lines.append(f"{SUB_ITEM}Tags\u00a0: {written_tags(finding.entity.tags)}")
        lines.append(f"{SUB_ITEM}Verdict posé le {written_moment(verdict.decided_at)}")

        if self.content.shows(ReportSection.EVIDENCE):
            lines.append(f"{SUB_ITEM}Preuves\u00a0: {self.references(finding.entity.sources)}")

        return lines

    def finances(self) -> list[str]:
        content = self.content
        lines = ["## Chiffres clés", "", FINANCES_INTRODUCTION, ""]
        published = [reported for reported in content.finances if reported.years]
        unpublished = [reported.entity for reported in content.finances if not reported.years]

        if not content.finances and not content.unread_companies:
            return [*lines, NO_COMPANY_TEXT, ""]

        for reported in published:
            lines += self.company_finances(reported)

        if unpublished:
            names = ", ".join(escaped(entity.label) for entity in unpublished)
            lines += [f"Aucun chiffre publié au registre national\u00a0: {names}.", ""]

        if content.unread_companies:
            names = ", ".join(escaped(entity.label) for entity in content.unread_companies)
            lines += [
                "Pas encore lues dans le registre national, leurs chiffres ne sont pas "
                f"connus\u00a0: {names}.",
                "",
            ]

        return lines

    def company_finances(self, reported: ReportedFinances) -> list[str]:
        lines = [
            f"### {escaped(reported.entity.label)}",
            "",
            *FINANCES_TABLE_HEAD,
            *(
                f"| {item.year} | {written_amount(item.revenue)} | "
                f"{written_amount(item.net_income)} |"
                for item in reported.years
            ),
            "",
        ]

        if self.content.shows(ReportSection.EVIDENCE):
            lines += [f"Preuve\u00a0: {self.references((reported.response,))}.", ""]

        return lines

    def freezes_summary(self) -> str:
        freezes = self.content.freezes

        if freezes.local_copy is None and not freezes.matched:
            return "Gels des avoirs\u00a0: registre non téléchargé"
        confirmed = counted(
            len(freezes.confirmed), "correspondance confirmée", "correspondances confirmées"
        )

        return f"Gels des avoirs\u00a0: {confirmed}, {len(freezes.pending)} en attente de décision"

    def freezes(self) -> list[str]:
        freezes = self.content.freezes
        lines = [
            "## Gels des avoirs",
            "",
            FREEZES_INTRODUCTION,
            "",
            self.copy_sentence(freezes),
            "",
        ]
        groups = (
            (
                "Correspondances confirmées",
                [freeze_decision_line(item) for item in freezes.confirmed],
            ),
            (
                "Correspondances écartées",
                [freeze_decision_line(item) for item in freezes.set_aside],
            ),
            (
                "Correspondances en attente de décision",
                [freeze_match_line(item) for item in freezes.pending],
            ),
        )

        for title, items in groups:
            if items:
                lines += [f"### {title} ({len(items)})", "", *items, ""]

        if freezes.local_copy is not None and not freezes.matched:
            lines += [NO_FREEZE_MATCH_TEXT, ""]

        return lines

    def copy_sentence(self, freezes: FreezeChecks) -> str:
        local_copy = freezes.local_copy

        if local_copy is None:
            return NO_REGISTER_TEXT
        response = local_copy.response
        compared = counted(
            len(freezes.compared),
            "personne ou entreprise comparée",
            "personnes et entreprises comparées",
        )

        return (
            f"Le registre comparé est la publication du "
            f"{local_copy.published_at.astimezone():%d/%m/%Y}, téléchargée le "
            f"{written_moment(response.collected_at)}, empreinte SHA-256 "
            f"`{response.fingerprint}`\u00a0: {compared}."
        )

    def signals(self) -> list[str]:
        lines = ["## Signaux", "", SIGNALS_INTRODUCTION, ""]

        if not self.content.signals:
            return [*lines, "Aucun signal ne concerne les entités de ce rapport.", ""]

        for reported in self.content.signals:
            lines += self.signal(reported)

        return lines

    def signal(self, reported: ReportedSignal) -> list[str]:
        signal = reported.signal
        score = f"{signal.score:.2f}".replace(".", ",")
        lines = [
            f"### {escaped(signal.title)}\u00a0: {escaped(reported.subject)}",
            "",
            f"Gravité {signal.severity.label.lower()}, score {score}.",
            "",
        ]

        if signal.explanation:
            lines += [escaped(signal.explanation), ""]

        if reported.entities:
            names = ", ".join(escaped(name) for name in reported.entities)
            lines += [f"Entités en cause\u00a0: {names}.", ""]

        if self.content.shows(ReportSection.EVIDENCE):
            lines += [f"Preuves\u00a0: {self.references(reported.sources)}.", ""]

        return lines

    def notes(self) -> list[str]:
        lines = ["## Notes", ""]

        if not self.content.notes:
            return [*lines, "Aucune note.", ""]

        for reported in self.content.notes:
            lines += self.note(reported)

        return lines

    def note(self, reported: ReportedNote) -> list[str]:
        entity = reported.entity

        return [
            f"### {escaped(entity.label)} ({entity.kind_label})",
            "",
            *quoted(reported.note.text),
            "",
            f"Note modifiée le {written_moment(reported.note.changed_at)}.",
            "",
        ]

    def reserves(self) -> list[str]:
        content = self.content
        items = [PUBLIC_DATA_RESERVE, SIGNAL_RESERVE]
        decisions = content.same_person_decisions
        items.append(
            "Deux personnes homonymes ne sont jamais fusionnées sans décision de "
            f"l'enquêteur\u00a0: "
            f"{counted(decisions, 'rapprochement a été décidé', 'rapprochements ont été décidés')}"
            "."
        )

        if content.failed_requests:
            items.append(
                f"{counted(content.failed_requests, 'requête a échoué', 'requêtes ont échoué')}"
                " pendant la collecte\u00a0: des informations peuvent manquer."
            )

        if content.size.leads:
            items.append(f"{counted(content.size.leads, UNEXPANDED_SINGULAR, UNEXPANDED_PLURAL)}.")

        if content.shows(ReportSection.ASSET_FREEZES):
            items += self.freeze_reserves()

        if content.filtered:
            items.append(FILTERED_RESERVE)

        return ["## Réserves", "", *(f"- {item}" for item in items), ""]

    def freeze_reserves(self) -> list[str]:
        freezes = self.content.freezes
        local_copy = freezes.local_copy
        reserves = []

        if local_copy is None and freezes.unchecked:
            reserves.append(f"{NO_REGISTER_RESERVE}{names_of(freezes.unchecked)}.")

        if local_copy is not None:
            published_on = local_copy.published_at.astimezone()
            reserves.append(
                "La comparaison avec le registre des gels porte sur sa publication du "
                f"{published_on:%d/%m/%Y}\u00a0: les mesures publiées depuis n'y figurent pas."
            )

        if local_copy is not None and freezes.unchecked:
            reserves.append(f"{UNCHECKED_RESERVE}{names_of(freezes.unchecked)}.")

        if freezes.siren_only:
            reserves.append(f"{SIREN_ONLY_RESERVE}{names_of(freezes.siren_only)}.")

        if freezes.pending:
            pending = counted(
                len(freezes.pending),
                "correspondance avec le registre des gels attend",
                "correspondances avec le registre des gels attendent",
            )
            reserves.append(
                f"{pending} une décision de l'enquêteur\u00a0: ces entités ne sont ni retenues "
                "ni écartées."
            )

        return reserves

    def appendix(self) -> list[str]:
        lines = ["## Annexe\u00a0: preuves", "", APPENDIX_INTRODUCTION, ""]

        if not self.content.evidence:
            return [*lines, NO_EVIDENCE_TO_APPEND, ""]

        for response in self.content.evidence:
            number = self.numbers[response.identifier]
            entry = (
                f'- <a id="{EVIDENCE_ANCHOR}{number}"></a>**R{number}** : '
                f"{SOURCE_NAMES[response.source]}, collectée le "
                f"{written_moment(response.collected_at)}, <{response.url}>"
            )

            if response.parameters:
                entry += f", paramètres `{urlencode(sorted(response.parameters.items()))}`"
            lines.append(f"{entry}, empreinte SHA-256 `{response.fingerprint}`")

        return [*lines, ""]


def markdown_text(content: ReportContent) -> str:
    return MarkdownReport(content).text()


def write_markdown(text: str, destination: Path) -> None:
    destination.write_text(text, encoding="utf-8", newline="\n")
