#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname -- "$0")/.."
if [[ $# -gt 1 || "${1-}" != "" && "${1-}" != --package ]]; then
    printf '%s\n' 'Usage: bash scripts/validate.sh [--package]' >&2
    exit 2
fi
export KEELMATRIX_NO_TELEMETRY=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export VSTEST_ARTIFACTS_DIRECTORY="$scratch/vstest"
mkdir -p "$VSTEST_ARTIFACTS_DIRECTORY"

step() {
    local start=$SECONDS status=0
    printf '+'
    printf ' %q' "$@"
    printf '\n'
    "$@" || status=$?
    printf 'Exit %d in %ds\n' "$status" "$((SECONDS - start))"
    return "$status"
}

# The tool and its Bash behavior are qualified together on one platform.
. /etc/os-release
[[ "$ID" == debian && "$VERSION_ID" == 13 && "$(uname -m)" == x86_64 ]]
[[ "${BASH_VERSINFO[0]}.${BASH_VERSINFO[1]}" == 5.2 ]]
step dotnet --info
step bash --version
step python3 scripts/repository.py
step python3 tests/release_contract.py
step dotnet restore --locked-mode
step dotnet format --verify-no-changes --no-restore
step dotnet build -c Release --no-restore
step dotnet test -c Release --no-restore --no-build
sample="$PWD/samples/YourApp/bin/Release/net10.0/yourapp"
tool="$PWD/src/KeelMatrix.CliCompletions/bin/Release/net10.0/KeelMatrix.CliCompletions.dll"
step python3 tests/bash_completion.py "$sample" "$tool"
step bash tests/files.sh "$tool" "$scratch"
step python3 scripts/audit.py
if [[ "${1-}" == --package ]]; then
    step bash scripts/package.sh
fi
