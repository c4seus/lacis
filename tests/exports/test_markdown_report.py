import re
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from freeze_registers import (
    DOWNLOADED_AT,
    PUBLISHED_AT,
    kept_register,
    listed_company,
    listed_person,
)
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import COLLECTED_AT, InvestigationBuilder
from lacis import __version__
from lacis.collectors.fictional_records import FictionalFreeze
from lacis.collectors.freeze_records import frozen_record
from lacis.details import written_moment
from lacis.exports.json_export import ExportScope
from lacis.exports.markdown_report import escaped, markdown_text, unbroken, write_markdown
from lacis.exports.report import ReportBuilder, ReportContent
from lacis.exports.sections import ALL_REPORT_SECTIONS, ReportSection
from lacis.signals.signal import Severity, Signal
from lacis.signals.store import SignalReport
from lacis.storage.asset_freezes import AssetFreezeStore, open_asset_freezes
from lacis.storage.collection_log import CollectionLog, LoggedRequest
from lacis.storage.entities import CollectedEntity
from lacis.storage.expansion_log import ExpansionLog, ExpansionOperation, RecordedExpansion
from lacis.storage.finances import FinancialYear
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.graph_store import GraphStore
from lacis.storage.investigations import Investigation
from lacis.storage.notes import NoteStore
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore
from lacis.storage.tags import TagStore
from lacis.storage.verdicts import Verdict, VerdictStore

CREATED_AT = datetime(2026, 11, 10, 8, 0, tzinfo=UTC)
STARTED_AT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
DECIDED_AT = datetime(2026, 11, 12, 14, 0, tzinfo=UTC)
PRODUCED_AT = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)
COMPUTED_AT = datetime(2026, 11, 10, 0, 0, tzinfo=UTC)
INVESTIGATION = Investigation(
    "faux-plombiers-31",
    "Qui se cache derrière les plombiers du 12 rue des Lilas ?",
    CREATED_AT,
    Path("faux-plombiers-31"),
)


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    scenario = plumbers_scenario(builder)
    connection = builder.connection
    verdicts = VerdictStore(connection, now=lambda: DECIDED_AT)
    verdicts.save(scenario.dupont_services, Verdict.CONFIRMED, "Liquidée, puis *reprise*.")
    verdicts.save(scenario.acme, Verdict.SUSPECT, "Reprise d'activité.")
    verdicts.save(scenario.jean, Verdict.TO_CHECK, "")
    verdicts.save(scenario.invest, Verdict.DISMISSED, "Simple associé.")
    TagStore(connection).add(scenario.acme, "réseau Dupont")
    TagStore(connection).add(scenario.acme, "prioritaire")
    notes = NoteStore(connection, now=lambda: DECIDED_AT)
    notes.save(scenario.acme, "Même gérant que **DUPONT SERVICES**.\n\n## Relances\nAppeler.")
    log = CollectionLog(connection)
    log.record(
        LoggedRequest(STARTED_AT, ResponseSource.COMPANY_REGISTER, "/search", 200, timedelta(0))
    )
    log.record(
        LoggedRequest(STARTED_AT, ResponseSource.COMPANY_REGISTER, "/search", 503, timedelta(0))
    )
    expansions = ExpansionLog(connection)
    expansions.record(
        RecordedExpansion(
            STARTED_AT, ExpansionOperation.ADDED, scenario.acme, "ACME PLOMBERIE", 0, 1
        )
    )
    expansions.record(
        RecordedExpansion(
            STARTED_AT + timedelta(minutes=5),
            ExpansionOperation.EXPANDED,
            scenario.acme,
            "ACME PLOMBERIE",
            2,
            8,
            cap=200,
            cancelled=True,
            failures=2,
        )
    )

    return scenario


def signal_report(scenario: PlumbersScenario) -> SignalReport:
    phoenix = phoenix_report(scenario).signals[0]
    domiciliation = Signal(
        "mass_domiciliation",
        "Domiciliation de masse",
        scenario.address,
        Severity.LOW,
        0.4,
        "2 entreprises à la même adresse.",
        (),
    )

    return SignalReport((domiciliation, phoenix), 1, date(2026, 11, 10), "", COMPUTED_AT)


def content_of(
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    shown: frozenset[str] | None = None,
    report: SignalReport | None = None,
    chosen: frozenset[ReportSection] = ALL_REPORT_SECTIONS,
) -> ReportContent:
    report_builder = ReportBuilder(
        builder.connection, report or signal_report(scenario), ExportScope(shown, chosen)
    )

    return report_builder.content(INVESTIGATION, PRODUCED_AT)


def sections(text: str) -> dict[str, str]:
    found = {}

    for block in text.split("\n## ")[1:]:
        heading, _, body = block.partition("\n")
        found[heading] = body

    return found


def report_text(
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    shown: frozenset[str] | None = None,
    chosen: frozenset[ReportSection] = ALL_REPORT_SECTIONS,
) -> str:
    return markdown_text(content_of(builder, scenario, shown, chosen=chosen))


def test_the_report_opens_with_the_question_and_the_coverage(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    lines = report_text(builder, scenario).splitlines()

    # THEN
    assert lines[0] == "# Rapport d'enquête\u00a0: faux-plombiers-31"
    assert lines[2] == (
        "**Question\u00a0:** Qui se cache derrière les plombiers du 12 rue des Lilas ?"
    )
    assert lines[4] == (
        f"Rapport produit le {written_moment(PRODUCED_AT)} par Lacis {__version__}, "
        f"à partir de l'enquête créée le {written_moment(CREATED_AT)}. "
        "Il couvre toute l'enquête\u00a0: 9 entités et 11 liens."
    )


@pytest.mark.parametrize("question", ["", "   "], ids=["empty", "blank"])
def test_a_report_without_question_leaves_the_question_out(
    builder: InvestigationBuilder, question: str
) -> None:
    # GIVEN
    content = ReportBuilder(builder.connection, None, ExportScope()).content(
        replace(INVESTIGATION, question=question), PRODUCED_AT
    )

    # WHEN
    text = markdown_text(content)

    # THEN
    assert "Question" not in text
    assert text.splitlines()[2].startswith("Rapport produit le ")


def test_no_two_headings_of_the_report_share_the_same_text(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    headings = [line for line in report_text(builder, scenario).splitlines() if line[:1] == "#"]

    # THEN
    titles = [heading.lstrip("# ") for heading in headings]
    assert len(set(titles)) == len(titles)
    assert "### Calcul des signaux" in headings


def test_the_report_has_every_section_in_order(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    found = sections(report_text(builder, scenario))

    # THEN
    assert list(found) == [
        "Synthèse",
        "Méthode",
        "Constats",
        "Chiffres clés",
        "Gels des avoirs",
        "Signaux",
        "Notes",
        "Réserves",
        "Annexe\u00a0: preuves",
    ]


def test_the_summary_counts_findings_freezes_signals_and_notes(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    summary = sections(report_text(builder, scenario))["Synthèse"]

    # THEN
    verdicts = "Confirmé\u00a0: 1, Suspect\u00a0: 1, À vérifier\u00a0: 1, Écarté\u00a0: 1"
    assert summary.strip().splitlines() == [
        f"- Constats\u00a0: {verdicts}",
        "- Gels des avoirs\u00a0: registre non téléchargé",
        "- 2 signaux",
        "- 1 note",
    ]


def test_the_method_describes_the_sources_and_their_use(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    collected = written_moment(COLLECTED_AT)
    assert f"collectées du {collected} au {collected}." in method
    assert "- **Recherche d'entreprises** : l'API Recherche d'entreprises de l'État" in method
    assert "- **BODACC** : le Bulletin officiel des annonces civiles et commerciales" in method
    assert f"| Recherche d'entreprises | 2 | 1 | 1 | du {collected} au {collected} |" in method
    assert f"| BODACC | 0 | 0 | 1 | du {collected} au {collected} |" in method


def test_the_method_lists_every_expansion_with_its_depth(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    added_at = unbroken(written_moment(STARTED_AT))
    expanded_at = unbroken(written_moment(STARTED_AT + timedelta(minutes=5)))
    assert "L'enquête part de 1 entité ajoutée depuis la recherche." in method
    assert "| Date | Entité | Opération | Profondeur | Nouvelles entités | Remarques |" in method
    assert f"| {added_at} | ACME PLOMBERIE | Ajout depuis la recherche |  | 1 |  |" in method
    assert (
        f"| {expanded_at} | ACME PLOMBERIE | Extension | 2 niveaux | 8 | "
        "limite de 200 nouvelles entités atteinte, annulée, 2 échecs |"
    ) in method
    assert f"Les signaux ont été calculés le {written_moment(COMPUTED_AT)}." in method


def test_the_method_accounts_for_every_entity_of_the_report(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    assert (
        "Le rapport compte 9 entités\u00a0: aucune n'a été étendue et 6 restent des pistes, "
        "dont les liens n'ont pas été recherchés. Les 3 autres ne peuvent pas être "
        "étendues\u00a0: 2 établissements, décrits par leur entreprise, et 1 entreprise "
        "étrangère, hors des registres français."
    ) in method


def test_the_expansions_table_hides_the_remarks_when_there_are_none(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    scenario = plumbers_scenario(builder)
    ExpansionLog(builder.connection).record(
        RecordedExpansion(
            STARTED_AT, ExpansionOperation.EXPANDED, scenario.acme, "ACME PLOMBERIE", 1, 3
        )
    )

    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    started_at = unbroken(written_moment(STARTED_AT))
    assert "| Date | Entité | Opération | Profondeur | Nouvelles entités |\n" in method
    assert "| --- | --- | --- | ---: | ---: |\n" in method
    assert f"| {started_at} | ACME PLOMBERIE | Extension | 1 niveau | 3 |\n" in method
    assert "Remarques" not in method


def test_the_expansions_table_keeps_each_date_on_one_line(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    rows = [line for line in method.splitlines() if "| ACME PLOMBERIE |" in line]
    dates = [row.split(" | ")[0].removeprefix("| ") for row in rows]
    moments = [STARTED_AT, STARTED_AT + timedelta(minutes=5)]
    assert dates == [written_moment(moment).replace(" ", "\u00a0") for moment in moments]
    assert all(" " not in date for date in dates)


def test_the_method_says_when_no_expansion_was_recorded(
    builder: InvestigationBuilder, investigation_connection: sqlite3.Connection
) -> None:
    # GIVEN
    scenario = plumbers_scenario(builder)

    # WHEN
    method = sections(report_text(builder, scenario))["Méthode"]

    # THEN
    assert "Aucune extension n'est enregistrée pour cette enquête" in method
    assert "| Date |" not in method


def test_the_method_counts_the_entities_already_expanded(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    builder.address("1 RUE DU PORT 13002 MARSEILLE", expanded=True)
    builder.person("Camille", "LEROUX")

    # WHEN
    method = sections(markdown_text(content_of_empty(builder)))["Méthode"]

    # THEN
    assert (
        "Le rapport compte 2 entités\u00a0: 1 a été étendue et 1 reste une piste, dont les "
        "liens n'ont pas été recherchés.\n"
    ) in method


def test_the_method_says_when_every_lead_was_explored(builder: InvestigationBuilder) -> None:
    # GIVEN
    builder.address("1 RUE DU PORT 13002 MARSEILLE", expanded=True)

    # WHEN
    method = sections(markdown_text(content_of_empty(builder)))["Méthode"]

    # THEN
    assert "Le rapport compte 1 entité\u00a0: 1 a été étendue.\n" in method


def test_the_method_says_why_the_last_entity_cannot_be_expanded(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    builder.address("1 RUE DU PORT 13002 MARSEILLE", expanded=True)
    builder.person("Camille", "LEROUX", expanded=True)
    builder.foreign_company("LEROUX TRADING LTD")

    # WHEN
    method = sections(markdown_text(content_of_empty(builder)))["Méthode"]

    # THEN
    assert (
        "Le rapport compte 3 entités\u00a0: 2 ont été étendues. La dernière ne peut pas être "
        "étendue\u00a0: 1 entreprise étrangère, hors des registres français."
    ) in method


def content_of_empty(builder: InvestigationBuilder) -> ReportContent:
    return ReportBuilder(builder.connection, None, ExportScope()).content(
        INVESTIGATION, PRODUCED_AT
    )


def test_a_report_without_data_or_signals_says_so(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    content = ReportBuilder(investigation_connection, None, ExportScope()).content(
        INVESTIGATION, PRODUCED_AT
    )

    # WHEN
    found = sections(markdown_text(content))

    # THEN
    assert "Aucune donnée n'a encore été collectée pour cette enquête." in found["Méthode"]
    assert "### Sources" not in found["Méthode"]
    assert "Les signaux n'ont pas pu être calculés" in found["Méthode"]
    assert "- Aucun constat." in found["Synthèse"]
    assert "Aucune entité n'a encore de verdict." in found["Constats"]
    assert "Aucun signal ne concerne les entités de ce rapport." in found["Signaux"]
    assert "Aucune note." in found["Notes"]
    assert "0 rapprochement a été décidé." in found["Réserves"]
    assert NO_EVIDENCE_TEXT in found["Annexe\u00a0: preuves"]
    assert "Aucune entreprise ne figure dans ce rapport." in found["Chiffres clés"]


def test_the_findings_are_grouped_by_verdict(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    findings = sections(report_text(builder, scenario))["Constats"]

    # THEN
    headings = [line for line in findings.splitlines() if line.startswith("### ")]
    assert headings == [
        "### Confirmé (1)",
        "### Suspect (1)",
        "### À vérifier (1)",
        "### Écarté (1)",
    ]
    decided = written_moment(DECIDED_AT)
    assert "- **DUPONT SERVICES**, entreprise, SIREN " in findings
    assert (
        ", créée le 01/06/2019, fermée le 15/01/2023\n"
        "    - Raison\u00a0: Liquidée, puis \\*reprise\\*.\n"
        f"    - Verdict posé le {decided}"
    ) in findings
    assert "- **Jean DUPONT**, personne, né en 05/1980\n" in findings
    assert "- **DUPONT INVEST LTD**, entreprise étrangère, pays Royaume-Uni\n" in findings
    assert "    - Tags\u00a0: prioritaire, réseau Dupont\n" in findings
    assert "    - Raison\u00a0: aucune raison donnée\n" in findings
    assert "5 entités n'ont pas encore de verdict." in findings


def test_the_signals_are_sorted_by_severity_with_their_entities(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    signals = sections(report_text(builder, scenario))["Signaux"]

    # THEN
    assert signals.index("### Schéma phénix\u00a0: DUPONT SERVICES") < signals.index(
        "### Domiciliation de masse\u00a0: 12 RUE DES LILAS 31000 TOULOUSE"
    )
    assert "Gravité forte, score 0,85." in signals
    assert "Entités en cause\u00a0: ACME PLOMBERIE, Jean DUPONT, Jean Pierre DUPONT." in signals
    assert "Gravité faible, score 0,40.\n\n2 entreprises à la même adresse." in signals
    assert "un signal est une piste" in signals.lower()


def test_the_notes_are_quoted_under_their_entity(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    notes = sections(report_text(builder, scenario))["Notes"]

    # THEN
    assert (
        "### ACME PLOMBERIE (entreprise)\n\n"
        "> Même gérant que **DUPONT SERVICES**.\n"
        ">\n"
        "> ## Relances\n"
        "> Appeler.\n\n"
        f"Note modifiée le {written_moment(DECIDED_AT)}."
    ) in notes


def test_the_reserves_name_the_limits_of_the_report(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    reserves = sections(report_text(builder, scenario))["Réserves"].strip().splitlines()

    # THEN
    assert reserves[0].startswith("- Les données viennent de registres publics")
    assert reserves[1].startswith("- Les signaux sont des pistes")
    assert "1 rapprochement a été décidé." in reserves[2]
    assert reserves[3] == (
        "- 1 requête a échoué pendant la collecte\u00a0: des informations peuvent manquer."
    )
    assert reserves[4] == (
        "- 6 entités n'ont pas été étendues\u00a0: leurs autres liens restent inconnus."
    )
    assert reserves[5].startswith("- Faute de copie locale du registre national des gels, ")
    assert len(reserves) == 6


def test_the_filtered_view_reports_only_the_entities_shown(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown = frozenset({scenario.acme, scenario.dupont_services, scenario.jean})

    # WHEN
    text = report_text(builder, scenario, shown)

    # THEN
    assert (
        "Il couvre la vue filtrée du graphe\u00a0: 3 entités sur 9, et 1 lien entre elles." in text
    )
    found = sections(text)
    assert "### Écarté" not in found["Constats"]
    assert "Domiciliation de masse" not in found["Signaux"]
    assert "Schéma phénix" in found["Signaux"]
    assert "0 rapprochement a été décidé." in found["Réserves"]
    assert found["Réserves"].strip().splitlines()[-1] == (
        "- Ce rapport ne couvre que la vue filtrée du graphe\u00a0: les entités masquées par les "
        "filtres n'y figurent pas."
    )


def test_labels_cannot_break_the_markdown_of_the_report(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    builder.company("SOCIÉTÉ *ÉTOILE* | [LIENS] #1")

    # WHEN
    text = markdown_text(content_of_empty(builder))

    # THEN
    assert "*ÉTOILE*" not in text


def test_escaping_puts_a_backslash_before_every_markdown_sign() -> None:
    # WHEN
    label = escaped("SOCIÉTÉ *ÉTOILE* | [LIENS] #1")

    # THEN
    assert label == "SOCIÉTÉ \\*ÉTOILE\\* \\| \\[LIENS\\] \\#1"


def test_the_report_is_written_in_utf_8_with_unix_line_endings(tmp_path: Path) -> None:
    # GIVEN
    destination = tmp_path / "rapport.md"

    # WHEN
    write_markdown("# Rapport d'enquête\n", destination)

    # THEN
    assert destination.read_bytes() == "# Rapport d'enquête\n".encode()


def test_a_source_asked_without_any_response_kept_says_so(
    investigation_connection: sqlite3.Connection,
) -> None:
    # GIVEN
    CollectionLog(investigation_connection).record(
        LoggedRequest(STARTED_AT, ResponseSource.BODACC, "/notices", 500, timedelta(0))
    )

    # WHEN
    content = ReportBuilder(investigation_connection, None, ExportScope()).content(
        INVESTIGATION, PRODUCED_AT
    )

    # THEN
    assert "| BODACC | 1 | 1 | 0 | aucune réponse |" in markdown_text(content)


def test_a_report_where_every_entity_has_a_verdict_counts_none_left(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    VerdictStore(builder.connection).save(acme, Verdict.CONFIRMED, "Vérifié.")

    # WHEN
    findings = sections(markdown_text(content_of_empty(builder)))["Constats"]

    # THEN
    assert "### Confirmé (1)" in findings
    assert "pas encore de verdict" not in findings


NO_EVIDENCE_TEXT = (
    "Aucun constat, chiffre clé ni signal de ce rapport ne cite de réponse des sources\u00a0: "
    "il n'y a pas de preuve à annexer."
)
REFERENCE = re.compile(r"\[R(\d+)\]\(#preuve-(\d+)\)")
ANCHOR = re.compile(r'<a id="preuve-(\d+)"></a>\*\*R(\d+)\*\*')


def anchors_of(text: str) -> set[str]:
    return {number for number, label in ANCHOR.findall(text) if number == label}


def test_every_finding_and_signal_refers_to_the_appendix(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    found = sections(report_text(builder, scenario))

    # THEN
    anchors = anchors_of(found["Annexe\u00a0: preuves"])
    findings = [block for block in found["Constats"].split("\n- ")[1:] if block.startswith("**")]
    signals = found["Signaux"].split("\n### ")[1:]
    assert len(findings) == 4
    assert len(signals) == 2

    for fact in [*findings, *signals]:
        references = REFERENCE.findall(fact)
        assert references

        for label, number in references:
            assert label == number
            assert number in anchors


def test_the_appendix_lists_each_cited_response_once_with_its_evidence(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    response = builder.response

    # WHEN
    appendix = sections(report_text(builder, scenario))["Annexe\u00a0: preuves"]

    # THEN
    entries = [line for line in appendix.splitlines() if line.startswith("- ")]
    assert entries == [
        f'- <a id="preuve-1"></a>**R1** : Recherche d\'entreprises, collectée le '
        f"{written_moment(response.collected_at)}, <{response.url}>, "
        f"empreinte SHA-256 `{response.fingerprint}`"
    ]


def test_responses_are_numbered_in_the_order_the_report_cites_them(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.response = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER,
            "https://recherche-entreprises.example/search",
            b"[]",
            COLLECTED_AT,
            {"q": "AZUR PLOMBERIE", "page": "1"},
        )
    )
    azur = builder.company("AZUR PLOMBERIE")
    VerdictStore(builder.connection).save(azur, Verdict.CONFIRMED, "Même adresse.")

    # WHEN
    found = sections(report_text(builder, scenario))

    # THEN
    confirmed = found["Constats"].split("### Suspect")[0]
    assert "**AZUR PLOMBERIE**" in confirmed.split("- **DUPONT SERVICES**")[0]
    assert "    - Preuves\u00a0: [R1](#preuve-1)\n" in confirmed
    assert "    - Preuves\u00a0: [R2](#preuve-2)\n" in confirmed
    entries = [
        line for line in found["Annexe\u00a0: preuves"].splitlines() if line.startswith("- ")
    ]
    assert len(entries) == 2
    assert entries[0].startswith('- <a id="preuve-1"></a>**R1** : Recherche')
    assert ", paramètres `page=1&q=AZUR+PLOMBERIE`, empreinte SHA-256 `" in entries[0]


def test_a_fact_without_a_kept_response_says_so(
    builder: InvestigationBuilder,
) -> None:
    # GIVEN
    acme = builder.company("ACME PLOMBERIE")
    VerdictStore(builder.connection).save(acme, Verdict.SUSPECT, "")
    builder.connection.execute("DELETE FROM entity_source")

    # WHEN
    found = sections(markdown_text(content_of_empty(builder)))

    # THEN
    assert "    - Preuves\u00a0: aucune réponse enregistrée\n" in found["Constats"]
    assert NO_EVIDENCE_TEXT in found["Annexe\u00a0: preuves"]


def test_the_filtered_view_cites_only_the_responses_of_the_entities_shown(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.response = builder.bodacc_response
    lone = builder.company("SOCIÉTÉ ISOLÉE")
    VerdictStore(builder.connection).save(lone, Verdict.DISMISSED, "")
    shown = frozenset({scenario.acme})

    # WHEN
    appendix = sections(report_text(builder, scenario, shown))["Annexe\u00a0: preuves"]

    # THEN
    assert "BODACC" not in appendix
    assert anchors_of(appendix) == {"1"}


def test_the_report_keeps_only_the_chosen_sections_and_always_its_reserves(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = frozenset({ReportSection.METHOD, ReportSection.NOTES})

    # WHEN
    text = report_text(builder, scenario, chosen=chosen)

    # THEN
    assert text.startswith("# Rapport d'enquête\u00a0: faux-plombiers-31\n")
    assert list(sections(text)) == ["Méthode", "Notes", "Réserves"]


def test_the_summary_counts_only_the_sections_kept(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = frozenset({ReportSection.SUMMARY, ReportSection.SIGNALS})

    # WHEN
    summary = sections(report_text(builder, scenario, chosen=chosen))["Synthèse"]

    # THEN
    assert summary.strip().splitlines() == ["- 2 signaux"]


def test_a_summary_with_nothing_to_count_is_left_out(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = frozenset({ReportSection.SUMMARY, ReportSection.METHOD})

    # WHEN
    found = sections(report_text(builder, scenario, chosen=chosen))

    # THEN
    assert list(found) == ["Méthode", "Réserves"]


def test_a_report_without_its_appendix_cites_no_evidence(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = ALL_REPORT_SECTIONS - {ReportSection.EVIDENCE}
    content = content_of(builder, scenario, chosen=chosen)

    # WHEN
    text = markdown_text(content)

    # THEN
    assert content.evidence == ()
    assert "Preuves" not in text
    assert "preuve-" not in text
    assert "Annexe\u00a0: preuves" not in sections(text)


def test_the_appendix_cites_only_the_responses_of_the_sections_kept(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.response = builder.bodacc_response
    lone = builder.company("SOCIÉTÉ ISOLÉE")
    VerdictStore(builder.connection).save(lone, Verdict.DISMISSED, "")
    everything = sections(report_text(builder, scenario))["Annexe\u00a0: preuves"]
    chosen = frozenset({ReportSection.SIGNALS, ReportSection.EVIDENCE})

    # WHEN
    found = sections(report_text(builder, scenario, chosen=chosen))

    # THEN
    assert "BODACC" in everything
    assert "BODACC" not in found["Annexe\u00a0: preuves"]
    references = {number for _label, number in REFERENCE.findall(found["Signaux"])}
    assert references == anchors_of(found["Annexe\u00a0: preuves"])


def figures_of_plumbers(builder: InvestigationBuilder, scenario: PlumbersScenario) -> None:
    response = ResponseStore(builder.connection).save(
        CollectedResponse(
            ResponseSource.COMPANY_REGISTER,
            "https://recherche-entreprises.api.gouv.fr/search",
            b'{"results": []}',
            COLLECTED_AT + timedelta(hours=1),
            {"q": "111111111"},
        )
    )
    builder.finances(
        scenario.acme,
        (FinancialYear(2023, 480000, -12000), FinancialYear(2024, 640000, 31000)),
        response,
    )
    builder.finances(scenario.holding, (), response)


def test_the_key_figures_of_each_company_are_cited_with_their_response(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    figures_of_plumbers(builder, scenario)

    # WHEN
    found = sections(report_text(builder, scenario))

    # THEN
    figures = found["Chiffres clés"]
    assert (
        "### ACME PLOMBERIE\n\n"
        "| Exercice | Chiffre d'affaires | Résultat net |\n"
        "| --- | ---: | ---: |\n"
        "| 2024 | 640\u202f000\u00a0€ | 31\u202f000\u00a0€ |\n"
        "| 2023 | 480\u202f000\u00a0€ | \u221212\u202f000\u00a0€ |\n"
    ) in figures
    [number] = re.findall(r"Preuve\u00a0: \[R(\d+)\]\(#preuve-\1\)\.", figures)
    appendix = found["Annexe\u00a0: preuves"]
    assert re.search(rf"\*\*R{number}\*\* : .*paramètres `q=111111111`", appendix)


def test_the_key_figures_name_the_companies_without_published_or_known_figures(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    figures_of_plumbers(builder, scenario)

    # WHEN
    figures = sections(report_text(builder, scenario))["Chiffres clés"]

    # THEN
    assert "Aucun chiffre publié au registre national\u00a0: HOLDING DUPONT.\n" in figures
    assert (
        "Pas encore lues dans le registre national, leurs chiffres ne sont pas "
        "connus\u00a0: DUPONT SERVICES.\n"
    ) in figures
    assert "DUPONT INVEST LTD" not in figures


def test_the_key_figures_cite_no_response_without_the_evidence_appendix(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    figures_of_plumbers(builder, scenario)
    chosen = ALL_REPORT_SECTIONS - {ReportSection.EVIDENCE}

    # WHEN
    figures = sections(report_text(builder, scenario, chosen=chosen))["Chiffres clés"]

    # THEN
    assert "| 2024 | 640\u202f000\u00a0€ | 31\u202f000\u00a0€ |" in figures
    assert "Preuve" not in figures


def test_the_evidence_leaves_out_the_figures_when_they_are_not_chosen(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    figures_of_plumbers(builder, scenario)
    chosen = ALL_REPORT_SECTIONS - {ReportSection.FINANCES}

    # WHEN
    found = sections(report_text(builder, scenario, chosen=chosen))

    # THEN
    assert "Chiffres clés" not in found
    assert "q=111111111" not in found["Annexe\u00a0: preuves"]


def test_the_key_figures_of_a_filtered_view_keep_its_companies_only(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    figures_of_plumbers(builder, scenario)

    # WHEN
    figures = sections(report_text(builder, scenario, frozenset({scenario.holding})))[
        "Chiffres clés"
    ]

    # THEN
    assert "ACME PLOMBERIE" not in figures
    assert "DUPONT SERVICES" not in figures
    assert "Aucun chiffre publié au registre national\u00a0: HOLDING DUPONT." in figures


def freezes_text(
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    register_path: Path | None,
    shown: frozenset[str] | None = None,
) -> dict[str, str]:
    report_builder = ReportBuilder(
        builder.connection, signal_report(scenario), ExportScope(shown), register_path
    )

    return sections(markdown_text(report_builder.content(INVESTIGATION, PRODUCED_AT)))


def decided(
    builder: InvestigationBuilder, entity: str, freeze: FictionalFreeze, decision: FreezeDecision
) -> None:
    record = frozen_record(freeze.record())

    assert record is not None

    FreezeDecisionStore(builder.connection, now=lambda: DECIDED_AT).record(
        entity, record, PUBLISHED_AT, decision
    )


def test_a_report_without_register_says_that_nothing_was_compared(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    section = freezes_text(builder, scenario, None)["Gels des avoirs"]

    # THEN
    assert section.strip().splitlines() == [
        "Les personnes et les entreprises de ce rapport sont comparées au registre national des "
        "gels de la Direction générale du Trésor, sur leurs noms, leurs dates de naissance, leurs "
        "nationalités et leurs SIREN. Une correspondance n'est retenue ou écartée que par une "
        "décision de l'enquêteur.",
        "",
        "Le registre national des gels n'a pas été téléchargé\u00a0: aucune personne ni "
        "entreprise de ce rapport n'a été comparée à ses mesures.",
    ]


def test_the_report_lists_the_confirmed_set_aside_and_pending_matches(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    anne = builder.person("Anne", "LEFÈVRE")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite",
        listed_person(90001, "MARTIN", "Paul"),
        listed_person(90002, "LEFÈVRE", "Anne"),
        listed_company(90003, "ACME PLOMBERIE"),
    )
    decided(builder, anne, listed_person(90002, "LEFÈVRE", "Anne"), FreezeDecision.CONFIRMED)
    decided(builder, paul, listed_person(90001, "MARTIN", "Paul"), FreezeDecision.SET_ASIDE)

    # WHEN
    found = freezes_text(builder, scenario, path)

    # THEN
    with open_asset_freezes(path) as connection:
        local_copy = AssetFreezeStore(connection).local_copy()
    assert local_copy is not None
    measure = "UE Régime fictif - R (UE) 2026/9000\u00a0; mesure (UE) 2026/9001 du 12/03/2026"
    decided_on = (
        f"Décision prise le {written_moment(DECIDED_AT)}, sur la publication du 28/11/2026."
    )
    assert found["Gels des avoirs"].strip().split("\n\n")[1:] == [
        "Le registre comparé est la publication du 28/11/2026, téléchargée le "
        f"{written_moment(DOWNLOADED_AT)}, empreinte SHA-256 "
        f"`{local_copy.response.fingerprint}`\u00a0: 8 personnes et entreprises comparées.",
        "### Correspondances confirmées (1)",
        "- **Anne LEFÈVRE**, personne\u00a0: fiche 90002 du registre (LEFÈVRE Anne), "
        f"{measure}. {decided_on}",
        "### Correspondances écartées (1)",
        "- **Paul MARTIN**, personne\u00a0: fiche 90001 du registre (MARTIN Paul), "
        f"{measure}. {decided_on}",
        "### Correspondances en attente de décision (1)",
        f"- **ACME PLOMBERIE**, entreprise\u00a0: fiche 90003 du registre, {measure}. Confiance "
        "faible\u00a0: même dénomination\u00a0; SIREN absent de la fiche du registre.",
    ]
    assert found["Synthèse"].strip().splitlines()[1] == (
        "- Gels des avoirs\u00a0: 1 correspondance confirmée, 1 en attente de décision"
    )


def test_a_register_without_match_does_not_vouch_for_the_entities(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    path = kept_register(tmp_path / "asset-freezes.sqlite", listed_person(90001, "MARTIN", "Paul"))

    # WHEN
    found = freezes_text(builder, scenario, path)

    # THEN
    assert found["Gels des avoirs"].strip().split("\n\n")[-1] == (
        "Aucune correspondance n'a été trouvée pour les entités comparées. Ce n'est pas la preuve "
        "qu'aucune n'est visée par une mesure de gel\u00a0: la comparaison s'arrête aux noms, aux "
        "dates de naissance, aux nationalités et aux SIREN publiés."
    )
    assert found["Synthèse"].strip().splitlines()[1] == (
        "- Gels des avoirs\u00a0: 0 correspondance confirmée, 0 en attente de décision"
    )


def test_decisions_stay_in_the_report_when_the_register_is_no_longer_kept(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    record = FictionalFreeze(90004, "Personne morale", "ACME PLOMBERIE")
    decided(builder, scenario.acme, record, FreezeDecision.CONFIRMED)

    # WHEN
    found = freezes_text(builder, scenario, None)

    # THEN
    assert "### Correspondances confirmées (1)" in found["Gels des avoirs"]
    assert (
        "- **ACME PLOMBERIE**, entreprise\u00a0: fiche 90004 du registre, régime non précisé. "
        in found["Gels des avoirs"]
    )
    assert found["Synthèse"].strip().splitlines()[1] == (
        "- Gels des avoirs\u00a0: 1 correspondance confirmée, 0 en attente de décision"
    )


def test_the_matches_of_a_filtered_view_keep_its_entities_only(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    paul = builder.person("Paul", "MARTIN")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite",
        listed_person(90001, "MARTIN", "Paul"),
        listed_company(90003, "ACME PLOMBERIE"),
    )
    decided(builder, paul, listed_person(90001, "MARTIN", "Paul"), FreezeDecision.CONFIRMED)

    # WHEN
    section = freezes_text(builder, scenario, path, frozenset({scenario.acme}))["Gels des avoirs"]

    # THEN
    assert "1 personne ou entreprise comparée." in section
    assert "ACME PLOMBERIE" in section
    assert "Paul MARTIN" not in section


def test_a_measure_without_date_gives_its_regime_alone(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    freeze = FictionalFreeze(
        90003, "Personne morale", "ACME PLOMBERIE", legal_bases=("Mesure nationale fictive",)
    )
    path = kept_register(tmp_path / "asset-freezes.sqlite", freeze)

    # WHEN
    section = freezes_text(builder, scenario, path)["Gels des avoirs"]

    # THEN
    assert "fiche 90003 du registre, Mesure nationale fictive. Confiance faible" in section


def test_the_report_leaves_out_the_freezes_when_they_are_not_chosen(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    found = sections(
        report_text(builder, scenario, chosen=ALL_REPORT_SECTIONS - {ReportSection.ASSET_FREEZES})
    )

    # THEN
    assert "Gels des avoirs" not in found
    assert "Gels des avoirs" not in found["Synthèse"]


def reserves_of(found: dict[str, str]) -> list[str]:
    return found["Réserves"].strip().splitlines()


def test_without_register_every_person_and_company_is_named_in_the_reserves(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    reserves = reserves_of(freezes_text(builder, scenario, None))

    # THEN
    assert reserves[-1] == (
        "- Faute de copie locale du registre national des gels, ces personnes et entreprises "
        "n'ont pas été comparées à ses mesures\u00a0: ACME PLOMBERIE, DUPONT INVEST LTD, "
        "DUPONT SERVICES, HOLDING DUPONT, Jean DUPONT, Jean Pierre DUPONT."
    )


def test_the_reserves_give_the_publication_compared_and_the_pending_matches(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    path = kept_register(
        tmp_path / "asset-freezes.sqlite", listed_company(90003, "ACME PLOMBERIE")
    )

    # WHEN
    reserves = reserves_of(freezes_text(builder, scenario, path))

    # THEN
    assert reserves[-2:] == [
        "- La comparaison avec le registre des gels porte sur sa publication du "
        "28/11/2026\u00a0: les mesures publiées depuis n'y figurent pas.",
        "- 1 correspondance avec le registre des gels attend une décision de l'enquêteur\u00a0: "
        "ces entités ne sont ni retenues ni écartées.",
    ]


def test_entities_compared_partly_or_not_at_all_are_named_in_the_reserves(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> None:
    # GIVEN
    withheld = builder.company("Entreprise non diffusible")
    nameless = "foreign_company:0000000000000000"
    graph_store = GraphStore(builder.connection)
    graph_store.save_entity(
        CollectedEntity(withheld, "Entreprise non diffusible", {"diffusible": False}),
        builder.response,
    )
    graph_store.save_entity(CollectedEntity(nameless, "…"), builder.response)
    path = kept_register(tmp_path / "asset-freezes.sqlite", listed_person(90001, "MARTIN", "Paul"))

    # WHEN
    reserves = reserves_of(freezes_text(builder, scenario, path))

    # THEN
    assert reserves[-2:] == [
        "- Faute de nom ou de SIREN à comparer, ces entités n'ont pas été comparées au registre "
        "des gels\u00a0: ….",
        "- Leur nom n'étant pas diffusé, ces entreprises n'ont été comparées au registre des gels "
        "que sur leur SIREN\u00a0: Entreprise non diffusible.",
    ]


def test_the_reserves_say_nothing_of_the_register_when_its_section_is_left_out(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    reserves = sections(
        report_text(builder, scenario, chosen=ALL_REPORT_SECTIONS - {ReportSection.ASSET_FREEZES})
    )["Réserves"]

    # THEN
    assert "gels" not in reserves


def test_an_association_is_named_as_such_in_the_report(
    builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")

    # WHEN
    text = report_text(builder, scenario)

    # THEN
    assert "**ACME PLOMBERIE**, association" in text
    assert "**ACME PLOMBERIE**, entreprise" not in text
