import importlib

import pytest


def weasyprint_available() -> bool:
    try:
        importlib.import_module("weasyprint")
    except (ImportError, OSError):
        return False

    return True


needs_weasyprint = pytest.mark.skipif(
    not weasyprint_available(), reason="WeasyPrint or Pango is not installed"
)
