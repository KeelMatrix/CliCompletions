# Privacy

After a successful script commit, the Release tool can request activation and a weekly heartbeat from KeelMatrix.Telemetry. The shared client manages anonymous project and installation identifiers, opt-out, cadence, and best-effort delivery. Help, version, failed or cancelled generation, and generated Bash scripts do not request telemetry.

The tool supplies its product identity and assembly version. Exported JSON, command names, option names, choices, descriptions, file paths, diagnostics, and exceptions are excluded from telemetry. See the shared client's [privacy policy](https://github.com/KeelMatrix/Telemetry/blob/main/PRIVACY.md) for payload and local storage details.

Set `KEELMATRIX_NO_TELEMETRY=1` before invoking the tool to disable telemetry for the process. The shared client also supports repository-local opt-out through `keelmatrix.telemetry.json`, `.env.local`, and `.env`.
