import importlib.util
import re
import sys
import tomllib
from pathlib import Path, PureWindowsPath

import pytest

from build_windows_installer import (
    DEFAULT_PANGO_PREFIX,
    DEPENDENCY_WALKER,
    ICON,
    INNO_SETUP_COMPILER,
    INNO_SETUP_DIRECTORY,
    INSTALLER_SCRIPT,
    LICENSE_INDEX_HEADER,
    PACKAGE_MANAGER,
    PANGO_PACKAGES,
    WEASYPRINT_LIBRARIES,
    build,
    bundle_pango,
    dependencies_in,
    distribution_directory,
    inno_setup_command,
    inno_setup_compiler,
    installer_name,
    main,
    nuitka_command,
    owners_in,
    pango_is_installed,
    pango_prefix,
    windows_version,
)
from lacis.application import APPLICATION_NAME, ORGANIZATION_NAME
from lacis.exports.pdf_report import BUNDLED_PANGO
from lacis.product import APPLICATION_ID, PRODUCT_DESCRIPTION, PRODUCT_NAME, REPOSITORY_URL
from lacis.storage.investigations import DATABASE_FILE_NAME
from lacis.storage.locations import INVESTIGATIONS_DIRECTORY_NAME

REPOSITORY = Path(__file__).resolve().parent.parent
WORKFLOW = REPOSITORY / ".github" / "workflows" / "windows-installer.yml"
COMPILER = Path("C:/Users/c4seus/AppData/Local/Programs/Inno Setup 7/ISCC.exe")
INNO_SETUP_DEFINE = re.compile(r"\{#(\w+)\}")
PREFIX = PureWindowsPath("C:/msys64/ucrt64")
LIBRARY_NAME = re.compile(r"'([\w.+-]+\.dll)'")
LOADED_SINCE_WEASYPRINT_63 = {"libharfbuzz-subset-0.dll"}
WALKER_OUTPUT = """\
	libpango-1.0-0.dll => C:\\msys64\\ucrt64\\bin\\libpango-1.0-0.dll (0x00007ffb1a2b0000)
		libglib-2.0-0.dll => C:\\msys64\\ucrt64\\bin\\libglib-2.0-0.dll (0x00007ffb19f10000)
		KERNEL32.dll => C:\\WINDOWS\\SYSTEM32\\KERNEL32.dll (0x00007ffb3c6f0000)
		api-ms-win-crt-heap-l1-1-0.dll => not found
	libfontconfig-1.dll => C:\\msys64\\ucrt64\\bin\\libfontconfig-1.dll (0x00007ffb19e80000)
		zlib1.dll => C:\\MSYS64\\UCRT64\\BIN\\zlib1.dll (0x00007ffb19e60000)
"""
OWNERS_OUTPUT = """\
/ucrt64/bin/libpango-1.0-0.dll is owned by mingw-w64-ucrt-x86_64-pango 1.56.3-1
/ucrt64/bin/libpangoft2-1.0-0.dll is owned by mingw-w64-ucrt-x86_64-pango 1.56.3-1
/ucrt64/bin/libglib-2.0-0.dll is owned by mingw-w64-ucrt-x86_64-glib2 2.84.1-1
/ucrt64/bin/zlib1.dll is owned by mingw-w64-ucrt-x86_64-zlib 1.3.1-1
"""


class RecordedCommands:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str]) -> None:
        self.commands.append(command)


class FakeMsys2:
    def __init__(self, prefix: Path) -> None:
        self.prefix = prefix
        self.commands: list[list[str]] = []
        library_directory = prefix / "bin"
        library_directory.mkdir(parents=True)

        for name in [*WEASYPRINT_LIBRARIES, "libglib-2.0-0.dll", "zlib1.dll", DEPENDENCY_WALKER]:
            (library_directory / name).write_bytes(name.encode())

        for package in ("pango", "glib2"):
            folder = prefix / "share" / "licenses" / package
            folder.mkdir(parents=True)
            (folder / "COPYING").write_text(f"license of {package}\n", encoding="utf-8")
        (prefix.parent / PACKAGE_MANAGER).parent.mkdir(parents=True)
        (prefix.parent / PACKAGE_MANAGER).write_bytes(b"")

    def __call__(self, command: list[str]) -> str:
        self.commands.append(command)

        if Path(command[0]).name == DEPENDENCY_WALKER:
            prefix = str(PureWindowsPath(self.prefix)).replace("\\", "\\\\")

            return re.sub(r"C:\\msys64\\ucrt64", prefix, WALKER_OUTPUT, flags=re.IGNORECASE)

        return OWNERS_OUTPUT


def refusing_reader(command: list[str]) -> str:
    raise AssertionError(command)


def no_bundle(distribution: Path) -> None:
    raise AssertionError(distribution)


def defines(command: list[str]) -> dict[str, str]:
    pairs = [argument[2:].partition("=") for argument in command if argument.startswith("/D")]

    return {name: value for name, _, value in pairs}


def workflow_value(name: str) -> str:
    found = re.search(rf"^ +{name}: (.+)$", WORKFLOW.read_text(encoding="utf-8"), re.MULTILINE)
    assert found is not None

    return found.group(1)


def installed_compiler(base: Path) -> Path:
    compiler = base / INNO_SETUP_DIRECTORY / INNO_SETUP_COMPILER
    compiler.parent.mkdir(parents=True)
    compiler.write_bytes(b"")

    return compiler


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("0.1.0", "0.1.0.0"),
        ("1.2", "1.2.0.0"),
        ("0.1.0rc1", "0.1.0.0"),
        ("1.2.0.post1", "1.2.0.0"),
        ("0.1.dev67+g1a2b3c4.d20261112", "0.1.0.0"),
        ("1.2.3.4.5", "1.2.3.4"),
    ],
)
def test_the_windows_version_keeps_the_four_numbers_of_the_release(
    version: str, expected: str
) -> None:
    # WHEN
    found = windows_version(version)

    # THEN
    assert found == expected


def test_the_installer_is_named_after_the_python_version() -> None:
    # WHEN
    name = installer_name("0.1.0rc1")

    # THEN
    assert name == "lacis-0.1.0rc1-windows-x64-setup"


def test_inno_setup_installed_for_the_current_user_comes_first(tmp_path: Path) -> None:
    # GIVEN
    for_the_user = installed_compiler(tmp_path / "local" / "Programs")
    installed_compiler(tmp_path / "program-files")
    environment = {
        "LOCALAPPDATA": str(tmp_path / "local"),
        "ProgramFiles": str(tmp_path / "program-files"),
    }

    # WHEN
    compiler = inno_setup_compiler(environment)

    # THEN
    assert compiler == for_the_user


def test_inno_setup_installed_for_all_users_is_found(tmp_path: Path) -> None:
    # GIVEN
    for_all_users = installed_compiler(tmp_path / "program-files-x86")
    environment = {
        "LOCALAPPDATA": str(tmp_path / "local"),
        "ProgramFiles": "",
        "ProgramFiles(x86)": str(tmp_path / "program-files-x86"),
    }

    # WHEN
    compiler = inno_setup_compiler(environment)

    # THEN
    assert compiler == for_all_users


def test_no_compiler_is_found_without_inno_setup_7(tmp_path: Path) -> None:
    # GIVEN
    (tmp_path / "Inno Setup 6").mkdir()
    (tmp_path / "Inno Setup 6" / INNO_SETUP_COMPILER).write_bytes(b"")

    # WHEN
    compiler = inno_setup_compiler({"ProgramFiles": str(tmp_path)})

    # THEN
    assert compiler is None


def test_no_compiler_is_found_without_any_program_folder() -> None:
    # WHEN
    compiler = inno_setup_compiler({})

    # THEN
    assert compiler is None


def test_nuitka_compiles_the_package_with_its_data_and_metadata() -> None:
    # WHEN
    command = nuitka_command(REPOSITORY, "0.1.0rc1")

    # THEN
    assert command[:3] == [sys.executable, "-m", "nuitka"]
    assert command[-1] == str(REPOSITORY / "src" / "lacis")

    for option in [
        "--mode=standalone",
        "--python-flag=-m",
        "--enable-plugin=pyside6",
        "--include-package-data=lacis",
        "--include-distribution-metadata=lacis",
        "--include-package=weasyprint",
        "--include-package-data=weasyprint",
        "--windows-console-mode=attach",
        "--lto=no",
        "--file-version=0.1.0.0",
        f"--product-name={PRODUCT_NAME}",
        "--output-filename=lacis",
        "--output-folder-name=lacis",
        f"--windows-icon-from-ico={REPOSITORY / ICON}",
    ]:
        assert option in command
    assert (REPOSITORY / ICON).is_file()
    assert not [option for option in command if option.startswith("--nofollow-import-to")]


def test_inno_setup_gets_the_product_from_lacis_and_the_compiled_folder() -> None:
    # WHEN
    command = inno_setup_command(COMPILER, REPOSITORY, "0.1.0rc1")

    # THEN
    assert command[0] == str(COMPILER)
    assert command[-1] == str(REPOSITORY / INSTALLER_SCRIPT)
    assert defines(command) == {
        "AppId": APPLICATION_ID,
        "AppName": PRODUCT_NAME,
        "AppDescription": PRODUCT_DESCRIPTION,
        "AppPublisher": "c4seus",
        "AppUrl": REPOSITORY_URL,
        "AppVersion": "0.1.0rc1",
        "AppExecutable": "lacis.exe",
        "WindowsVersion": "0.1.0.0",
        "SourceDirectory": str(REPOSITORY / "build" / "windows" / "lacis.dist"),
    }
    assert f"/O{REPOSITORY / 'dist'}" in command
    assert "/Flacis-0.1.0rc1-windows-x64-setup" in command


def test_every_value_that_the_installer_script_uses_is_defined() -> None:
    # GIVEN
    script = (REPOSITORY / INSTALLER_SCRIPT).read_text(encoding="utf-8")

    # WHEN
    used = set(INNO_SETUP_DEFINE.findall(script))

    # THEN
    assert used == set(defines(inno_setup_command(COMPILER, REPOSITORY, "0.1.0")))


def test_the_installer_installs_for_the_current_user_and_speaks_french() -> None:
    # WHEN
    script = (REPOSITORY / INSTALLER_SCRIPT).read_text(encoding="utf-8")

    # THEN
    assert "PrivilegesRequired=lowest\n" in script
    assert 'MessagesFile: "compiler:Languages\\French.isl"' in script


def test_the_installer_script_keeps_the_data_of_the_user() -> None:
    # WHEN
    script = (REPOSITORY / INSTALLER_SCRIPT).read_text(encoding="utf-8")

    # THEN
    assert "[UninstallDelete]" not in script
    assert "{localappdata}" not in script.lower()


def test_the_build_compiles_adds_the_libraries_then_wraps_the_compiled_folder(
    tmp_path: Path,
) -> None:
    # GIVEN
    recorded = RecordedCommands()

    def bundle(distribution: Path) -> None:
        recorded.commands.append(["bundle", str(distribution)])

    # WHEN
    installer = build(tmp_path, "0.1.0", COMPILER, recorded, bundle)

    # THEN
    assert installer == tmp_path / "dist" / "lacis-0.1.0-windows-x64-setup.exe"
    assert recorded.commands == [
        nuitka_command(tmp_path, "0.1.0"),
        ["bundle", str(distribution_directory(tmp_path))],
        inno_setup_command(COMPILER, tmp_path, "0.1.0"),
    ]
    assert distribution_directory(tmp_path) == tmp_path / "build" / "windows" / "lacis.dist"


@pytest.mark.parametrize("version", ["v0.1.0", "0.1.0"])
def test_the_command_builds_the_installer_with_or_without_the_v(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str
) -> None:
    # GIVEN
    installed_compiler(tmp_path / "Programs")
    msys2 = FakeMsys2(tmp_path / "msys64" / "ucrt64")
    environment = {"LOCALAPPDATA": str(tmp_path), "LACIS_PANGO_PREFIX": str(msys2.prefix)}
    distribution_directory(tmp_path).mkdir(parents=True)
    recorded = RecordedCommands()

    # WHEN
    status = main(tmp_path, [version], environment, recorded, msys2)

    # THEN
    assert status == 0
    assert capsys.readouterr().out == "dist/lacis-0.1.0-windows-x64-setup.exe: lacis 0.1.0\n"
    assert len(recorded.commands) == 2
    assert (distribution_directory(tmp_path) / BUNDLED_PANGO).is_file()


def test_the_command_stops_before_compiling_without_a_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    recorded = RecordedCommands()

    # WHEN
    status = main(tmp_path, [], {}, recorded, refusing_reader)

    # THEN
    assert status == 2
    assert capsys.readouterr().out.startswith("usage:")
    assert recorded.commands == []


def test_the_command_stops_before_compiling_without_the_version_of_lacis(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    recorded = RecordedCommands()

    # WHEN
    status = main(tmp_path, [""], {}, recorded, refusing_reader)

    # THEN
    assert status == 2
    assert "pip install -e .[windows-installer]" in capsys.readouterr().out
    assert recorded.commands == []


def test_the_command_stops_before_compiling_without_inno_setup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    recorded = RecordedCommands()

    # WHEN
    status = main(tmp_path, ["0.1.0"], {"LOCALAPPDATA": str(tmp_path)}, recorded, refusing_reader)

    # THEN
    assert status == 2
    assert capsys.readouterr().out.startswith("Inno Setup 7 is missing")
    assert recorded.commands == []


def test_the_command_stops_before_compiling_without_pango(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    recorded = RecordedCommands()
    installed_compiler(tmp_path / "Programs")
    environment = {
        "LOCALAPPDATA": str(tmp_path),
        "LACIS_PANGO_PREFIX": str(tmp_path / "msys64" / "ucrt64"),
    }

    # WHEN
    status = main(tmp_path, ["0.1.0"], environment, recorded, refusing_reader)

    # THEN
    assert status == 2
    hint = capsys.readouterr().out
    assert hint.startswith("Pango is missing")
    assert all(package in hint for package in PANGO_PACKAGES)
    assert recorded.commands == []


def test_the_windows_build_uses_the_inno_setup_version_that_the_script_looks_for() -> None:
    # GIVEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # WHEN
    pinned = re.search(r'INNO_SETUP_VERSION: "(\d+)\.\d+\.\d+"', workflow)

    # THEN
    assert pinned is not None
    assert Path(f"Inno Setup {pinned.group(1)}") == INNO_SETUP_DIRECTORY
    assert re.search(r"INNO_SETUP_SHA256: [0-9a-f]{64}\n", workflow)


def test_the_windows_build_installs_lacis_with_its_windows_extra() -> None:
    # WHEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # THEN
    assert '-e ".[windows-installer]"' in workflow


def test_nuitka_is_pinned_so_that_its_upgrades_go_through_their_own_pull_request() -> None:
    # GIVEN
    project = tomllib.loads((REPOSITORY / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = project["project"]["optional-dependencies"]["windows-installer"]

    # WHEN
    [nuitka] = [requirement for requirement in requirements if requirement.startswith("nuitka")]

    # THEN
    assert re.fullmatch(r"nuitka==\d+(\.\d+)+", nuitka)


def test_the_compilation_cache_is_named_after_the_versions_of_python_and_nuitka() -> None:
    # WHEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # THEN
    assert '"prefix=nuitka-$env:RUNNER_OS-python-$python-nuitka-$nuitka-"' in workflow
    assert "key: ${{ steps.compilation-cache.outputs.prefix }}${{ github.sha }}\n" in workflow
    assert "restore-keys: ${{ steps.compilation-cache.outputs.prefix }}\n" in workflow


def test_the_windows_checks_follow_the_names_that_lacis_uses() -> None:
    # WHEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # THEN
    assert workflow_value("INSTALLATION_DIRECTORY") == f"Programs\\{PRODUCT_NAME}"
    assert workflow_value("DATA_DIRECTORY") == f"{ORGANIZATION_NAME}\\{APPLICATION_NAME}"
    assert workflow_value("INVESTIGATIONS_DIRECTORY") == INVESTIGATIONS_DIRECTORY_NAME
    assert workflow_value("SHORTCUT").endswith(f"\\{PRODUCT_NAME}.lnk")
    assert workflow_value("UNINSTALL_KEY").endswith(f"\\{APPLICATION_ID}_is1")
    assert f'"{DATABASE_FILE_NAME}"' in workflow
    assert '"lacis.exe"' in workflow


def test_the_libraries_come_from_msys2_by_default() -> None:
    # WHEN
    prefix = pango_prefix({})

    # THEN
    assert prefix == DEFAULT_PANGO_PREFIX == Path("C:/msys64/ucrt64")


def test_the_libraries_come_from_another_prefix_when_one_is_given(tmp_path: Path) -> None:
    # WHEN
    prefix = pango_prefix({"LACIS_PANGO_PREFIX": str(tmp_path)})

    # THEN
    assert prefix == tmp_path


def test_pango_is_not_installed_in_an_empty_prefix(tmp_path: Path) -> None:
    # WHEN
    installed = pango_is_installed(tmp_path / "msys64" / "ucrt64")

    # THEN
    assert not installed


def test_pango_is_installed_with_its_dependency_walker_and_package_manager(
    tmp_path: Path,
) -> None:
    # GIVEN
    msys2 = FakeMsys2(tmp_path / "msys64" / "ucrt64")

    # WHEN
    installed = pango_is_installed(msys2.prefix)

    # THEN
    assert installed


def test_pango_is_not_installed_without_its_dependency_walker(tmp_path: Path) -> None:
    # GIVEN
    msys2 = FakeMsys2(tmp_path / "msys64" / "ucrt64")
    (msys2.prefix / "bin" / DEPENDENCY_WALKER).unlink()

    # WHEN
    installed = pango_is_installed(msys2.prefix)

    # THEN
    assert not installed


def test_the_bundle_holds_the_libraries_that_weasyprint_loads() -> None:
    # GIVEN
    specification = importlib.util.find_spec("weasyprint")
    assert specification is not None
    assert specification.origin is not None
    loader = (Path(specification.origin).parent / "text" / "ffi.py").read_text(encoding="utf-8")

    # WHEN
    loaded = set(LIBRARY_NAME.findall(loader))

    # THEN
    assert BUNDLED_PANGO in WEASYPRINT_LIBRARIES
    assert set(WEASYPRINT_LIBRARIES) - LOADED_SINCE_WEASYPRINT_63 <= loaded


def test_only_the_dependencies_found_in_msys2_are_bundled() -> None:
    # WHEN
    bundled = dependencies_in(WALKER_OUTPUT, Path(PREFIX / "bin"))

    # THEN
    assert bundled == [
        "libfontconfig-1.dll",
        "libglib-2.0-0.dll",
        "libpango-1.0-0.dll",
        "zlib1.dll",
    ]


def test_each_library_is_traced_to_its_package_and_version() -> None:
    # WHEN
    owners = owners_in(OWNERS_OUTPUT)

    # THEN
    assert owners == {
        "mingw-w64-ucrt-x86_64-pango": (
            "1.56.3-1",
            ["libpango-1.0-0.dll", "libpangoft2-1.0-0.dll"],
        ),
        "mingw-w64-ucrt-x86_64-glib2": ("2.84.1-1", ["libglib-2.0-0.dll"]),
        "mingw-w64-ucrt-x86_64-zlib": ("1.3.1-1", ["zlib1.dll"]),
    }


def test_the_bundle_copies_the_libraries_and_their_licenses(tmp_path: Path) -> None:
    # GIVEN
    msys2 = FakeMsys2(tmp_path / "msys64" / "ucrt64")
    distribution = tmp_path / "lacis.dist"
    distribution.mkdir()

    # WHEN
    libraries = bundle_pango(distribution, msys2.prefix, msys2)

    # THEN
    assert libraries == sorted(
        {*WEASYPRINT_LIBRARIES, "libglib-2.0-0.dll", "zlib1.dll"}, key=str.casefold
    )

    for name in libraries:
        assert (distribution / name).read_bytes() == name.encode()
    walker, package_manager = msys2.commands
    assert walker[:2] == [str(msys2.prefix / "bin" / DEPENDENCY_WALKER), "-R"]
    assert walker[2:] == [str(msys2.prefix / "bin" / name) for name in WEASYPRINT_LIBRARIES]
    assert package_manager[:2] == [str(tmp_path / "msys64" / PACKAGE_MANAGER), "-Qo"]
    assert package_manager[2:] == [f"/ucrt64/bin/{name}" for name in libraries]
    licenses = distribution / "licenses"
    assert (licenses / "mingw-w64-ucrt-x86_64-pango" / "COPYING").read_text(
        encoding="utf-8"
    ) == "license of pango\n"
    assert (licenses / "mingw-w64-ucrt-x86_64-glib2" / "COPYING").is_file()
    assert not (licenses / "mingw-w64-ucrt-x86_64-zlib").exists()
    index = (licenses / "README.txt").read_text(encoding="utf-8")
    assert index.startswith(LICENSE_INDEX_HEADER)
    assert "mingw-w64-ucrt-x86_64-glib2 2.84.1-1: libglib-2.0-0.dll\n" in index
    assert "mingw-w64-ucrt-x86_64-zlib 1.3.1-1: zlib1.dll\n" in index


def test_the_windows_build_takes_pango_from_msys2() -> None:
    # WHEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # THEN
    assert "uses: msys2/setup-msys2@v2" in workflow
    assert all(f"            {package}\n" in workflow for package in PANGO_PACKAGES)
    assert "LACIS_PANGO_PREFIX: ${{ steps.msys2.outputs.msys2-location }}\\ucrt64" in workflow


def test_the_installed_lacis_writes_a_pdf_report() -> None:
    # WHEN
    workflow = WORKFLOW.read_text(encoding="utf-8")

    # THEN
    assert 'ArgumentList = "--check-pdf", $report' in workflow
    assert 'if ($header -ne "%PDF-")' in workflow
