#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."

mode=--package
artifact_mount=()
if [[ $# == 1 && "$1" == --pre-icon && -z "${RELEASE_TAG-}" ]]; then
    mode=--pre-icon
elif (( $# )); then
    printf '%s\n' 'Usage: bash scripts/workflow.sh [--pre-icon] (no option for a tagged release)' >&2
    exit 2
fi
if [[ ! -d .git || -L .git ]]; then
    printf '%s\n' 'Validate from a full Git clone with its own .git directory.' >&2
    exit 1
fi
expected_commit=$(git rev-parse --verify HEAD^{commit})
image=clicompletions-validation:local
if [[ "$mode" == --package ]]; then
    artifact_dir="$PWD/artifacts/packages"
    mkdir -p -- "$artifact_dir"
    artifact_mount=(--mount "type=bind,source=$artifact_dir,target=/results" -e PACKAGE_OUTPUT=/results)
fi
docker build -f build/validation.Dockerfile -t "$image" build
docker run --rm \
    --mount "type=bind,source=$PWD,target=/checkout,readonly" \
    "${artifact_mount[@]}" -e RELEASE_TAG \
    "$image" bash -euo pipefail -c '
        mkdir /work
        (cd /checkout && tar --exclude=bin --exclude=obj --exclude=artifacts -cf - .) |
            tar --no-same-owner -xf - -C /work
        cd /work
        commit=$(git rev-parse --verify HEAD^{commit})
        if [[ "$commit" != "$1" ]]; then
            printf "Expected checkout %s, staged %s\n" "$1" "$commit" >&2
            exit 1
        fi
        printf "Validating checkout %s\n" "$commit"
        if [[ -n "${RELEASE_TAG-}" ]]; then
            python3 scripts/validate_release.py "$RELEASE_TAG"
        fi
        bash scripts/validate.sh "$2"
    ' validate "$expected_commit" "$mode"
