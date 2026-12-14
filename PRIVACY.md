# Privacy

After a successful script commit, the Release tool can request activation and a weekly heartbeat from KeelMatrix.Telemetry. When enabled, the shared client can send these events over HTTPS to `telemetry.keelmatrix.com` and create per-user queue, marker, and identity state. Stable project and installation hashes can recur across runs. Telemetry failures leave generation successful. Help, version, failed or cancelled generation, and generated Bash scripts do not request telemetry.

The tool supplies its fixed product identifier and assembly version. Exported JSON, command names, option names, choices, descriptions, file paths, diagnostics, and exceptions are excluded from telemetry. See the [shared client privacy policy for version 0.1.2](https://github.com/KeelMatrix/Telemetry/blob/78786f1e612663d7376f9ea254940a4ff0e457be/PRIVACY.md) for the payload, storage, and retention details.

Set `KEELMATRIX_NO_TELEMETRY=1` before invoking the tool to disable telemetry for the process. The shared client also supports repository-local opt-out through `keelmatrix.telemetry.json`, `.env.local`, and `.env`. Process settings take precedence over repository settings. Opt-out also stops delivery of queued events.
