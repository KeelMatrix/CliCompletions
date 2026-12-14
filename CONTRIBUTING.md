# Contributing

Use the pinned .NET 10 SDK and run development commands with `KEELMATRIX_NO_TELEMETRY=1`. The validation environment is Debian 13 Linux x64 with GNU Bash 5.2, Git, Python 3 with `python3-pil`, and strace.

Run `bash scripts/validate.sh` for locked restore, formatting, Release build, tests, and dependency audit. Add `--package` to inspect the official icon-bearing package and install it from an isolated feed. Run `bash scripts/workflow.sh` from a full Git clone with its own `.git` directory to run the same checks in Docker. Before the icon is available, pass `--pre-icon` to either script to inspect and install an iconless development package. This mode exports no archives. The **Build and test** workflow offers it through manual dispatch on `main`. Pull requests and ordinary dispatch use the official package.

The [profile reference](docs/spectre-scalar-v1.md#compatibility) defines the input and diagnostic compatibility rules. Preserve the live Spectre 0.57.2 export and the enriched, rejected, and Readline cases in `tests/bash_completion.py` and the Release tests. Add a fixture for each changed boundary. Update the profile reference, tool help, repository and package quick starts, and changelog wherever they describe the change.

Keep exact dependency versions in `Directory.Packages.props`. Update the affected project lock files together with a version change and verify a locked restore and the shipping archive contents. Keep sample and test packages out of the tool.

Prepared packages and tag validation use the same release contract for both READMEs and the changelog. Run `python3 scripts/validate_release.py v0.1.0` against finalized release documentation before tagging. Use one top-level `## [0.1.0] - YYYY-MM-DD` heading with a valid date on or before today. Keep `## [Unreleased]` separate. In each README, use the top-level `## Install` heading and a closed Bash fence in its section. Start the fence with the versioned install command, optionally after `dotnet new tool-manifest`. The development READMEs use `## Installation (Coming Soon)` and the unreleased markers. The development heading uses `Planned` in place of the date.

Use an exact `### Added` heading as the first line of the release body, followed by a blank line and one or more single-line `- ` items starting with a letter. These items supply the GitHub release notes. The changelog uses an optional `# Changelog` title and plain introductory lines, bracketed version headings, plain subheadings, and top-level list entries. Keep out raw HTML, fenced or indented blocks, setext headings, nested lists, and block quotes.

Official package inspection checks the static root PNG chunk structure, complete compressed raster and decoded pixels, then compares its SHA-256 with the file in the validated Git commit. Use the [security policy](SECURITY.md) for private vulnerability reports.
