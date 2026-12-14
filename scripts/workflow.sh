#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
image=clicompletions-validation:local
artifact_dir="$PWD/artifacts/packages"
mkdir -p -- "$artifact_dir"
docker build -f build/validation.Dockerfile -t "$image" build
docker run --rm \
    --mount "type=bind,source=$PWD,target=/checkout,readonly" \
    --mount "type=bind,source=$artifact_dir,target=/results" \
    -e RELEASE_TAG -e PACKAGE_OUTPUT=/results \
    "$image" bash -euo pipefail -c '
        mkdir /work
        (cd /checkout && tar --exclude=bin --exclude=obj --exclude=artifacts -cf - .) | tar -xf - -C /work
        cd /work
        if [[ -n "${RELEASE_TAG-}" ]]; then
            python3 scripts/validate_release.py "$RELEASE_TAG"
        fi
        bash scripts/validate.sh --package
    '
