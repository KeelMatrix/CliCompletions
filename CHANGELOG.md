# Changelog

User-facing changes for KeelMatrix.CliCompletions.

## [Unreleased]

## [0.1.0] - Planned

### Added

- Generate deterministic, self-contained Bash 5.2 completions from a saved Spectre.Console.Cli 0.57.2 OpenCLI export.
- Complete nested commands, explicit aliases, inherited options, and finite option values. Honor completed literal quoting and the end-of-options marker.
- Report typed input and file diagnostics with safe locations for unreadable JSON strings. Commit generated scripts atomically on ordinary local filesystems.
