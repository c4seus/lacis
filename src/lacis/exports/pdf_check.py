import tempfile
from datetime import datetime
from pathlib import Path

from lacis.exports.formats import export_pdf_report
from lacis.exports.json_export import ExportScope
from lacis.storage.investigations import InvestigationLibrary

SAMPLE_NAME = "verification-pdf"
SAMPLE_QUESTION = "Le rapport PDF s'écrit-il sur cet ordinateur\u00a0?"


def write_sample_report(destination: Path, written_at: datetime) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        library = InvestigationLibrary(Path(directory))
        library.create(SAMPLE_NAME, SAMPLE_QUESTION)

        with library.open(SAMPLE_NAME) as opened:
            export_pdf_report(opened, None, ExportScope(), destination, written_at)
