# Contributing

Use the pinned .NET 10 SDK and run development commands with `KEELMATRIX_NO_TELEMETRY=1`. The supported validation environment is Debian 13 Linux x64 with GNU Bash 5.2. Install Git, Python 3, and strace for the test harness.

Run `bash scripts/validate.sh` for locked restore, formatting, Release build, tests, and dependency audit. Run `bash scripts/validate.sh --package` to additionally verify package contents and install the tool from an isolated feed. From a host with Docker, `bash scripts/workflow.sh` runs the same package checks in the Debian 13 image.

Include a minimal fixture for profile or completion changes. Update the [profile reference](docs/spectre-scalar-v1.md) and [quick start](README.md) when they describe the affected behavior. Use the [security policy](SECURITY.md) for private vulnerability reports.
