import pytest
from PySide6.QtCore import Qt

from lacis.ui.data_table import RowTableModel

TITLES = ("Entité", "Ville")


def test_a_row_table_model_counts_the_rows_it_shows() -> None:
    # GIVEN
    model: RowTableModel[str] = RowTableModel(TITLES)

    # WHEN
    model.show_rows(("ACME PLOMBERIE", "DUPONT SERVICES"))

    # THEN
    assert (model.rowCount(), model.columnCount()) == (2, 2)
    assert model.rowCount(model.index(0, 0)) == 0
    assert model.columnCount(model.index(0, 0)) == 0


@pytest.mark.parametrize(
    ("orientation", "role", "title"),
    [
        (Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole, "Ville"),
        (Qt.Orientation.Horizontal, Qt.ItemDataRole.AccessibleTextRole, "Ville"),
        (Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole, None),
        (Qt.Orientation.Vertical, Qt.ItemDataRole.DisplayRole, None),
    ],
    ids=["shown", "spoken", "tooltip", "row"],
)
def test_a_row_table_model_titles_its_columns_for_the_eye_and_the_screen_reader(
    orientation: Qt.Orientation, role: Qt.ItemDataRole, title: str | None
) -> None:
    # GIVEN
    model: RowTableModel[str] = RowTableModel(TITLES)

    # WHEN
    header = model.headerData(1, orientation, role)

    # THEN
    assert header == title
