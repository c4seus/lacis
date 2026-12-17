# Versioning policy

Lacis follows [semantic versioning](https://semver.org/): every version number is `MAJOR.MINOR.PATCH`, and every release is a git tag `vMAJOR.MINOR.PATCH` on `main`.

The version of the package is read from that tag. It is never written in the code.

## Since 1.0.0

| Version | When | Example |
|---|---|---|
| `MAJOR.0.0` | A breaking change for users | `v2.0.0` changes the format of the rule configuration |
| `MAJOR.MINOR.0` | New capabilities, without breaking change | `v1.1.0` adds the check against the register of asset freezes |
| `MAJOR.MINOR.PATCH` | Bug and security fixes only | `v1.0.1` fixes a crash of `v1.0.0` |

### What counts as a breaking change

- Removing a capability, a command line option or an export format
- Changing the rule configuration file so that an existing file is refused or behaves differently
- Changing an export format so that existing tools can no longer read it
- Dropping a supported platform, distribution or Python version

### What does not

- **Opening an investigation created by an older version.** Lacis always migrates older investigations when it opens them, in every version. Opening an investigation in an older version than the one that last wrote it is refused with a clear message, never attempted.
- Changing the wording, layout or look of the interface
- Adding a field to an export format, as long as existing fields keep their meaning
- Fixing a rule whose results were wrong

## Pre-releases

A pre-release lets users test a minor or major version before it is released. It is tagged `vMAJOR.MINOR.PATCHrcN`, in the format of Python package versions ([PEP 440](https://peps.python.org/pep-0440/)), so the tag and the version of the package are always identical.

| Tag | Package version |
|---|---|
| `v1.1.0rc1` | `1.1.0rc1` |
| `v1.1.0rc2` | `1.1.0rc2` |
| `v1.1.0` | `1.1.0` |

Pre-releases are published as GitHub pre-releases, with the same packages as a release. They receive no fixes: the next pre-release or the release replaces them.

## Development versions

Between two tags, the version of the package says how far it is from the last tag, for example `1.0.1.dev4+g1a2b3c4`: four commits after `v1.0.0`, at commit `1a2b3c4`. These versions are never published.

## Milestones

Each minor version has a milestone on GitHub, named after it: `v1.1.0 - Due diligence`. A patch version only gets a milestone when several issues make it up.

## Supported versions

Only the latest release receives fixes, including security fixes. A fix for an older version is released as a new patch version of the latest minor version.

## Tags

Tags are annotated and created on `main` only. A pushed tag is never moved or deleted: a mistake in a release is fixed by the next version.

## Before 1.0.0

From 0.1.0 to 0.3.0, Lacis was in its `0.y.z` phase: the interface, the investigation format and the rule configuration could still change, and a minor version could break them.

The release processes are described in the [contributing guide](../CONTRIBUTING.md#releases).
