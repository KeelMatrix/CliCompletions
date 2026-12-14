# Contributing

Use the pinned .NET 10 SDK and run development commands with `KEELMATRIX_NO_TELEMETRY=1`. The validation environment is Debian 13 Linux x64 with GNU Bash 5.2, Git, Python 3, and strace.

Run `bash scripts/validate.sh` for locked restore, formatting, Release build, tests, and dependency audit. Add `--package` to inspect the official icon-bearing package and install it from an isolated feed. Run `bash scripts/workflow.sh` from a full Git clone with its own `.git` directory to run the same checks in Docker. Before the icon is available, pass `--pre-icon` to either script to inspect and install an iconless development package. This mode exports no archives. The **Build and test** workflow offers it through manual dispatch on `main`. Pull requests and ordinary dispatch use the official package.

The [profile reference](docs/spectre-scalar-v1.md#compatibility) defines the input and diagnostic compatibility rules. Preserve the live Spectre 0.57.2 export and the enriched, rejected, and Readline cases in `tests/bash_completion.py` and the Release tests. Add a fixture for each changed boundary. Update the profile reference, tool help, repository and package quick starts, and changelog wherever they describe the change.

Keep exact dependency versions in `Directory.Packages.props`. Update the affected project lock files together with a version change and verify a locked restore and the shipping archive contents. Keep sample and test packages out of the tool.

For pre-tag validation, the release contract checks both READMEs and the changelog. The dated version heading and its Added section supply the GitHub release notes. Use the [security policy](SECURITY.md) for private vulnerability reports.
