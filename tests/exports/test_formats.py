import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from freeze_registers import kept_register, listed_company
from graph_scenario import plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.exports.formats import (
    EXPORT_FORMATS,
    GEXF_FORMAT,
    HTML_GRAPH_FORMAT,
    JSON_FORMAT,
    MALTEGO_FORMAT,
    MARKDOWN_REPORT_FORMAT,
    OBSIDIAN_FORMAT,
    PDF_REPORT_FORMAT,
    ExportFormat,
    export_format,
)
from lacis.exports.json_export import FORMAT_NAME, ExportScope
from lacis.exports.sections import ReportSection
from lacis.storage.asset_freezes import asset_freezes_path
from lacis.storage.investigations import InvestigationLibrary
from sample_investigation import INVESTIGATION_NAME, QUESTION

EXPORTED_AT = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)


def test_every_format_has_a_key_a_menu_entry_and_an_extension() -> None:
    # WHEN
    described = [
        (candidate.key, candidate.menu_text, candidate.extension, candidate.folder)
        for candidate in EXPORT_FORMATS
    ]

    # THEN
    assert described == [
        ("markdown_report", "&Rapport Markdown…", ".md", False),
        ("pdf_report", "Rapport &PDF…", ".pdf", False),
        ("json", "&JSON…", ".json", False),
        ("obsidian", "&Obsidian…", "", True),
        ("gexf", "&Gephi…", ".gexf", False),
        ("maltego", "&Maltego…", ".csv", False),
        ("html_graph", "Format &HTML…", ".html", False),
    ]


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("obsidian", OBSIDIAN_FORMAT),
        ("json", JSON_FORMAT),
        ("markdown_report", MARKDOWN_REPORT_FORMAT),
        ("pdf_report", PDF_REPORT_FORMAT),
    ],
)
def test_a_format_is_found_by_its_key(key: str, expected: ExportFormat) -> None:
    # WHEN
    found = export_format(key)

    # THEN
    assert found is expected


def test_the_json_format_writes_the_investigation_opened(
    tmp_path: Path, library: InvestigationLibrary
) -> None:
    # GIVEN
    destination = tmp_path / "faux-plombiers-31.json"

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        scenario = plumbers_scenario(InvestigationBuilder(opened.connection))
        JSON_FORMAT.write(opened, None, ExportScope(), destination, EXPORTED_AT)

    # THEN
    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["format"] == FORMAT_NAME
    assert document["investigation"]["name"] == "faux-plombiers-31"
    assert document["exported_at"] == "2026-11-19T10:00:00+00:00"
    assert scenario.acme in {entity["identifier"] for entity in document["entities"]}
    assert document["signals"] == []


def test_the_markdown_report_format_writes_the_report_of_the_investigation(
    tmp_path: Path,
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    destination = tmp_path / "rapport.md"

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))
        MARKDOWN_REPORT_FORMAT.write(opened, None, ExportScope(), destination, EXPORTED_AT)

    # THEN
    text = destination.read_text(encoding="utf-8")
    assert text.startswith("# Rapport d'enquête\u00a0: faux-plombiers-31\n")
    assert f"**Question\u00a0:** {QUESTION}" in text
    assert "Il couvre toute l'enquête\u00a0: 9 entités" in text


def test_the_report_sections_shape_the_report_but_not_the_json(
    tmp_path: Path, library: InvestigationLibrary
) -> None:
    # GIVEN
    scope = ExportScope(None, frozenset({ReportSection.METHOD}))
    report, document = tmp_path / "rapport.md", tmp_path / "enquete.json"

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))
        MARKDOWN_REPORT_FORMAT.write(opened, None, scope, report, EXPORTED_AT)
        JSON_FORMAT.write(opened, None, scope, document, EXPORTED_AT)

    # THEN
    text = report.read_text(encoding="utf-8")
    assert "## Méthode\n" in text
    assert "## Constats\n" not in text
    assert json.loads(document.read_text(encoding="utf-8"))["entities"]


def test_the_obsidian_format_writes_a_vault_folder(
    tmp_path: Path, library: InvestigationLibrary
) -> None:
    # GIVEN
    destination = tmp_path / "coffre"

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))
        OBSIDIAN_FORMAT.write(opened, None, ExportScope(), destination, EXPORTED_AT)

    # THEN
    index = destination / "Enquête faux-plombiers-31.md"
    assert f"**Question\u00a0:** {QUESTION}" in index.read_text("utf-8")
    assert (destination / "Entreprises" / "ACME PLOMBERIE.md").is_file()


@pytest.mark.parametrize(
    ("export", "file_name", "expected"),
    [
        (GEXF_FORMAT, "graphe.gexf", "<title>faux-plombiers-31</title>"),
        (MALTEGO_FORMAT, "maltego.csv", "maltego.Company,,maltego.Company,,maltego.Person"),
        (HTML_GRAPH_FORMAT, "graphe.html", "<title>Lacis\u00a0: faux-plombiers-31</title>"),
    ],
)
def test_the_graph_formats_write_the_graph_of_the_investigation(
    tmp_path: Path,
    library: InvestigationLibrary,
    export: ExportFormat,
    file_name: str,
    expected: str,
) -> None:
    # GIVEN
    destination = tmp_path / file_name

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))
        export.write(opened, None, ExportScope(), destination, EXPORTED_AT)

    # THEN
    text = destination.read_text(encoding="utf-8")
    assert expected in text
    assert "ACME PLOMBERIE" in text


def test_the_report_is_compared_with_the_register_kept_in_the_data_directory(
    tmp_path: Path, library: InvestigationLibrary
) -> None:
    # GIVEN
    kept_register(asset_freezes_path(), listed_company(90003, "ACME PLOMBERIE"))
    destination = tmp_path / "rapport.md"

    # WHEN
    with library.open(INVESTIGATION_NAME) as opened:
        plumbers_scenario(InvestigationBuilder(opened.connection))
        MARKDOWN_REPORT_FORMAT.write(opened, None, ExportScope(), destination, EXPORTED_AT)

    # THEN
    text = destination.read_text(encoding="utf-8")
    assert "Le registre comparé est la publication du 28/11/2026" in text
    assert "- **ACME PLOMBERIE**, entreprise\u00a0: fiche 90003 du registre" in text
