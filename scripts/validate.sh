#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname -- "$0")/.."
package_args=()
case "${1-}:$#" in
    :0|--package:1) ;;
    --pre-icon:1)
        if [[ -n "${RELEASE_TAG-}" || -e icon.png || -L icon.png ]]; then
            printf '%s\n' 'Pre-icon validation requires an untagged build with no package icon.' >&2
            exit 2
        fi
        printf '%s\n' 'Pre-icon validation: development package and consumer smoke.'
        package_args+=(--without-icon)
        ;;
    *) printf '%s\n' 'Usage: bash scripts/validate.sh [--package|--pre-icon]' >&2; exit 2 ;;
esac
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
step python3 tests/package_icon.py
step dotnet restore --locked-mode
step dotnet format --verify-no-changes --no-restore
step dotnet build -c Release --no-restore
step dotnet test -c Release --no-restore --no-build
sample="$PWD/samples/YourApp/bin/Release/net10.0/yourapp"
tool="$PWD/src/KeelMatrix.CliCompletions/bin/Release/net10.0/KeelMatrix.CliCompletions.dll"
step python3 tests/bash_completion.py "$sample" "$tool"
step bash tests/files.sh "$tool" "$scratch"
step python3 scripts/audit.py
if (( $# )); then
    step bash scripts/package.sh "${package_args[@]}"
fi
