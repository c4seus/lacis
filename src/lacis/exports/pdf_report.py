import base64
import html
import importlib
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import markdown
from markdown.extensions.tables import TableExtension

from lacis import __version__
from lacis.design.tokens import LIGHT_THEME
from lacis.details import written_moment
from lacis.exports.html_graph import colour_variables
from lacis.exports.markdown_report import markdown_text
from lacis.exports.report import ReportContent
from lacis.product import RESOURCE_DIRECTORY

PDF_VARIANT = "pdf/ua-1"
FONT_DIRECTORY = RESOURCE_DIRECTORY / "fonts"
STYLE_FILE = RESOURCE_DIRECTORY / "export" / "report.css"
FONTCONFIG_FILE = RESOURCE_DIRECTORY / "fontconfig" / "fonts.conf"
BUNDLED_PANGO = "libpango-1.0-0.dll"
FONT_FILES = (("Inter-Regular.ttf", 400), ("Inter-Medium.ttf", 500), ("Inter-SemiBold.ttf", 600))
ANCHOR = re.compile(r'<a id="(preuve-\d+)"></a>')
ANCHOR_TOKEN = re.compile(r"⟦(preuve-\d+)⟧")
RAW_HTML_PROCESSORS = ("html_block",)
REMOTE_INLINE_PATTERNS = ("html", "image_link", "image_reference", "short_image_ref")
UNAVAILABLE_TEXT = (
    "l'export PDF a besoin de WeasyPrint et de la bibliothèque Pango, "
    "qui ne sont pas disponibles sur cet ordinateur"
)
TITLE_PREFIX = "Rapport d'enquête\u00a0: "


class PdfUnavailableError(OSError):
    pass


def css_string(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")

    return f'"{escaped}"'


def font_faces() -> str:
    faces = []

    for file_name, weight in FONT_FILES:
        data = base64.b64encode((FONT_DIRECTORY / file_name).read_bytes()).decode("ascii")
        faces.append(
            f'@font-face{{font-family:"Inter";font-weight:{weight};'
            f"src:url(data:font/ttf;base64,{data});}}"
        )

    return "".join(faces)


def page_style(content: ReportContent) -> str:
    colours = LIGHT_THEME.colours
    margin_text = f'font-family:"Inter",sans-serif;font-size:8pt;color:{colours.muted_text};'
    name = css_string(content.investigation.name)
    produced = css_string(f"Produit le {written_moment(content.produced_at)}")

    return (
        "@page{size:A4;margin:22mm 18mm 20mm;"
        f"@top-left{{content:{name};{margin_text}}}"
        f"@top-right{{content:{produced};{margin_text}}}"
        f'@bottom-right{{content:"Page " counter(page) " sur " counter(pages);{margin_text}}}'
        "}"
    )


def report_body(text: str) -> str:
    converter = markdown.Markdown(extensions=[TableExtension()], output_format="html")

    for processor in RAW_HTML_PROCESSORS:
        converter.preprocessors.deregister(processor)

    for pattern in REMOTE_INLINE_PATTERNS:
        converter.inlinePatterns.deregister(pattern)
    tokenized = ANCHOR.sub(lambda found: f"⟦{found[1]}⟧", text)

    return ANCHOR_TOKEN.sub(r'<a id="\1"></a>', converter.convert(tokenized))


def report_html(content: ReportContent) -> str:
    title = html.escape(f"{TITLE_PREFIX}{content.investigation.name}")
    style = "".join(
        [
            font_faces(),
            f":root{{{colour_variables(LIGHT_THEME.colours)}}}",
            STYLE_FILE.read_text(encoding="utf-8"),
            page_style(content),
        ]
    )

    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">'
        f"<title>{title}</title>"
        '<meta name="author" content="Lacis">'
        f'<meta name="generator" content="Lacis {html.escape(__version__)}">'
        f"<style>{style}</style></head>"
        f"<body>{report_body(markdown_text(content))}</body></html>"
    )


def bundled_library_settings(executable: Path, environment: Mapping[str, str]) -> dict[str, str]:
    directory = executable.parent

    if not (directory / BUNDLED_PANGO).is_file():
        return {}
    settings = {
        "WEASYPRINT_DLL_DIRECTORIES": str(directory),
        "FONTCONFIG_FILE": str(FONTCONFIG_FILE),
    }

    return {name: value for name, value in settings.items() if name not in environment}


def weasyprint_module() -> ModuleType:
    os.environ.update(bundled_library_settings(Path(sys.executable), os.environ))

    return importlib.import_module("weasyprint")


def write_pdf_report(content: ReportContent, destination: Path) -> None:
    try:
        weasyprint = weasyprint_module()
    except (ImportError, OSError) as problem:
        raise PdfUnavailableError(UNAVAILABLE_TEXT) from problem
    document = weasyprint.HTML(string=report_html(content))
    document.write_pdf(destination, pdf_variant=PDF_VARIANT)
