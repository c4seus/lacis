# Contributing to Lacis

Thank you for your interest in Lacis. This guide explains how the project is organised and what every contribution must follow. The rules are strict on purpose: most of them are checked by the CI, and a pull request is merged only when every check is green.

## Ground rules

- **Languages.** Code, commits, issues, pull requests and documentation are in English. The user interface and the website are in French, because Lacis is built for French company data and a French audience.
- **No real personal data.** Test data, screenshots, issues and logs use fictional companies, people and identifiers only.
- **Every change starts from an issue.** Open or pick an issue before writing code, so the scope is agreed first.
- **Small pull requests.** One issue per pull request, one commit per task of the issue.

## Development setup

Lacis needs Python 3.12 or later.

### Linux

```bash
git clone https://github.com/c4seus/lacis.git
cd lacis
python3 -m venv .venv
. .venv/bin/activate
make install
make check
```

On a minimal system, Qt needs a few runtime libraries. On Debian and Ubuntu:

```bash
sudo apt install libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3
```

### Windows

```powershell
git clone https://github.com/c4seus/lacis.git
cd lacis
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
ruff check . ; ruff format --check . ; vulture src ; pylint --disable=all --enable=duplicate-code --score=n src ; python scripts/check_no_comments.py ; python scripts/check_french_typography.py ; python scripts/check_blank_lines.py ; python scripts/check_test_steps.py ; mypy ; pytest --numprocesses auto --cov
```

The PDF report needs Pango, which Windows does not provide. Install [MSYS2](https://www.msys2.org/), then run `pacman -S mingw-w64-ucrt-x86_64-pango mingw-w64-ucrt-x86_64-ntldd` in its shell: WeasyPrint finds Pango in `C:\msys64\ucrt64\bin`. Without it, the PDF tests are skipped and the installer cannot be built.

### Running Lacis

Once installed, the `lacis` command starts the application on the real APIs. To try it without any network request, start it on the fake API:

```bash
lacis --demo
```

The demonstration serves the fictional companies of the « faux plombiers » scenario and keeps its investigations in a temporary data directory, deleted when Lacis closes. It never writes to the real data directory.

### Make targets

`make` alone prints the summary of the targets.

| Target | What it does |
|---|---|
| `make install` | Installs Lacis in editable mode with the development tools |
| `make lint` | Runs ruff, the format check, the dead and duplicated code checks, and the checks of comments, French typography, blank lines and test steps |
| `make format` | Fixes lint issues and formats the code |
| `make types` | Runs mypy in strict mode |
| `make test` | Runs the tests on the offscreen Qt platform |
| `make coverage` | Runs the tests with the coverage report and threshold |
| `make check` | Runs everything the CI runs. Run it before every push |
| `make icons` | Renders the PNG and ICO icons from their SVG masters |
| `make screenshots` | Takes the screenshots of the website and the README from the demo mode, in both themes |
| `make clean` | Removes the build outputs: `build`, `dist`, `debian`, `.pybuild` and `site/dist` |
| `make desktop-metadata` | Validates the desktop entry and the AppStream metadata |
| `make deb` | Builds the Debian package into `dist/`, on Debian or Ubuntu |
| `make rpm` | Builds the Fedora package into `dist/`, on Fedora or in a Fedora container |
| `make arch` | Builds the Arch Linux package into `dist/`, on Arch Linux or in its container |
| `make windows` | Builds the Windows installer into `dist/`, on Windows from Git Bash, with Inno Setup 7 and the Pango of MSYS2. It copies the Pango libraries next to `lacis.exe`, with their licenses in `licenses/`. Set `LACIS_PANGO_PREFIX` when MSYS2 is not in `C:\msys64` |
| `make site` | Builds the website into `site/dist/`, and fails on a broken internal link |
| `make site-preview` | Serves the website at http://localhost:4321/lacis/, and reloads it on every change |

## Labels

Every issue gets exactly one type label, one or more area labels, and a priority label once it is planned in a milestone.

| Family | Labels |
|---|---|
| Type | `bug`, `enhancement`, `documentation`, `refactor`, `test`, `ci`, `build`, `chore` |
| Planning | `epic` |
| Area | `collectors`, `storage`, `graph`, `identity`, `signals`, `exports`, `interface`, `design`, `accessibility`, `packaging` |
| Priority | `priority: critical`, `priority: high`, `priority: medium`, `priority: low` |
| Status | `triage`, `question`, `blocked` |
| Resolution | `duplicate`, `invalid`, `wontfix` |
| Other | `dependencies`, `security`, `no-tests-needed`, `good first issue`, `help wanted` |

| Priority | Meaning |
|---|---|
| `priority: critical` | Crashes the application, loses or corrupts data, or exposes a security flaw. Fixed before anything else, even outside the current milestone. |
| `priority: high` | Required for the milestone, and other issues depend on it. Worked on first. |
| `priority: medium` | Required for the milestone. Worked on once the high priority issues are done. |
| `priority: low` | Improves the milestone but is not required. Moves to the next milestone if time runs short. |

An epic groups the issues of one capability. Its description lists its sub-issues as a task list, and it is closed when all of them are.

## Branches

| Branch | Role |
|---|---|
| `develop` | Integration branch. Every feature branch starts from it and every pull request targets it. |
| `main` | Released code only. It receives `develop` at each release, and every commit on it is a released version. |

Name feature branches after the issue: `feat/42-search-panel`, `fix/57-graph-zoom`, `docs/63-install-guide`.

```bash
git switch develop && git pull
git switch -c feat/42-search-panel
```

## Commit convention

Every commit subject follows this format:

```
type(ticket): Imperative description
```

| Part | Rule |
|---|---|
| `type` | One of the types below |
| `ticket` | The number of the issue the commit belongs to. It is required |
| `Imperative description` | Starts with a capital letter and an imperative verb (`Add`, `Fix`, `Remove`), in English, without accented letters, without a final period |
| Length | 72 characters at most for the whole subject |

| Type | Use it for |
|---|---|
| `feat` | A new capability for users |
| `fix` | A bug fix |
| `refactor` | A code change that neither fixes a bug nor adds a capability |
| `docs` | Documentation only |
| `test` | Tests only |
| `ci` | CI workflows and the scripts they run |
| `build` | Packaging, dependencies and build configuration |
| `chore` | Repository maintenance that fits nowhere else |

When an issue lists several tasks, each task gets its own commit, in the order of the list. The body of a commit is optional; when present, it explains why the change was made, not what it does.

```
feat(42): Add the search panel to the main window
fix(57): Keep the graph zoom level after a refresh
test(57): Cover the zoom level after a refresh
```

These subjects are rejected:

```
Added search panel              no type and no ticket
feat: Add the search panel      no ticket
feat(42): add the search panel  no capital letter
feat(42): Adds the search panel not imperative
feat(42): Ajouté le panneau     not in English
```

The `Commit convention` job of the CI runs `scripts/check_commits.py` on every commit of a pull request. Run it locally before pushing:

```bash
python scripts/check_commits.py develop HEAD
```

## Code style

### PEP 8

Python code follows [PEP 8](https://peps.python.org/pep-0008/), the style guide of the Python standard library. ruff enforces it on every pull request:

| PEP 8 topic | Enforced by |
|---|---|
| Indentation, whitespace, blank lines, line breaks around operators | `ruff format`, and the `E` and `W` rules (pycodestyle) |
| Naming: `snake_case` functions and variables, `CapWords` classes, `UPPER_CASE` constants | the `N` rules (pep8-naming) |
| Import order and grouping | the `I` rules (isort) |
| Comparisons to `None`, type checks, simplifiable expressions | the `E7` rules and the `SIM` rules |
| Maximum line length | `ruff format` and the `E501` rule, set to 99 characters |

PEP 8 recommends 79 characters, and allows up to 99 when a team agrees on it. Lacis uses 99: names are explicit and never abbreviated, and a 79 character limit would split many lines and make them harder to read.

### No comments

Lacis code carries no comments and no docstrings. If a piece of code needs an explanation, rename it or extract it until it explains itself: a well-named function replaces a comment, and a well-named constant replaces a magic number.

The only accepted comments are tool directives: `# type: ignore[...]`, `# noqa: ...` and `# pragma: no cover`, each with the narrowest scope possible, and the three steps of a test, `# GIVEN`, `# WHEN` and `# THEN` (see [Tests](#tests)). The `Lint` job of the CI runs `scripts/check_no_comments.py` and fails on any other comment.

### Blank lines

A blank line goes before every `for`, `while`, `if`, `with`, `try`, `match` and `return` that follows another statement in the same block, at every level, so that each block and each result stands apart from the statements that prepare it:

```python
def total_of(amounts: list[int | None]) -> int:
    total = 0

    for amount in amounts:
        counted = amount or 0

        if counted > 0:
            total += counted

    return total
```

A block or a `return` that opens its parent block needs no blank line, and neither does any other statement that follows a block. ruff keeps these blank lines but does not add them: the `Lint` job of the CI runs `scripts/check_blank_lines.py`, which reads `src`, `scripts` and `tests`, and `python scripts/check_blank_lines.py --fix` puts the missing blank lines itself.

### French typography

The texts that Lacis shows, writes or exports are in French, and follow French typography: a no-break space goes before `:`, `;`, `?`, `!` and `»`, and after `«`, so that the punctuation never starts a line. In the code, write it as the `\u00a0` escape, which stays visible in a review: `"Rapport d'enquête\u00a0: "`, `f"«\u00a0{name}\u00a0»"`.

The `Lint` job of the CI runs `scripts/check_french_typography.py`, which reads every text of `src` and fails on a normal space at these places. `python scripts/check_french_typography.py --fix` puts the escapes itself. The check skips raw strings, and the modules that imitate outside services (`fake_api.py`, `fake_plumbers.py`, `fictional_records.py`), whose texts must look like what those services send. Machine formats get no French typography either: the GEXF and Maltego exports join a list with `"; "`.

### Explicit names, no abbreviations

Variables, functions, methods, classes and constants say what they hold or do, in full words.

| Instead of | Write |
|---|---|
| `cfg`, `conf` | `configuration` |
| `idx`, `i` | `index`, `row_index` |
| `btn` | `button`, `search_button` |
| `msg` | `message` |
| `resp`, `res` | `response`, `result` |
| `addr` | `address` |
| `co`, `comp` | `company` |
| `dt` | `creation_date` |
| `tmp` | the real role of the value |

Established acronyms of the domain stay as they are: `siren`, `siret`, `naf`, `bodacc`, `url`, `http`, `sql`, `id` in compound names such as `company_id`.

### Tools

- **ruff** lints and formats the code. The configuration is in `pyproject.toml`.
- **mypy** runs in strict mode on `src`, `tests` and `scripts`. `Any` and `# type: ignore` need a reason visible in the code around them.
- **vulture** looks for dead code in `src` alone, so that code used only by the tests is reported. It skips the methods marked `@override`, which Qt or the standard library call, and the names in the `ignore_names` of `pyproject.toml`, which the standard library reads or Lacis reaches by name. Name an unused parameter of an override with a leading underscore, as `_source_parent`.
- **pylint** runs its duplicate-code check alone, on `src`, and fails on 4 similar lines or more in two places, imports and signatures aside. Factor the repeated block into a function or a shared class rather than raising the threshold, set in `pyproject.toml`.

## Tests

- **Every pull request that changes `src/` also changes `tests/`.** The `Tests required` workflow enforces it, and runs again when a label changes. A maintainer can add the `no-tests-needed` label when a change really cannot be tested, for example a pure resource update, and explains why in the review.
- **Tests mirror the source tree.** The tests of `src/lacis/graph/layout.py` live in `tests/graph/test_layout.py`.
- **Test names are sentences.** `test_a_closed_company_keeps_its_directors` says what is checked.
- **Tests are written in three steps.** `# GIVEN` prepares what the test needs, `# WHEN` runs the one action under test, and `# THEN` checks its result:

  ```python
  def test_a_filter_removed_brings_the_preview_back_to_the_whole_investigation(...) -> None:
      # GIVEN
      preview.show_report(content, 9, 4)
      preview.filtered_button.setChecked(True)

      # WHEN
      preview.show_report(content, 9, None)

      # THEN
      assert preview.whole_button.isChecked()
  ```

  The markers stand alone on their line, at the first level of the test, once each and in this order, and a blank line separates `# WHEN` and `# THEN` from the code before them. `# WHEN` and `# THEN` are required; `# GIVEN` is left out when the test prepares nothing beyond its fixtures and parameters. A test that checks a sequence puts its earlier steps in `# GIVEN`, and a test that checks two behaviours becomes two tests, often one parametrised test. An expected failure is run in `# WHEN` under `pytest.raises(...) as refusal`, and its message is checked in `# THEN`. Fixtures, helpers and fake classes carry no marker. The `Lint` job of the CI runs `scripts/check_test_steps.py`, which checks every test module in `tests/` and its folders.
- **Interface tests use pytest-qt.** They run on the offscreen platform, on Linux and Windows. Interact with widgets through `qtbot`, never with sleeps.
- **Coverage stays above 85 %** on code outside `src/lacis/ui`. The interface is covered by pytest-qt tests, not by the threshold.
- **Tests run in parallel** with pytest-xdist, one process per processor, in `make test`, `make coverage` and the CI. A test never depends on another test or on their order, and passes as well alone with `pytest tests/test_module.py::test_name`.
- **No network in tests.** Collectors are tested against a fake API with fictional data.
- **Tests share their setup.** `tests/conftest.py` gives `library`, which holds the investigation `faux-plombiers-31`, `window`, which opens it in the main window, and `investigation_connection`. A test module adds its data by overriding `library`, and its own steps by overriding `window`; `tests/main_windows.py` opens a main window for the tests that need another one.
- **The CI runs the tests on every supported Python on Linux, and on the oldest one on Windows**, where each run takes several times longer.
- **Tests skip the disk flushes of SQLite.** Every investigation they open keeps its journal in memory and never waits for the disk, which keeps them fast on Windows. Lacis itself always writes each change safely to the disk, so a test never checks what survives a crash.

## User interface

- **Text is in French**, with French typography: non-breaking space before `:`, `;`, `?` and `!`, French quotation marks « ».
- **Colours, spacing and fonts come from the design tokens.** No hard-coded colour in a widget.
- **Accessibility is part of the definition of done.** Every interactive widget has an accessible name, is reachable with the keyboard in a logical order and shows a visible focus. A custom-painted widget provides a `QAccessibleInterface`. A test checks that every interactive widget has a name.
- **The accessibility audit follows its grid.** The [accessibility audit grid](docs/accessibility-audit.md) applies WCAG 2.2 level AA to Lacis, and gives the keyboard steps that check each criterion in the « faux plombiers » demo investigation, with Orca on Linux and NVDA on Windows. Its results and the issues they opened are recorded in it. A change to a widget that the grid checks is checked again with the steps of its criteria.
- **Both themes are checked.** A visible change comes with screenshots in the light and the dark theme.

## Website

The website, https://c4seus.github.io/lacis/, presents Lacis and holds its user guide. It is built with [Starlight](https://starlight.astro.build/) from the `site/` folder, and written in French with the typography of the interface. The documentation for contributors stays in this repository, and the website links to it.

- **Pages** are Markdown or MDX files in `site/src/content/docs/`. The file `guide/installation.md` becomes the page `/lacis/guide/installation/`.
- **Node.js.** The website needs the version of Node.js written in `site/.node-version`, and npm. `make site` and `make site-preview` install the dependencies locked in `site/package-lock.json` when they change.
- **Screenshots** come from the demo mode and are never edited by hand. `make screenshots` plays the fictional investigations of `scripts/take_screenshots.py` and saves each scene in the light and the dark theme: as lossless WebP at twice the default size of the window in `site/src/assets/screenshots/`, and as PNG at the default size in `docs/images/` for the README and the AppStream metadata. The clock is frozen and the time zone is Paris, so two runs write the same files, and a changed screenshot shows a changed interface. To show a new screen, add a scene to the script.
- **Links** between pages start with the base path and end with a slash, as in `/lacis/guide/installation/`. `make site` fails on a broken internal link, and the CI also checks the external links with [lychee](https://github.com/lycheeverse/lychee), configured in `site/lychee.toml`.
- **Publication.** The release workflow publishes the website to GitHub Pages after each final release, so the website describes the version that can be downloaded. To publish it between two releases, for example after a fix in the guide, run the `Website` workflow from the Actions tab, on the chosen branch or tag. The `github-pages` environment of the repository lists the branches and tags allowed to publish.
- **Audience.** The published website counts its visits with [GoatCounter](https://www.goatcounter.com/), on the site `c4seus.goatcounter.com`, without cookies and without personal data. The `Website` workflow sets `GOATCOUNTER_CODE`, and `astro.config.mjs` adds the script, pinned by its integrity hash, only when this variable is set: `make site`, `make site-preview` and the CI build the website without it, so a local preview is never counted. The website adds no other request to a third party. Its privacy page, `confidentialite.md`, tells visitors what is counted and what the website keeps in their browser: update it with any change to the measurement or to the storage of the website.

## Pull requests

1. Push the branch and open a pull request against `develop`.
2. Fill in the template: summary, changes, how to test, checklist, and `Closes #N`.
3. Wait for every check to be green. `CI passed`, `Tests required` and `Analyze Python` are required. The Windows installer takes the longest to build: on a pull request, the CI builds it only when the pull request changes what it is built from, as listed in `scripts/windows_installer_inputs.py`, and every push to `develop` and `main` builds it. Its compilation cache is kept for one version of Python and Nuitka, so Nuitka is pinned in `pyproject.toml`: each upgrade comes in its own Dependabot pull request, and the first build after it compiles every file again, which takes about half an hour.
4. The pull request is merged with **Rebase and merge**, so every commit lands on `develop` as written.

## Releases

Version numbers follow the [versioning policy](docs/versioning.md). The version of the package comes from the git tag: there is no version to edit in the code.

### Minor and major releases

1. Check that every issue of the milestone is closed or moved to a later milestone.
2. Prepare the release on `develop`, in a pull request titled `Prepare the release X.Y.Z`:
   - in `CHANGELOG.md`, rename the `[Unreleased]` section to `[X.Y.Z] - YYYY-MM-DD`, with the day of the release;
   - in `packaging/linux/io.github.c4seus.lacis.metainfo.xml`, make the first `<release>` the version `X.Y.Z`, with the same date and `type="stable"`;
   - in `site/src/content/docs/feuille-de-route.md`, remove the section of `X.Y.Z` and update the sections of the next versions from their milestones. A test fails while the roadmap still lists a released version.
3. Open a pull request from `develop` to `main`, titled `Release X.Y.Z`. When it conflicts after a patch release, open it from a release branch instead, as [Releasing after a patch release](#releasing-after-a-patch-release) explains.
4. Merge it with **Create a merge commit**. Never rebase or squash a release: `main` must keep the commits of `develop` as they are.
5. Tag the merge commit and push the tag:

   ```bash
   git switch main && git pull
   git tag -a vX.Y.Z -m "Lacis X.Y.Z"
   git push origin vX.Y.Z
   ```

6. The release workflow checks that the tag is on `main` and matches the version of the package, the changelog and the AppStream metadata. It then builds and tests the source archive and every package. Only when they all pass does it publish the GitHub release, with every package, a `SHA256SUMS` file and the notes of the changelog. It then publishes the website, built from the tag.

If a check or a package fails, nothing is published. After a passing failure, such as a network error, re-run the failed jobs. Otherwise, fix the cause and publish the next patch version: a pushed tag is never moved.

A pre-release follows the same steps with a tag such as `v0.2.0rc1`, without the second step: its notes are the `[Unreleased]` section of the changelog, and it is published as a GitHub pre-release. The website is left as it is.

### Patch releases

`develop` may already contain work for the next version, so a fix for a released version starts from `main`.

1. Create the fix branch from `main`:

   ```bash
   git switch main && git pull
   git switch -c fix/N-short-description
   ```

2. Commit the fix and its tests, prepare the release as in the second step of a minor release, then open a pull request against `main`.
3. Merge it with **Create a merge commit**.
4. Tag the merge commit `vX.Y.Z` with the next patch version, and push the tag, as for a minor release.
5. Bring the same commits to `develop`, through a pull request merged with **Rebase and merge**:

   ```bash
   git switch develop && git pull
   git switch -c fix/N-short-description-develop
   git cherry-pick vX.Y.Z^1..vX.Y.Z^2
   git push -u origin fix/N-short-description-develop
   ```

   `vX.Y.Z^1..vX.Y.Z^2` selects the commits of the fix branch: those reachable from the fix, the second parent of the merge commit, and not from `main` before the merge, its first parent.

`main` is never merged into `develop`: the ruleset of `develop` requires a linear history. The commits of the fix exist twice, with different identifiers but the same changes. Git merges them at the next release, unless `develop` has changed the same lines since.

### Releasing after a patch release

When `develop` changes the lines of a patch release after it, the pull request of the next release from `develop` to `main` conflicts. The conflict cannot be resolved on `develop`, whose history must stay linear. `develop` already has the changes of the patch release, so the release goes through a branch that records `main` as merged and keeps the content of `develop`:

1. Check that `develop` has every commit of `main` since the previous minor release, here `vA.B.0`:

   ```bash
   git fetch origin
   git cherry -v origin/develop origin/main vA.B.0
   ```

   Each line must start with `-`: `develop` has the same change. A line that starts with `+` is a commit whose change `develop` lacks, or has with another patch, for example after a conflict: check `develop` before going on.

2. Create the release branch from `develop`, and merge `main` into it without taking any of its changes:

   ```bash
   git switch develop && git pull
   git switch -c release/X.Y.Z
   git merge -s ours origin/main -m "Merge branch 'main' into release/X.Y.Z"
   git push -u origin release/X.Y.Z
   ```

3. Open the pull request `Release X.Y.Z` from `release/X.Y.Z` to `main`, then go on from the fourth step of a minor release.

## Dependencies

Dependabot opens pull requests against `develop` every week for Python dependencies, GitHub Actions and the npm dependencies of the website. Astro, Starlight and its plugins depend on each other, so their updates come in a single pull request. They are reviewed like any other pull request. Their commits keep the subjects written by Dependabot, so the commit check skips them, in their own pull request and in a release.

## Security

Never report a vulnerability in a public issue. Follow [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the [GNU General Public License v3.0 or later](LICENSE).
