#!/usr/bin/env bash
set -euo pipefail
tool=$1
work=$2
generate() {
    dotnet "$tool" generate --input "$1" --output "$2" --profile spectre-scalar-v1 \
        --diagnostics json "${@:3}"
}

printf '%s' '{"opencli":"0.1-draft","command":{"name":"safe"}}' > "$work/input.json"
printf '%s' prior > "$work/output.bash"
mkfifo "$work/pipe"
ln "$work/input.json" "$work/hard-link.json"
mkdir "$work/real"
ln -s "$work/real" "$work/alias"
cp "$work/input.json" "$work/real/one.json"

# Bash functions are not subprocess commands. Bound the actual generator for special files.
export tool
export -f generate
generate-invalid() {
    local status=0 diagnostics
    diagnostics=$(timeout 10 bash -c 'generate "$@"' probe "$@" 2>&1) || status=$?
    [[ $status == 4 && $diagnostics == '{"schemaVersion":1,"status":"error","code":"CC_IO","jsonPointer":null}' ]]
}
generate-invalid "$work/pipe" "$work/output.bash" --force
generate-invalid "$work/input.json" "$work/pipe" --force
generate-invalid /dev/null "$work/output.bash" --force
generate-invalid "$work/input.json" "$work/hard-link.json" --force
generate-invalid "$work/real/one.json" "$work/alias/one.json" --force
[[ "$(cat "$work/output.bash")" == prior && -p "$work/pipe" ]]
printf '%s\n' 'FIFO, device, hard-link, and aliased-directory boundaries passed'
