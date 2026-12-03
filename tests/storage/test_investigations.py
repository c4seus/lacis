import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lacis.storage.entities import CollectedEntity, mandate_link
from lacis.storage.errors import (
    InvalidInvestigationNameError,
    InvalidInvestigationQuestionError,
    InvestigationAlreadyExistsError,
    InvestigationNotFoundError,
    InvestigationNotTrashedError,
)
from lacis.storage.graph_store import GraphStore
from lacis.storage.investigations import (
    DATABASE_FILE_NAME,
    MAXIMUM_QUESTION_LENGTH,
    UNREADABLE_DATABASE_MESSAGE,
    InvestigationLibrary,
    InvestigationSummary,
    connect,
    question_problem,
    storage_problem_message,
)
from lacis.storage.names import INVALID_CHARACTERS_MESSAGE
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore
from sample_investigation import QUESTION


@pytest.fixture
def library(tmp_path: Path) -> InvestigationLibrary:
    return InvestigationLibrary(tmp_path / "investigations")


def test_creating_an_investigation_creates_its_folder_and_database(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    investigation = library.create("faux-plombiers-31", QUESTION)

    # THEN
    assert investigation.name == "faux-plombiers-31"
    assert investigation.directory == library.root / "faux-plombiers-31"
    assert investigation.database_path == investigation.directory / DATABASE_FILE_NAME
    assert investigation.database_path.is_file()


def test_the_question_and_creation_date_are_stored_in_the_database(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    investigation = library.create("faux-plombiers-31", QUESTION)
    connection = sqlite3.connect(investigation.database_path)

    # WHEN
    try:
        stored = connection.execute("SELECT question, created_at FROM investigation").fetchall()
    finally:
        connection.close()

    # THEN
    assert stored == [(QUESTION, investigation.created_at.isoformat())]
    assert investigation.created_at.tzinfo == UTC
    assert abs((datetime.now(UTC) - investigation.created_at).total_seconds()) < 60


def test_the_question_is_cleaned_of_extra_spaces(library: InvestigationLibrary) -> None:
    # WHEN
    investigation = library.create("faux-plombiers-31", "  Qui   se cache\n derrière ?  ")

    # THEN
    assert investigation.question == "Qui se cache derrière ?"


def test_the_question_may_be_left_empty(library: InvestigationLibrary) -> None:
    # WHEN
    investigation = library.create("vide", "")

    # THEN
    assert investigation.question == ""


def test_a_too_long_question_is_refused(library: InvestigationLibrary) -> None:
    # WHEN
    with pytest.raises(InvalidInvestigationQuestionError, match="500 caractères"):
        library.create("bavard", "x" * (MAXIMUM_QUESTION_LENGTH + 1))

    # THEN
    assert not (library.root / "bavard").exists()


def test_an_invalid_name_creates_nothing(library: InvestigationLibrary) -> None:
    # WHEN
    with pytest.raises(InvalidInvestigationNameError):
        library.create("Faux Plombiers", QUESTION)

    # THEN
    assert not library.root.exists() or not any(library.root.iterdir())


def test_two_investigations_cannot_share_a_name(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    with pytest.raises(InvestigationAlreadyExistsError) as refusal:
        library.create("faux-plombiers-31", "Une autre question")

    # THEN
    assert str(refusal.value) == "Une enquête nommée «\u00a0faux-plombiers-31\u00a0» existe déjà."


def test_an_empty_library_lists_nothing(library: InvestigationLibrary) -> None:
    # WHEN
    names = library.names()

    # THEN
    assert names == []


def test_investigations_are_listed_by_name(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("zeta", "")
    library.create("alpha", "")

    # WHEN
    (library.root / "not-an-investigation").mkdir()

    # THEN
    assert library.names() == ["alpha", "zeta"]


def test_opening_an_investigation_gives_its_details_and_database(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    created = library.create("faux-plombiers-31", QUESTION)

    # WHEN
    with library.open("faux-plombiers-31") as opened:
        investigation = opened.investigation
        count = opened.connection.execute("SELECT COUNT(*) FROM investigation").fetchone()

    # THEN
    assert investigation == created
    assert count == (1,)


def disk_settings(connection: sqlite3.Connection) -> tuple[int, str]:
    synchronous: int = connection.execute("PRAGMA synchronous").fetchone()[0]
    journal_mode: str = connection.execute("PRAGMA journal_mode").fetchone()[0]

    return synchronous, journal_mode


def test_lacis_writes_each_change_of_an_investigation_safely_to_the_disk(tmp_path: Path) -> None:
    # WHEN
    connection = connect(tmp_path / DATABASE_FILE_NAME)

    # THEN
    try:
        assert disk_settings(connection) == (2, "delete")
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)
    finally:
        connection.close()


def test_the_tests_skip_the_disk_flushes_to_run_faster(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    with library.open("faux-plombiers-31") as opened:
        settings = disk_settings(opened.connection)
        foreign_keys = opened.connection.execute("PRAGMA foreign_keys").fetchone()

    # THEN
    assert settings == (0, "memory")
    assert foreign_keys == (1,)


def test_closing_an_investigation_closes_its_database(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)
    opened = library.open("faux-plombiers-31")

    # WHEN
    opened.close()

    # THEN
    with pytest.raises(sqlite3.ProgrammingError) as refusal:
        opened.connection.execute("SELECT 1")
    assert str(refusal.value) == "Cannot operate on a closed database."


def test_opening_an_unreadable_investigation_closes_its_database(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    investigation = library.create("abimee", "")
    connection = sqlite3.connect(investigation.database_path)
    connection.execute("DROP TABLE investigation")
    connection.commit()
    connection.close()

    # WHEN
    with pytest.raises(sqlite3.OperationalError) as failure:
        library.open("abimee")

    # THEN
    assert str(failure.value) == "no such table: investigation"


def test_opening_a_missing_investigation_is_refused(library: InvestigationLibrary) -> None:
    # WHEN
    with pytest.raises(InvestigationNotFoundError) as refusal:
        library.open("absente")

    # THEN
    assert str(refusal.value) == "L'enquête «\u00a0absente\u00a0» est introuvable."


def test_renaming_moves_the_investigation_to_its_new_name(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers", QUESTION)

    # WHEN
    library.rename("faux-plombiers", "faux-plombiers-31")

    # THEN
    assert library.names() == ["faux-plombiers-31"]

    with library.open("faux-plombiers-31") as opened:
        assert opened.investigation.question == QUESTION


def test_renaming_to_an_invalid_name_is_refused(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("alpha", "")

    # WHEN
    with pytest.raises(InvalidInvestigationNameError) as refusal:
        library.rename("alpha", "Alpha")

    # THEN
    assert str(refusal.value) == INVALID_CHARACTERS_MESSAGE
    assert library.names() == ["alpha"]


def test_renaming_to_the_name_of_another_investigation_is_refused(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    library.create("alpha", "")
    library.create("beta", "")

    # WHEN
    with pytest.raises(InvestigationAlreadyExistsError) as refusal:
        library.rename("alpha", "beta")

    # THEN
    assert refusal.value.name == "beta"
    assert library.names() == ["alpha", "beta"]


def test_renaming_a_missing_investigation_is_refused(library: InvestigationLibrary) -> None:
    # WHEN
    with pytest.raises(InvestigationNotFoundError) as refusal:
        library.rename("gamma", "delta")

    # THEN
    assert refusal.value.name == "gamma"
    assert library.names() == []


def test_deleting_moves_the_investigation_to_the_trash(tmp_path: Path) -> None:
    # GIVEN
    trashed: list[Path] = []

    def move_to_trash(path: Path) -> bool:
        trashed.append(path)

        return True

    library = InvestigationLibrary(tmp_path / "investigations", move_to_trash)
    investigation = library.create("faux-plombiers-31", QUESTION)

    # WHEN
    library.delete("faux-plombiers-31")

    # THEN
    assert trashed == [investigation.directory]


def test_a_failure_of_the_trash_is_reported(tmp_path: Path) -> None:
    # GIVEN
    library = InvestigationLibrary(tmp_path / "investigations", lambda path: False)
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    with pytest.raises(InvestigationNotTrashedError, match="dans la corbeille"):
        library.delete("faux-plombiers-31")

    # THEN
    assert library.names() == ["faux-plombiers-31"]


def test_deleting_a_missing_investigation_is_refused(library: InvestigationLibrary) -> None:
    # WHEN
    with pytest.raises(InvestigationNotFoundError) as refusal:
        library.delete("absente")

    # THEN
    assert refusal.value.name == "absente"


@pytest.mark.skipif(sys.platform != "linux", reason="checks the freedesktop trash of Linux")
def test_the_default_trash_is_the_trash_of_the_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    user_data_directory = tmp_path / "xdg"
    user_data_directory.mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(user_data_directory))
    library = InvestigationLibrary(tmp_path / "investigations")
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    library.delete("faux-plombiers-31")

    # THEN
    assert library.names() == []
    trash_files = user_data_directory / "Trash" / "files"
    assert (trash_files / "faux-plombiers-31" / DATABASE_FILE_NAME).is_file()


def touch(library: InvestigationLibrary, name: str, modified_at: datetime) -> None:
    database_path = library.directory_of(name) / DATABASE_FILE_NAME
    os.utime(database_path, (modified_at.timestamp(), modified_at.timestamp()))


def test_a_summary_gives_the_question_counts_and_last_change(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)

    with library.open("faux-plombiers-31") as investigation:
        response = ResponseStore(investigation.connection).save(
            CollectedResponse(
                ResponseSource.COMPANY_REGISTER,
                "https://recherche-entreprises.api.gouv.fr/search",
                b"{}",
                datetime(2026, 11, 2, tzinfo=UTC),
            )
        )
        graph_store = GraphStore(investigation.connection)
        graph_store.save_entity(CollectedEntity("company:111111111", "ACME PLOMBERIE"), response)
        graph_store.save_entity(CollectedEntity("company:333333333", "HOLDING DUPONT"), response)
        graph_store.save_link(
            mandate_link("company:333333333", "company:111111111", "Président"), response
        )
    modified_at = datetime(2026, 11, 2, 9, 30, tzinfo=UTC)

    # WHEN
    touch(library, "faux-plombiers-31", modified_at)

    # THEN
    assert library.summary("faux-plombiers-31") == InvestigationSummary(
        "faux-plombiers-31", QUESTION, 2, 1, modified_at
    )


def test_summaries_list_the_most_recently_changed_investigation_first(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    for name, day in (("fournisseur-acme", 28), ("serie-montpellier", 1), ("ancienne", 1)):
        library.create(name, "")
        month = 10 if day == 28 else 11
        touch(library, name, datetime(2026, month, day, tzinfo=UTC))

    # THEN
    assert [summary.name for summary in library.summaries()] == [
        "ancienne",
        "serie-montpellier",
        "fournisseur-acme",
    ]


def test_an_empty_library_has_no_summary(library: InvestigationLibrary) -> None:
    # WHEN
    summaries = library.summaries()

    # THEN
    assert summaries == []


def test_an_investigation_of_a_newer_version_is_summarised_with_its_problem(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    investigation = library.create("future", QUESTION)
    connection = sqlite3.connect(investigation.database_path)
    connection.execute("PRAGMA user_version = 999")
    connection.close()

    # WHEN
    summary = library.summary("future")

    # THEN
    assert summary.problem.startswith("L'enquête «\u00a0future\u00a0» a été enregistrée")
    assert (summary.question, summary.entity_count, summary.link_count) == ("", 0, 0)


def test_an_unreadable_database_is_summarised_with_its_problem(
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    investigation = library.create("abimee", QUESTION)

    # WHEN
    investigation.database_path.write_bytes(b"pas une base SQLite")

    # THEN
    assert library.summary("abimee").problem == (
        "La base de données de cette enquête est illisible."
    )


def test_a_free_and_valid_name_has_no_problem(library: InvestigationLibrary) -> None:
    # WHEN
    problem = library.name_problem("faux-plombiers-31")

    # THEN
    assert problem == ""


def test_a_name_problem_explains_what_is_wrong(library: InvestigationLibrary) -> None:
    # WHEN
    library.create("faux-plombiers-31", QUESTION)

    # THEN
    assert library.name_problem("") == "Le nom de l'enquête est obligatoire."
    assert library.name_problem("Faux Plombiers").startswith(
        "Le nom de l'enquête ne peut contenir que"
    )
    assert library.name_problem("faux-plombiers-31") == (
        "Une enquête nommée «\u00a0faux-plombiers-31\u00a0» existe déjà."
    )


def test_the_current_name_of_an_investigation_has_no_problem(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    library.create("faux-plombiers-31", QUESTION)

    # THEN
    assert library.name_problem("faux-plombiers-31", "faux-plombiers-31") == ""
    assert library.name_problem("", "faux-plombiers-31") == "Le nom de l'enquête est obligatoire."


@pytest.mark.parametrize(
    ("question", "problem"),
    [
        (QUESTION, ""),
        ("", ""),
        (
            "?" * (MAXIMUM_QUESTION_LENGTH + 1),
            f"La question de départ ne doit pas dépasser {MAXIMUM_QUESTION_LENGTH} caractères.",
        ),
    ],
    ids=["usual question", "empty question", "too long question"],
)
def test_a_question_problem_explains_what_is_wrong(question: str, problem: str) -> None:
    # WHEN
    found = question_problem(question)

    # THEN
    assert found == problem


def test_changing_the_question_stores_it_cleaned(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    library.change_question("faux-plombiers-31", "  Qui gère   ces sociétés ?  ")

    # THEN
    with library.open("faux-plombiers-31") as opened:
        assert opened.investigation.question == "Qui gère ces sociétés ?"


def test_a_too_long_new_question_changes_nothing(library: InvestigationLibrary) -> None:
    # GIVEN
    library.create("faux-plombiers-31", QUESTION)

    # WHEN
    with pytest.raises(InvalidInvestigationQuestionError):
        library.change_question("faux-plombiers-31", "?" * (MAXIMUM_QUESTION_LENGTH + 1))

    # THEN
    with library.open("faux-plombiers-31") as opened:
        assert opened.investigation.question == QUESTION


def test_changing_the_question_of_a_missing_investigation_is_refused(
    library: InvestigationLibrary,
) -> None:
    # WHEN
    with pytest.raises(InvestigationNotFoundError) as refusal:
        library.change_question("absente", QUESTION)

    # THEN
    assert refusal.value.name == "absente"


def test_a_storage_problem_is_told_with_its_own_message() -> None:
    # GIVEN
    missing = InvestigationNotFoundError("faux-plombiers-31")

    # WHEN
    message = storage_problem_message(missing)

    # THEN
    assert message == str(missing)


def test_a_database_problem_is_told_as_an_unreadable_base() -> None:
    # WHEN
    message = storage_problem_message(sqlite3.DatabaseError("file is not a database"))

    # THEN
    assert message == UNREADABLE_DATABASE_MESSAGE
