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

# Resolve the caller's path, including symlinks and components before "..".
cd "$work"
mkdir -p actual/inner simple
ln -s actual/inner jump
printf '%s' invalid > requested.json
cp input.json actual/requested.json
printf '%s' retained > outcome.bash
generate jump/../requested.json jump/../outcome.bash
grep -Fq -- "complete -F" actual/outcome.bash
[[ "$(cat outcome.bash)" == retained && "$(cat requested.json)" == invalid ]]
status=0
generate "$work/jump/../requested.json" "$work/jump/../outcome.bash" > /dev/null 2>error.json || status=$?
[[ $status == 4 && "$(cat error.json)" == *'CC_EXISTS'* ]]
printf '%s' replace > actual/outcome.bash
generate "$work/jump/../requested.json" "$work/jump/../outcome.bash" --force
grep -Fq -- "complete -F" actual/outcome.bash
[[ "$(cat outcome.bash)" == retained && "$(cat actual/requested.json)" == "$(cat input.json)" ]]

generate input.json simple/../plain.bash
generate input.json jump/'space output.bash'
generate input.json jump//./another.bash
ln actual/requested.json actual/input-hard.json
ln -s outcome.bash actual/output-link.bash
for arg in missing/../outcome.bash input.json/../outcome.bash \
    jump/../requested.json jump/../input-hard.json jump/../output-link.bash \
    jump/../outcome.bash/ jump/. ; do
    generate-invalid jump/../requested.json "$arg" --force
done
generate-invalid missing/../input.json outcome.bash --force
generate-invalid input.json/../input.json outcome.bash --force
[[ "$(cat outcome.bash)" == retained && "$(cat actual/requested.json)" == "$(cat input.json)" ]]
[[ -L actual/output-link.bash && -z "$(find . -name '.km-completions-*.tmp' -print -quit)" ]]
printf '%s\n' 'Relative, absolute, traversed, and aliased file paths passed'

# Test the built CLI across UTF-8 and JSON string decoding and framing.
printf '%s' kept > diagnostic-output.bash
cp diagnostic-output.bash diagnostic-expected.bash
expect_json() {
    local fixture=$1 pointer=$2 status=0
    printf '%b' "$fixture" > diagnostic-input.json
    generate diagnostic-input.json diagnostic-output.bash --force > diagnostic-stdout 2> diagnostic-stderr || status=$?
    [[ $status == 2 && ! -s diagnostic-stdout ]]
    [[ "$(cat diagnostic-stderr)" == "{\"schemaVersion\":1,\"status\":\"error\",\"code\":\"CC_JSON\",\"jsonPointer\":$pointer}" ]]
    cmp -s diagnostic-expected.bash diagnostic-output.bash
    [[ -z $(find . -name '.km-completions-*.tmp' -print -quit) ]]
}
for bad_text in '\0300\0257' '\0355\0240\0200' '\\uD800'; do
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","description":"é'"$bad_text"'"}}' '"/command/description"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","aliases":["first","'"$bad_text"'"]}}' '"/command/aliases/1"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","private'"$bad_text"'":null}}' '"/command"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","hidden":"'"$bad_text"'"}}' '"/command/hidden"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","aliases":"'"$bad_text"'"}}' '"/command/aliases"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","options":[{"name":"--flag","arguments":[{"arity":{"minimum":"'"$bad_text"'","maximum":1}}]}]}}' '"/command/options/0/arguments/0/arity/minimum"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","commands":[{"name":"leaf","metadata":[{"name":"label","value":"'"$bad_text"'"}]}]}}' '"/command/commands/0/metadata/0/value"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","aliases":[{"private":"'"$bad_text"'"}]}}' '"/command/aliases/0"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","private":{"description":["'"$bad_text"'"]}}}' '"/command"'
    expect_json '{"opencli":"0.1-draft","command":{"private":"plain","description":"'"$bad_text"'","name":"app"}}' '"/command/description"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","description":"'"$bad_text"'","private":false}}' '"/command/description"'
    expect_json '{"opencli":"wrong","command":{"name":"app","hidden":"'"$bad_text"'","description":"'"$bad_text"'"}}' '"/command/hidden"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","description":"'"$bad_text"'","hidden":"'"$bad_text"'"}}' '"/command/description"'
    expect_json '{"opencli":"0.1-draft","command":{"name":"app","hidden":"'"$bad_text"'","description":' null
done
expect_json '\0377\0376{\0000' null
expect_json '\0357\0273{"opencli":"0.1-draft"}' null
expect_json '{"opencli":"0.1-draft","command":{"name":"app","description":"\0300\0257' null
printf '%b' '\0357\0273\0277{"opencli":"0.1-draft","command":{"name":"app","description":"café 😀"}}' > diagnostic-input.json
generate diagnostic-input.json diagnostic-success.bash
[[ -s diagnostic-success.bash ]]
printf '%s\n' 'UTF-8 and escaped-string locations, safe diagnostics, and output preservation passed'
