from pathlib import Path

import pytest

from check_french_typography import corrected, findings_in, main

NO_BREAK = "\\u00a0"


def module(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / "src" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(source, encoding="utf-8")

    return path


@pytest.mark.parametrize(
    "text",
    [
        "Rapport d'enquête : ",
        "Qui se cache ?",
        "Attention !",
        "liquidée ; reprise",
        "« ACME",
        "ACME »",
        "**Question :** texte",
    ],
)
def test_a_normal_space_around_french_punctuation_is_found(text: str) -> None:
    # WHEN
    findings = list(findings_in(f'label = "{text}"\n'))

    # THEN
    assert findings == [(1, f'label = "{text}"')]


@pytest.mark.parametrize(
    "source",
    [
        f'label = "Rapport d{NO_BREAK}: «{NO_BREAK}ACME{NO_BREAK}»{NO_BREAK}?"\n',
        'query = "SELECT ?, name FROM entity WHERE id = ?"\n',
        'link = "https://example.org/a?b=1"\n',
        'pattern = r"word :"\n',
        "value = items[start :]\n",
        'label = "Total: 3"\n',
    ],
)
def test_code_and_correct_french_texts_are_not_found(source: str) -> None:
    # WHEN
    findings = list(findings_in(source))

    # THEN
    assert findings == []


def test_the_piece_of_an_f_string_after_a_field_is_checked() -> None:
    # GIVEN
    source = 'label = f"{name} : suite"\n'

    # WHEN
    findings = list(findings_in(source))

    # THEN
    assert findings == [(1, 'label = f"{name} : suite"')]


def test_a_finding_in_a_text_on_several_lines_names_its_own_line() -> None:
    # GIVEN
    source = 'label = """\nPremière ligne\nSeconde : ligne ; fin\n"""\n'

    # WHEN
    findings = list(findings_in(source))

    # THEN
    assert findings == [(3, "Seconde : ligne ; fin")]


def test_correcting_puts_the_no_break_escape_around_the_punctuation() -> None:
    # GIVEN
    source = 'label = f"« {name} » : prêt ?"\n'
    expected = f'label = f"«{NO_BREAK}{{name}}{NO_BREAK}»{NO_BREAK}: prêt{NO_BREAK}?"\n'

    # WHEN
    correction = corrected(source)

    # THEN
    assert correction == expected


def test_correcting_leaves_code_unchanged() -> None:
    # GIVEN
    source = 'query = "SELECT ?, name FROM entity"\nvalue = items[start :]\n'

    # WHEN
    correction = corrected(source)

    # THEN
    assert correction == source


def test_main_fails_and_names_the_file_and_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    module(tmp_path, "module.py", 'first = "ok"\nlabel = "Prêt ?"\n')

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 1
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == f'{Path("src", "module.py")}:2: label = "Prêt ?"'
    assert printed[1].startswith("1 text(s) with a normal space around French punctuation.")


def test_main_passes_on_correct_texts(tmp_path: Path) -> None:
    # GIVEN
    module(tmp_path, "module.py", f'label = "Prêt{NO_BREAK}?"\n')

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0


def test_imitations_of_outside_services_are_not_checked(tmp_path: Path) -> None:
    # GIVEN
    module(tmp_path, "fake_api.py", 'reply = "Erreur : service indisponible"\n')

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0


def test_fix_rewrites_the_files_in_place(tmp_path: Path) -> None:
    # GIVEN
    path = module(tmp_path, "module.py", 'label = "Prêt ?"\n')

    # WHEN
    status = main(tmp_path, ["--fix"])

    # THEN
    assert status == 0
    assert path.read_text(encoding="utf-8") == f'label = "Prêt{NO_BREAK}?"\n'


def test_the_check_passes_once_the_files_are_fixed(tmp_path: Path) -> None:
    # GIVEN
    module(tmp_path, "module.py", 'label = "Prêt ?"\n')
    main(tmp_path, ["--fix"])

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0
