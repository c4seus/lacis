import sys
from collections.abc import Iterable

from check_tests_changed import changed_paths_between

INSTALLER_INPUTS = (
    "src/",
    "pyproject.toml",
    "packaging/windows/",
    "scripts/build_windows_installer.py",
    "scripts/package_versions.py",
    ".github/workflows/ci.yml",
    ".github/workflows/windows-installer.yml",
)
EXPECTED_ARGUMENTS = ("BASE", "HEAD")
USAGE_ERROR = 2


def installer_inputs_changed(changed_paths: Iterable[str]) -> bool:
    return any(path.startswith(INSTALLER_INPUTS) for path in changed_paths)


def main(arguments: list[str]) -> int:
    if len(arguments) != len(EXPECTED_ARGUMENTS):
        print(f"usage: windows_installer_inputs.py {' '.join(EXPECTED_ARGUMENTS)}")

        return USAGE_ERROR
    changed = installer_inputs_changed(changed_paths_between(*arguments))
    print(f"changed={str(changed).lower()}")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
