import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pypdf import PdfReader

from lacis.exports.pdf_check import SAMPLE_NAME, SAMPLE_QUESTION, write_sample_report
from pdf_engine import needs_weasyprint

WRITTEN_AT = datetime(2026, 11, 30, 9, 30, tzinfo=UTC)


def page_text(destination: Path) -> str:
    return " ".join(" ".join(page.extract_text().split()) for page in PdfReader(destination).pages)


@needs_weasyprint
def test_the_sample_report_is_the_report_of_an_empty_investigation(tmp_path: Path) -> None:
    destination = tmp_path / "essai.pdf"
    write_sample_report(destination, WRITTEN_AT)
    text = page_text(destination)
    assert f"Rapport d'enquête : {SAMPLE_NAME}" in text
    assert " ".join(SAMPLE_QUESTION.split()) in text
    assert "Réserves" in text


@needs_weasyprint
def test_the_sample_report_leaves_no_investigation_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolated_data_directory: Path
) -> None:
    temporary = tmp_path / "temporaire"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    write_sample_report(tmp_path / "essai.pdf", WRITTEN_AT)
    assert not any(temporary.rglob("investigation.sqlite3"))
    assert not any(isolated_data_directory.rglob("investigation.sqlite3"))
