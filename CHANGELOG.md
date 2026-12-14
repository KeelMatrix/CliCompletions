# Changelog

User-facing changes for KeelMatrix.CliCompletions.

## [Unreleased]

## [0.1.0] - Planned

### Added

- Generate deterministic, self-contained Bash 5.2 completions from a saved Spectre.Console.Cli 0.57.2 OpenCLI export.
- Complete nested commands, explicit aliases, inherited options, and declared option values that Spectre can consume. Honor completed literal quoting, including digit-led scalar data with spaces, and the end-of-options marker.
- Report typed input and file diagnostics with safe locations for unreadable JSON strings, including when the framed document also violates a profile rule. Commit generated scripts atomically on ordinary local filesystems.
