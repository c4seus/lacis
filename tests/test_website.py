import json
import re
import tomllib
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from check_release import UNRELEASED, changelog_sections
from lacis.product import WEBSITE_URL
from workflows import workflow, workflow_jobs

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
APPLICATION_ICON = ROOT / "packaging/icons/hicolor/scalable/apps/io.github.c4seus.lacis.svg"
LATEST_RELEASE = "https://github.com/c4seus/lacis/releases/latest"
HOME_PAGE = SITE / "src/content/docs/index.mdx"
INSTALLATION_PAGE = SITE / "src/content/docs/guide/installation.md"
ROADMAP_PAGE = SITE / "src/content/docs/feuille-de-route.md"
CONTRIBUTING_PAGE = SITE / "src/content/docs/guide/contribuer.md"
ROADMAP_LINK = "/lacis/feuille-de-route/"
VERSION_SECTION = re.compile(r"^## Lacis (?P<version>\d+\.\d+\.\d+)\s*: ", re.MULTILINE)
MILESTONE_LINK = re.compile(r"\]\(https://github\.com/c4seus/lacis/milestone/\d+\)")
DATE_WORDS = re.compile(
    r"\b(?:20\d\d|janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre"
    r"|novembre|décembre|trimestre|semestre)\b",
    re.IGNORECASE,
)
CODE_BLOCK = re.compile(r"^```(?:bash|powershell)\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def site_configuration() -> str:
    return (SITE / "astro.config.mjs").read_text(encoding="utf-8")


def test_the_website_is_served_at_the_address_of_the_project() -> None:
    # WHEN
    configuration = site_configuration()

    # THEN
    assert '    site: "https://c4seus.github.io",\n    base: "/lacis",\n' in configuration


def test_the_website_has_a_single_locale_in_french_at_its_root() -> None:
    # WHEN
    locales = re.search(r"\n( +)locales: \{\n(.*?)\n\1\},\n", site_configuration(), re.DOTALL)

    # THEN
    assert locales is not None
    assert locales.group(2).strip() == 'root: { label: "Français", lang: "fr" },'


def test_the_build_of_the_website_fails_on_a_broken_internal_link() -> None:
    # WHEN
    configuration = site_configuration()

    # THEN
    assert "plugins: [starlightLinksValidator()]," in configuration


def test_the_favicon_of_the_website_is_the_icon_of_the_application() -> None:
    # WHEN
    favicon = (SITE / "public/favicon.svg").read_bytes()

    # THEN
    assert favicon == APPLICATION_ICON.read_bytes()


def test_the_website_pins_the_major_version_of_node() -> None:
    # WHEN
    node_version = (SITE / ".node-version").read_text(encoding="utf-8")

    # THEN
    assert re.fullmatch(r"[1-9]\d*\n", node_version)


def test_the_source_archive_of_the_package_leaves_the_website_out() -> None:
    # GIVEN
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    # WHEN
    excluded = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["exclude"]

    # THEN
    assert excluded == ["/site"]


def test_the_ci_builds_the_website_with_its_version_of_node_and_checks_its_links() -> None:
    # WHEN
    website = workflow_jobs("ci.yml")["website"]

    # THEN
    assert "node-version-file: site/.node-version\n" in website
    assert "cache-dependency-path: site/package-lock.json\n" in website
    assert "run: make site\n" in website
    assert "uses: lycheeverse/lychee-action@" in website
    assert "args: --config site/lychee.toml --no-progress site/dist\n" in website


def test_a_failure_of_the_website_fails_the_ci() -> None:
    # WHEN
    ci_passed = workflow_jobs("ci.yml")["ci-passed"]

    # THEN
    assert "      - website\n" in ci_passed


def test_the_external_link_check_leaves_the_pages_of_the_website_to_its_build() -> None:
    # WHEN
    link_check = tomllib.loads((SITE / "lychee.toml").read_text(encoding="utf-8"))

    # THEN
    assert link_check["base_url"] == "https://c4seus.github.io/"
    assert "^https://c4seus\\.github\\.io/" in link_check["exclude"]


def test_the_external_link_check_tolerates_github_throttling_but_not_missing_pages() -> None:
    # WHEN
    accepted = tomllib.loads((SITE / "lychee.toml").read_text(encoding="utf-8"))["accept"]

    # THEN
    assert {"429", "503"} <= set(accepted)
    assert all(code == "429" or not code.startswith("4") for code in accepted)


def test_the_website_can_be_published_by_the_release_or_by_hand() -> None:
    # WHEN
    website = workflow("website.yml")

    # THEN
    assert "\non:\n  workflow_call:\n  workflow_dispatch:\n" in website


def test_the_published_website_is_built_like_in_the_ci() -> None:
    # WHEN
    build = workflow_jobs("website.yml")["build"]

    # THEN
    assert "node-version-file: site/.node-version\n" in build
    assert "run: make site\n" in build
    assert "path: site/dist\n" in build


def test_only_the_published_website_measures_its_audience() -> None:
    # WHEN
    build = workflow_jobs("website.yml")["build"]

    # THEN
    assert "        run: make site\n        env:\n          GOATCOUNTER_CODE: c4seus\n" in build
    assert "GOATCOUNTER_CODE" not in workflow("ci.yml")
    assert "GOATCOUNTER_CODE" not in (ROOT / "Makefile").read_text(encoding="utf-8")


def test_the_website_measures_its_audience_only_when_given_a_code() -> None:
    # WHEN
    configuration = site_configuration()

    # THEN
    assert "const goatCounterCode = process.env.GOATCOUNTER_CODE;\n" in configuration
    assert "                ...audienceMeasurement,\n" in configuration


def test_the_script_of_the_audience_measurement_is_pinned_by_its_integrity() -> None:
    # WHEN
    configuration = site_configuration()

    # THEN
    assert 'src: "https://gc.zgo.at/count.v5.js",' in configuration
    assert 'crossorigin: "anonymous",' in configuration
    assert re.search(r'integrity:\s+"sha384-[A-Za-z0-9+/]{64}",', configuration)
    assert "`https://${goatCounterCode}.goatcounter.com/count`" in configuration


def test_every_page_uses_the_footer_of_the_website() -> None:
    # WHEN
    configuration = site_configuration()

    # THEN
    assert 'components: { Footer: "./src/components/Footer.astro" },' in configuration


def test_the_footer_links_the_privacy_page() -> None:
    # WHEN
    footer = (SITE / "src/components/Footer.astro").read_text(encoding="utf-8")

    # THEN
    assert 'import Default from "@astrojs/starlight/components/Footer.astro";' in footer
    assert '<a href="/lacis/confidentialite/">' in footer
    assert (SITE / "src/content/docs/confidentialite.md").is_file()


def test_the_privacy_page_names_what_the_website_sends_and_keeps() -> None:
    # WHEN
    privacy = (SITE / "src/content/docs/confidentialite.md").read_text(encoding="utf-8")

    # THEN
    for name in ("`gc.zgo.at`", "`goatcounter.com`", "`starlight-theme`", "`sl-sidebar-state`"):
        assert name in privacy


def test_only_the_deployment_of_the_website_can_write_to_github_pages() -> None:
    # WHEN
    jobs = workflow_jobs("website.yml")

    # THEN
    assert "\npermissions:\n  contents: read\n" in workflow("website.yml")
    assert [name for name, job in jobs.items() if "pages: write" in job] == ["deploy"]
    assert "      name: github-pages\n" in jobs["deploy"]


def test_the_website_is_published_after_each_final_release_only() -> None:
    # WHEN
    website = workflow_jobs("release.yml")["website"]

    # THEN
    assert "    needs: publish\n" in website
    assert "    if: ${{ !contains(github.ref_name, 'rc') }}\n" in website
    assert "      pages: write\n      id-token: write\n" in website
    assert "    uses: ./.github/workflows/website.yml\n" in website


def test_dependabot_updates_the_dependencies_of_the_website_on_develop() -> None:
    # GIVEN
    updates = "  - package-ecosystem: npm\n    directory: /site\n    target-branch: develop\n"

    # WHEN
    dependabot = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")

    # THEN
    assert updates in dependabot


def test_the_download_button_of_the_home_page_leads_to_the_latest_release() -> None:
    # WHEN
    home_page = HOME_PAGE.read_text(encoding="utf-8")

    # THEN
    assert f"    - text: Télécharger Lacis\n      link: {LATEST_RELEASE}\n" in home_page


def lossless_webp_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:25]
    assert (header[:4], header[8:16], header[20]) == (b"RIFF", b"WEBPVP8L", 0x2F)
    bits = int.from_bytes(header[21:25], "little")

    return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1


def test_the_home_page_shows_the_main_window_in_both_themes_at_the_same_size() -> None:
    # WHEN
    sizes = {
        lossless_webp_size(SITE / f"src/assets/screenshots/main-window-{theme}.webp")
        for theme in ("light", "dark")
    }

    # THEN
    assert sizes == {(2 * 1440, 2 * 900)}


def test_the_sharing_image_is_served_at_the_size_that_social_networks_expect() -> None:
    # WHEN
    image = QImage(str(SITE / "public/sharing-image.png"))

    # THEN
    assert image.size() == QSize(1200, 630)


def test_the_pages_announce_the_sharing_image_to_social_networks() -> None:
    # GIVEN
    og_image = '{ tag: "meta", attrs: { property: "og:image", content: sharingImage } },'

    # WHEN
    configuration = site_configuration()

    # THEN
    assert f'const sharingImage = "{WEBSITE_URL}sharing-image.png";\n' in configuration
    assert og_image in configuration


def test_the_structured_data_describes_a_free_application_without_inventing_ratings() -> None:
    # WHEN
    software = json.loads((SITE / "src/software-application.json").read_text(encoding="utf-8"))

    # THEN
    assert software["@type"] == "SoftwareApplication"
    assert software["url"] == WEBSITE_URL
    assert software["downloadUrl"] == LATEST_RELEASE
    assert software["operatingSystem"] == "Linux, Windows"
    assert software["offers"]["price"] == 0
    assert "aggregateRating" not in software
    assert "review" not in software
    assert "<SoftwareApplication />" in HOME_PAGE.read_text(encoding="utf-8")


def test_the_installation_page_of_the_guide_gives_the_commands_of_the_readme() -> None:
    # GIVEN
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    installation = readme.split("\n## Installation\n", 1)[1].split("\n## ", 1)[0]

    # WHEN
    commands = CODE_BLOCK.findall(INSTALLATION_PAGE.read_text(encoding="utf-8"))

    # THEN
    assert CODE_BLOCK.findall(installation)
    assert commands == CODE_BLOCK.findall(installation)


def version_number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def roadmap_sections() -> dict[str, str]:
    page = ROADMAP_PAGE.read_text(encoding="utf-8")
    starts = list(VERSION_SECTION.finditer(page))
    following = page.find("\n## ", starts[-1].end())
    ends = [found.start() for found in starts[1:]] + [following if following > 0 else len(page)]

    return {
        found["version"]: page[found.start() : end]
        for found, end in zip(starts, ends, strict=True)
    }


def test_the_roadmap_lists_only_versions_newer_than_every_release() -> None:
    # GIVEN
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    released = [
        section.name for section in changelog_sections(changelog) if section.name != UNRELEASED
    ]
    latest = max(version_number(version) for version in released)

    # WHEN
    upcoming = list(roadmap_sections())

    # THEN
    assert upcoming
    assert all(version_number(version) > latest for version in upcoming)


def test_the_roadmap_lists_the_upcoming_versions_in_order() -> None:
    # WHEN
    upcoming = list(roadmap_sections())

    # THEN
    assert upcoming == sorted(upcoming, key=version_number)


def test_every_version_of_the_roadmap_links_its_milestone() -> None:
    # WHEN
    sections = roadmap_sections().values()

    # THEN
    for section in sections:
        assert len(MILESTONE_LINK.findall(section)) == 1


def test_the_roadmap_gives_no_date() -> None:
    # WHEN
    roadmap = ROADMAP_PAGE.read_text(encoding="utf-8")

    # THEN
    assert DATE_WORDS.search(roadmap) is None


def test_the_roadmap_is_linked_from_the_home_page_and_the_contribution_page() -> None:
    # WHEN
    pages = (HOME_PAGE.read_text(encoding="utf-8"), CONTRIBUTING_PAGE.read_text(encoding="utf-8"))

    # THEN
    assert all(ROADMAP_LINK in page for page in pages)
    assert '"feuille-de-route"' in site_configuration()


def test_the_release_checklist_updates_the_roadmap() -> None:
    # WHEN
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    # THEN
    assert "site/src/content/docs/feuille-de-route.md" in contributing
