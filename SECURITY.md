# Security Policy

## Reporting a vulnerability

Email vulnerabilities privately to [keelmatrix@gmail.com](mailto:keelmatrix@gmail.com). Do not report vulnerabilities in public GitHub issues. Include the affected version, observed impact, and a minimal reproduction with sensitive data removed. Use [GitHub issues](https://github.com/KeelMatrix/CliCompletions/issues) for ordinary bugs.

## Supported versions

Security updates apply to maintained 0.1.x releases.

## Input and output

The tool accepts untrusted local JSON under the [fixed scalar profile and limits](docs/spectre-scalar-v1.md). It emits validated command, option, and choice literals as quoted data. The script uses Bash builtins and never invokes the target application or another process, uses the network, writes files, or sends telemetry.

The tool writes a complete script to a unique sibling temporary file and commits it by rename in the same resolved directory. Use caller-controlled directories on ordinary local filesystems. The file contract excludes hostile directory races and crash-durability guarantees. Diagnostics use stable codes. Once JSON is framed, string decoding errors identify the known field, array item, or nearest schema parent before profile validation. They exclude supplied values, paths, and exception text.

The shared [telemetry controls](PRIVACY.md) apply to the generator after a successful commit.
