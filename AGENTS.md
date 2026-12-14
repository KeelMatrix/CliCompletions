# Working in this repository

The tool lives in `src/KeelMatrix.CliCompletions`. The Spectre sample is under `samples/` and behavior tests are under `tests/`. Start with the affected component and its tests. Keep unrelated changes out of the patch.

Use .NET 10 and export `KEELMATRIX_NO_TELEMETRY=1` for development. Run focused tests while editing and `bash scripts/validate.sh` for the Debian 13 validation suite. Use `bash scripts/validate.sh --package` to also inspect and install the official packages. Use `--pre-icon` while the package icon is absent. Report commands, results, and any skipped checks.
