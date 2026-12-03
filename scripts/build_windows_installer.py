import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path, PureWindowsPath

from lacis.product import APPLICATION_ID, PRODUCT_DESCRIPTION, PRODUCT_NAME, REPOSITORY_URL
from package_versions import is_valid_version

PUBLISHER = "c4seus"
COPYRIGHT = f"Copyright (C) {PUBLISHER}, GPL-3.0-or-later"
EXECUTABLE_NAME = "lacis"
PACKAGE_DIRECTORY = Path("src/lacis")
BUILD_DIRECTORY = Path("build/windows")
OUTPUT_DIRECTORY = Path("dist")
INSTALLER_SCRIPT = Path("packaging/windows/lacis.iss")
ICON = Path("packaging/windows/lacis.ico")
INNO_SETUP_DIRECTORY = Path("Inno Setup 7")
INNO_SETUP_COMPILER = "ISCC.exe"
INSTALLATION_ROOTS = (
    ("LOCALAPPDATA", "Programs"),
    ("ProgramFiles", ""),
    ("ProgramFiles(x86)", ""),
)
WINDOWS_VERSION_PARTS = 4
USAGE = "usage: python scripts/build_windows_installer.py VERSION"
INVALID_VERSION_HINT = (
    'the version comes from `python -c "import lacis; print(lacis.__version__)"`, once '
    "Lacis is installed with `pip install -e .[windows-installer]`"
)
MISSING_COMPILER_HINT = (
    "Inno Setup 7 is missing: install it from https://jrsoftware.org/isdl.php, for the "
    "current user or for all users, then run this command again"
)
PANGO_PREFIX_VARIABLE = "LACIS_PANGO_PREFIX"
DEFAULT_PANGO_PREFIX = Path("C:/msys64/ucrt64")
PANGO_PACKAGES = ("mingw-w64-ucrt-x86_64-pango", "mingw-w64-ucrt-x86_64-ntldd")
MISSING_PANGO_HINT = (
    "Pango is missing: install MSYS2 from https://www.msys2.org/, run "
    f"`pacman -S {' '.join(PANGO_PACKAGES)}` in its shell, then run this command again; "
    f"set {PANGO_PREFIX_VARIABLE} if MSYS2 is not in C:\\msys64"
)
WEASYPRINT_LIBRARIES = (
    "libgobject-2.0-0.dll",
    "libpango-1.0-0.dll",
    "libharfbuzz-0.dll",
    "libharfbuzz-subset-0.dll",
    "libfontconfig-1.dll",
    "libpangoft2-1.0-0.dll",
)
DEPENDENCY_WALKER = "ntldd.exe"
PACKAGE_MANAGER = Path("usr/bin/pacman.exe")
LICENSE_DIRECTORY = "licenses"
LICENSE_INDEX = "README.txt"
LICENSE_INDEX_HEADER = (
    "Lacis ships the libraries below to write the PDF report. They come from the MSYS2 "
    "packages named with their version; their sources are published at "
    "https://packages.msys2.org/. Each folder next to this file holds the license of one "
    "package."
)
DEPENDENCY_LINE = re.compile(r"^\s*(?P<name>\S+) => (?P<path>.+?) \(0x[0-9a-fA-F]+\)\s*$")
PACKAGE_PREFIX = re.compile(r"^mingw-w64-(?:[a-z]+-)?x86_64-")
OWNER_LINE = re.compile(r"^(?P<path>\S+) is owned by (?P<package>\S+) (?P<version>\S+)$")

type CommandRunner = Callable[[list[str]], None]
type OutputReader = Callable[[list[str]], str]
type LibraryBundler = Callable[[Path], None]


def windows_version(version: str) -> str:
    release = re.split(r"[^\d.]", version, maxsplit=1)[0].rstrip(".")
    numbers = release.split(".")[:WINDOWS_VERSION_PARTS]

    return ".".join(numbers + ["0"] * (WINDOWS_VERSION_PARTS - len(numbers)))


def installer_name(version: str) -> str:
    return f"lacis-{version}-windows-x64-setup"


def distribution_directory(root: Path) -> Path:
    return root / BUILD_DIRECTORY / f"{EXECUTABLE_NAME}.dist"


def inno_setup_compiler(environment: Mapping[str, str]) -> Path | None:
    for variable, subdirectory in INSTALLATION_ROOTS:
        base = environment.get(variable)

        if not base:
            continue
        candidate = Path(base) / subdirectory / INNO_SETUP_DIRECTORY / INNO_SETUP_COMPILER

        if candidate.is_file():
            return candidate

    return None


def nuitka_command(root: Path, version: str) -> list[str]:
    file_version = windows_version(version)

    return [
        sys.executable,
        "-m",
        "nuitka",
        "--mode=standalone",
        "--python-flag=-m",
        "--enable-plugin=pyside6",
        "--include-package-data=lacis",
        "--include-distribution-metadata=lacis",
        "--include-package=weasyprint",
        "--include-package-data=weasyprint",
        "--windows-console-mode=attach",
        "--lto=no",
        f"--windows-icon-from-ico={root / ICON}",
        f"--company-name={PUBLISHER}",
        f"--product-name={PRODUCT_NAME}",
        f"--file-description={PRODUCT_NAME}",
        f"--file-version={file_version}",
        f"--product-version={file_version}",
        f"--copyright={COPYRIGHT}",
        f"--output-filename={EXECUTABLE_NAME}",
        f"--output-folder-name={EXECUTABLE_NAME}",
        f"--output-dir={root / BUILD_DIRECTORY}",
        "--assume-yes-for-downloads",
        str(root / PACKAGE_DIRECTORY),
    ]


def inno_setup_command(compiler: Path, root: Path, version: str) -> list[str]:
    return [
        str(compiler),
        f"/DAppId={APPLICATION_ID}",
        f"/DAppName={PRODUCT_NAME}",
        f"/DAppDescription={PRODUCT_DESCRIPTION}",
        f"/DAppPublisher={PUBLISHER}",
        f"/DAppUrl={REPOSITORY_URL}",
        f"/DAppVersion={version}",
        f"/DAppExecutable={EXECUTABLE_NAME}.exe",
        f"/DWindowsVersion={windows_version(version)}",
        f"/DSourceDirectory={distribution_directory(root)}",
        f"/O{root / OUTPUT_DIRECTORY}",
        f"/F{installer_name(version)}",
        str(root / INSTALLER_SCRIPT),
    ]


def pango_prefix(environment: Mapping[str, str]) -> Path:
    configured = environment.get(PANGO_PREFIX_VARIABLE)

    return Path(configured) if configured else DEFAULT_PANGO_PREFIX


def pango_is_installed(prefix: Path) -> bool:
    names = (*WEASYPRINT_LIBRARIES, DEPENDENCY_WALKER)

    return (
        all((prefix / "bin" / name).is_file() for name in names)
        and (prefix.parent / PACKAGE_MANAGER).is_file()
    )


def dependencies_in(walker_output: str, library_directory: Path) -> list[str]:
    folder = PureWindowsPath(library_directory)
    names = set()

    for line in walker_output.splitlines():
        found = DEPENDENCY_LINE.match(line)

        if found is None:
            continue
        path = PureWindowsPath(found["path"])

        if str(path.parent).casefold() == str(folder).casefold():
            names.add(path.name)

    return sorted(names, key=str.casefold)


def owners_in(package_manager_output: str) -> dict[str, tuple[str, list[str]]]:
    owners: dict[str, tuple[str, list[str]]] = {}

    for line in package_manager_output.splitlines():
        found = OWNER_LINE.match(line.strip())

        if found is None:
            continue
        _version, libraries = owners.setdefault(found["package"], (found["version"], []))
        libraries.append(PureWindowsPath(found["path"]).name)

    return owners


def license_index(owners: Mapping[str, tuple[str, Iterable[str]]]) -> str:
    lines = [LICENSE_INDEX_HEADER, ""]

    for package, (version, libraries) in sorted(owners.items()):
        lines.append(f"{package} {version}: {', '.join(sorted(libraries))}")

    return "\n".join(lines) + "\n"


def bundle_pango(distribution: Path, prefix: Path, read_output: OutputReader) -> list[str]:
    library_directory = prefix / "bin"
    roots = [str(library_directory / name) for name in WEASYPRINT_LIBRARIES]
    walked = read_output([str(library_directory / DEPENDENCY_WALKER), "-R", *roots])
    libraries = sorted(
        {*WEASYPRINT_LIBRARIES, *dependencies_in(walked, library_directory)}, key=str.casefold
    )

    for name in libraries:
        shutil.copy2(library_directory / name, distribution / name)
    unix_paths = [f"/{prefix.name}/bin/{name}" for name in libraries]
    owned = read_output([str(prefix.parent / PACKAGE_MANAGER), "-Qo", *unix_paths])
    owners = owners_in(owned)
    licenses = distribution / LICENSE_DIRECTORY
    licenses.mkdir(exist_ok=True)

    for package in owners:
        package_licenses = prefix / "share" / "licenses" / PACKAGE_PREFIX.sub("", package)

        if package_licenses.is_dir():
            shutil.copytree(package_licenses, licenses / package, dirs_exist_ok=True)
    (licenses / LICENSE_INDEX).write_text(license_index(owners), encoding="utf-8")

    return libraries


def build(
    root: Path,
    version: str,
    compiler: Path,
    run_command: CommandRunner,
    bundle_libraries: LibraryBundler,
) -> Path:
    run_command(nuitka_command(root, version))
    bundle_libraries(distribution_directory(root))
    run_command(inno_setup_command(compiler, root, version))

    return root / OUTPUT_DIRECTORY / f"{installer_name(version)}.exe"


def run_checked(command: list[str]) -> None:
    subprocess.run(command, check=True)


def read_checked(command: list[str]) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def main(
    root: Path,
    arguments: list[str],
    environment: Mapping[str, str],
    run_command: CommandRunner,
    read_output: OutputReader,
) -> int:
    if len(arguments) != 1:
        print(USAGE)

        return 2
    version = arguments[0].removeprefix("v")

    if not is_valid_version(version):
        print(f"invalid version {version!r}: {INVALID_VERSION_HINT}")

        return 2
    compiler = inno_setup_compiler(environment)

    if compiler is None:
        print(MISSING_COMPILER_HINT)

        return 2
    prefix = pango_prefix(environment)

    if not pango_is_installed(prefix):
        print(MISSING_PANGO_HINT)

        return 2

    def bundle_libraries(distribution: Path) -> None:
        bundle_pango(distribution, prefix, read_output)

    installer = build(root, version, compiler, run_command, bundle_libraries)
    print(f"{installer.relative_to(root).as_posix()}: lacis {version}")

    return 0


if __name__ == "__main__":
    sys.exit(
        main(
            Path(__file__).resolve().parent.parent,
            sys.argv[1:],
            os.environ,
            run_checked,
            read_checked,
        )
    )
