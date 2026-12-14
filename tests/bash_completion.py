"""Exercise generated completions with explicit token arrays and real GNU Readline."""

import copy
import json
import os
from pathlib import Path
import pty
import re
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import time


DIRECT_DRIVER = r'''
set -euo pipefail
source "$1"
shift
export LC_ALL=C
shopt -s nocasematch
command=$1
shift
registration=$(complete -p -- "$command")
function_name=$(printf '%s\n' "$registration" | cut -d ' ' -f 3)
COMP_WORDS=("$command" "$@")
COMP_CWORD=$#
COMP_LINE=
"$function_name" "$command" "${COMP_WORDS[COMP_CWORD]}" ""
if (( ${#COMPREPLY[@]} )); then
    printf '%s\n' "${COMPREPLY[@]}"
fi
'''

SIDE_EFFECT_DRIVER = r'''
set -euo pipefail
printf '%s
' KM_EFFECT_BOUNDARY >&2
source "$1"
complete -p yourapp
COMP_WORDS=(yourapp repo add 'https://example.test/x' --f)
COMP_CWORD=4
COMP_LINE=
"$2" yourapp --f ""
[[ "${COMPREPLY[*]}" == --format ]]
'''


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=30, **kwargs)


def generate(tool, input_path, output):
    result = run(*tool, "generate", "--input", input_path, "--output", output,
                 "--profile", "spectre-scalar-v1")
    assert result.stdout.strip() == "Bash completion file generated.", result
    assert not result.stderr, result.stderr
    data = output.read_bytes()
    assert data.startswith(b"# SPDX-License-Identifier: MIT\n") and b"\r" not in data
    return data


def check_arrays(script, cases):
    for tokens, expected in cases:
        found = run("bash", "--noprofile", "--norc", "-c", DIRECT_DRIVER, "test",
                    script, *tokens).stdout.splitlines()
        assert sorted(found) == sorted(expected), (tokens, found, expected)


def read_until(fd, marker):
    result = b""
    deadline = time.monotonic() + 5
    while marker not in result:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise AssertionError(f"Readline timed out waiting for {marker!r}: {result!r}")
        result += os.read(fd, 8192)
    return result


def readline(script, cases):
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.update(PS1="km-test> ", INPUTRC="/dev/null", LC_ALL="C.UTF-8", TERM="dumb")
        os.execvp("bash", ["bash", "--noprofile", "--norc", "-i"])
    try:
        read_until(fd, b"km-test> ")
        names = ["yourapp", "aliasapp"]
        commands = " ".join(shlex.quote(name) for name in names)
        setup = (
            f"source {shlex.quote(str(script))}; "
            "read -r _ _ actual _ <<< \"$(complete -p yourapp)\"; "
            "observe() { \"$actual\" \"$@\"; printf '\\n@@%s@@\\n' "
            "\"$(IFS='|'; printf '%s' \"${COMPREPLY[*]}\")\"; }; "
            "bind -x '\"\\C-x\\C-b\": printf \"\\nBUFFER:%s:%s:END\\n\" \"$READLINE_POINT\" \"$READLINE_LINE\"'; "
            f"complete -F observe -- {commands}; printf '\\n%s\\n' KMINIT\n"
        )
        os.write(fd, setup.encode())
        read_until(fd, b"\r\nKMINIT\r\n")
        for line, expected, *continuation in cases:
            left, separator, right = line.partition("|")
            typed = (left + right).encode().replace(b"\t", b"\x16\t")  # Readline quoted-insert.
            os.write(fd, typed + b"\x02" * len(right) + b"\t")
            output = read_until(fd, b"@@\r\n")
            found = re.findall(rb"@@([^@\r\n]*)@@", output)[-1].decode()
            candidates = [] if not found else found.split("|")
            assert sorted(candidates) == sorted(expected), (line, candidates, expected)
            if separator or not expected:
                os.write(fd, b"\x18\x02")
                buffer = read_until(fd, b":END\r\n")
                point, actual = re.findall(rb"\r\nBUFFER:(\d+):(.*):END\r\n", buffer)[-1]
                if not expected:
                    assert actual.decode() == left + right and int(point) == len(left), (line, actual, point)
                else:
                    assert actual.decode() == left.rsplit(" ", 1)[0] + " " + expected[0] + right, (line, actual)
            if continuation:
                suffix, next_candidates = continuation[0]
                os.write(fd, b"\x18\x02")
                buffer = read_until(fd, b":END\r\n")
                point, actual = re.findall(rb"\r\nBUFFER:(\d+):(.*):END\r\n", buffer)[-1]
                inserted = left.rsplit(" ", 1)[0] + " " + expected[0] + " "
                assert actual.decode() == inserted and int(point) == len(inserted), (line, actual, point)
                os.write(fd, suffix.encode() + b"\t")
                output = read_until(fd, b"@@\r\n")
                found = re.findall(rb"@@([^@\r\n]*)@@", output)[-1].decode()
                assert sorted(found.split("|")) == sorted(next_candidates), (line, suffix, found)
            os.write(fd, b"\x01\x0b")  # Move to start, then clear the line.
    finally:
        os.close(fd)
        os.kill(pid, signal.SIGHUP)
        os.waitpid(pid, 0)


def check_effects(script, tool, exported, work, data):
    function = re.search(rb"^(_km_completions_[0-9a-f]+)\(\) ", data, re.M).group(1).decode()
    trace = work / "bash.trace"
    run("strace", "-f", "-qq", "-o", trace, "-e", "trace=%process,%network,open,openat,creat,rename,unlink,write",
        "bash", "--noprofile", "--norc", "-c", SIDE_EFFECT_DRIVER, "test", script, function)
    records = trace.read_text().splitlines()
    assert sum("execve(" in line for line in records) == 1, records
    boundary = next(index for index, record in enumerate(records) if '"KM_EFFECT_BOUNDARY' in record)
    unexpected = re.compile(r"(clone3?|vfork|fork|socket|connect|sendto|sendmsg|creat|rename|unlink)\(|O_(WRONLY|RDWR|CREAT|TRUNC)")
    assert not [line for line in records[boundary + 1:] if unexpected.search(line)], records

    trace = work / "generator.trace"
    # The shared opt-out stays in effect with an unusable telemetry state path.
    blocked_state = work / "state-file"
    blocked_state.write_text("unavailable")
    env = dict(os.environ, KEELMATRIX_NO_TELEMETRY="1", XDG_STATE_HOME=str(blocked_state))
    result = run("strace", "-f", "-qq", "-o", trace, "-e", "trace=connect,sendto,sendmsg",
                 *tool, "generate", "--input", exported, "--output", work / "no-telemetry.bash",
                 "--profile", "spectre-scalar-v1", env=env)
    assert not result.stderr and "generated." in result.stdout, result
    assert not re.search(r"sa_family=AF_INET6?\b", trace.read_text()), trace.read_text()
    print("Bash side effects and Release telemetry network checks passed")


def check_completed_words(script, sample):
    # A complete Spectre invocation supplies the leaf's required positional.
    # Readline separately checks a prefix before that command or its next option.
    branch_options = ["--target", "-t", "--hidden-value", "-i"]
    leaf_options = [*branch_options, "--format", "-f"]
    invalid = ["--missing", "--verbose", "-v", "-xz", "-", "-.5", "--"]
    values = ["text", "", "-1", "-1.5", "-1e2", "-2ab", "https://example.test/a=b@c", "a b"]
    digit_led = ["-1 text", "-2\ttext"]
    values.extend(digit_led)
    arrays, contexts = [], []
    for branch, options in ((True, branch_options), (False, leaf_options)):
        prefix = ["repo"] if branch else ["repo", "add", "path"]
        current = "a" if branch else "--q"
        for option in options:
            for word in [*invalid, *values]:
                valid = word in values
                cli = [*prefix, option, word, *(["add", "path"] if branch else [])]
                result = subprocess.run([sample, *cli], capture_output=True, timeout=10)
                assert (result.returncode == 0) == valid, (cli, result)
                expected = (["a", "add"] if branch else ["--quiet"]) if valid else []
                tokens = ["yourapp", *prefix, option, word, current]
                arrays.append((tokens, expected))
                spelling = shlex.quote(word)
                if branch and valid and any(delimiter in word for delimiter in ":=@"):
                    spelling = f"'{word}'"
                contexts.append((f"{' '.join(tokens[:-2])} {spelling} {current}", expected))
                if word in digit_led:
                    alias = "r" if branch else "r a path"
                    for literal in (f'"{word}"', word.replace(" ", "\\ ").replace("\t", "\\\t")):
                        contexts.append((f"yourapp {alias} {option} {literal} {current}", expected))
                if not valid:
                    contexts.append((f"{' '.join(tokens[:-2])} '{word}' {current}", []))
    for option in ("--", "--bogus", "-vv", "-"):
        for word in (option, f'"{option}"', f"'{option}'", "\\" + option):
            contexts.append((f"yourapp repo add path {word} --q", []))
    contexts.extend([
        ("yourapp 'repo' a", ["a", "add"]),
        ("yourapp re'po' a", ["a", "add"]),
        ("yourapp re\\po a", ["a", "add"]),
        ('yourapp repo "--target" value a', ["a", "add"]),
        ("yourapp repo --tar'get' value a", ["a", "add"]),
        ("yourapp repo \\--target value a", ["a", "add"]),
        ("yourapp repo --target a\\ b a", ["a", "add"]),
        ("yourapp repo add -1.5 --q", ["--quiet"]),
        ("yourapp repo add path:--bogus --q", ["--quiet"]),
        ("yourapp repo add path --target https://example.test/:--bogus --q", ["--quiet"]),
        ("yourapp repo add path:--q", []),
    ])
    positionals = ["-1.5", *digit_led]
    for word in positionals:
        run(sample, "r", "a", word, "--quiet")
        arrays.append((["yourapp", "r", "a", word, "--q"], ["--quiet"]))
        for literal in (shlex.quote(word), f'"{word}"', word.replace(" ", "\\ ").replace("\t", "\\\t")):
            contexts.append((f"yourapp r a {literal} --q", ["--quiet"]))
    contexts.extend([
        ("yourapp repo '-1 text' a", []),
        ("yourapp repo --target -1 text a", []),
    ])
    for delimiter in "=:@":
        for spelling in ("--target", "'--target'", "\\--target", "--tar'get'"):
            contexts.extend([
                (f"yourapp repo {spelling}{delimiter}yes a", []),
                (f"yourapp repo {spelling} '{delimiter}yes' a", ["a", "add"]),
            ])
    check_arrays(script, arrays)
    readline(script, contexts)
    print(f"{len(arrays)} pinned Spectre arguments, {len(arrays)} direct arrays and "
          f"{len(contexts)} completed-word Readline contexts passed")


def test(tool, sample, work):
    exported = work / "app.opencli.json"
    exported.write_text(run(str(sample), "cli", "opencli").stdout)
    for invocation in [
        ("r", "--debug", "--target", "hello world", "a", "https://example.test/x", "--verbose"),
        ("repo", "add", "path with spaces", "--target", "https://example.test/x", "-v"),
        ("repo", "--verbose", "add", "path", "-f", "json", "--quiet"),
    ]:
        run(str(sample), *invocation)

    direct = work / "direct.bash"
    direct_bytes = generate(tool, exported, direct)
    assert direct_bytes == generate(tool, exported, work / "repeat.bash")
    check_completed_words(direct, sample)
    visible = {"--target", "--verbose", "--format", "--quiet", "-f", "-t", "-v"}
    check_arrays(direct, [
        (["yourapp", ""], ["repo", "r", "status"]),
        (["yourapp", "r"], ["repo", "r"]),
        (["yourapp", "repo", ""], ["a", "add"]),
        (["yourapp", "r", "a"], ["a", "add"]),
        (["yourapp", "repo", "--"], ["--target", "--verbose"]),
        (["yourapp", "repo", "--debug", "a"], ["add", "a"]),
        (["yourapp", "repo", "-v", "a"], ["add", "a"]),
        (["yourapp", "repo", "--target", "url", "a"], ["add", "a"]),
        (["yourapp", "r", "a", "-"], visible),
        (["yourapp", "repo", "add", "some path", "--q"], ["--quiet"]),
        (["yourapp", "repo", "add", "https://example.test/x", "--v"], ["--verbose"]),
        (["yourapp", "repo", "add", "--target", "some path", "--q"], ["--quiet"]),
        (["yourapp", "repo", "add", "--debug", "--q"], ["--quiet"]),
        (["yourapp", "repo", "add", "--format", ""], []),
        (["yourapp", "repo", "add", "-f", "j"], []),
        (["yourapp", "repo", "add", "--format", "json", "--q"], ["--quiet"]),
        (["yourapp", "status", "--"], []),
        (["yourapp", "repo", "hidden", "--"], []),
        (["yourapp", "repo", "unknown", "--"], []),
        (["yourapp", "repo", "add", "--", "--"], []),
    ])

    baseline = json.loads(exported.read_text())
    repo = baseline["command"]["commands"][0]
    for command in repo["commands"]:
        command["options"][0]["arguments"][0]["acceptedValues"] = None
    null_input = work / "null.json"
    null_input.write_text(json.dumps(baseline))
    assert direct_bytes == generate(tool, null_input, work / "null.bash")

    model = copy.deepcopy(baseline)
    root = model["command"]
    root["aliases"] = ["aliasapp", "YourApp"]
    root["description"] = "Ignored punctuation: ' \" $ ( ) ; | < >"
    root["options"] = [{"name": "--global"}, {"name": "--internal", "hidden": True}]
    repo = root["commands"][0]
    target = next(option for option in repo["options"] if option["name"] == "--target")
    unusable = ["--missing", "--verbose", "-v", "-xz", "-", "-.5", "--"]
    target["arguments"][0]["acceptedValues"] = ["plain", "-1", "-2ab", *unusable]
    # The approved document spelling grammar includes entries that the pinned
    # tokenizer cannot read as option names. Preserve data acceptance.
    target["aliases"].extend(["-1", "--1name", "--x"])
    for spelling in ("-1", "--1name", "--x"):
        result = subprocess.run([sample, "r", spelling, "plain", "a", "path"], capture_output=True, timeout=10)
        assert result.returncode != 0, (spelling, result)
    for value in ["plain", "-1", "-2ab", *unusable]:
        result = subprocess.run([sample, "r", "-t", value, "a", "path"], capture_output=True, timeout=10)
        assert (result.returncode == 0) == (value not in unusable), (value, result)
    hidden_value = next(option for option in repo["options"] if option["name"] == "--hidden-value")
    hidden_value["arguments"][0]["acceptedValues"] = ["private"]
    repo["commands"][0]["options"][0]["arguments"][0]["acceptedValues"] = [
        "json", "jsonl", "csv", "json", "_list", "a+b/c,d-e.1"
    ]
    enriched = work / "enriched.json"
    enriched.write_text(json.dumps(model))
    script = work / "enriched.bash"
    assert b"Ignored punctuation" not in generate(tool, enriched, script)
    check_arrays(script, [
        (["aliasapp", ""], ["r", "repo", "status"]),
        (["YourApp", "r", "a", "--g"], ["--global"]),
        (["yourapp", "--global", "repo", "a", "--v"], ["--verbose"]),
        (["yourapp", "--internal", "repo", "a", "--g"], ["--global"]),
        (["yourapp", "r", "--hidden-value", "private", "a"], ["add", "a"]),
        (["yourapp", "r", "a", "--format", "j"], ["json", "jsonl"]),
        (["yourapp", "r", "a", "-f", "c"], ["csv"]),
        (["yourapp", "r", "a", "-f", "a+"], ["a+b/c,d-e.1"]),
        (["yourapp", "r", "a", "--format", "JSON"], []),
        (["yourapp", "r", "a", "--format", "json", "--g"], ["--global"]),
    ])

    check_arrays(script, [(tokens, []) for tokens in [
        ["yourapp", "REPO", "a"], ["yourapp", "r", "--VERBOSE", "a"],
        ["yourapp", "r", "add", "-vv", "--g"], ["yourapp", "r", "--target=x", "a"],
        ["yourapp", "r", "--missing", "a"], ["yourapp", "r", "a", "--missing", "--g"],
        ["yourapp", "r", "hidden", "--g"], ["yourapp", "r", "a", "--hidden-value", "p"],
        ["yourapp", "r", "a", "--", "--g"],
        ["yourapp", "r", "--target", "--", "a"],
        ["yourapp", "r", "a", "--format", "unlisted"],
    ]])

    readline_cases = [
        ("yourapp r -t ", ["plain", "-1", "-2ab"]),
        ("yourapp r --target -", ["-1", "-2ab"]),
        ("yourapp r --target --", []),
        ("yourapp r --target -v", []),
        ("yourapp r --target -x", []),
        ("yourapp r --target -.", []),
        ("yourapp r -1", []),
        ("yourapp r --1", []),
        ("yourapp r --x", []),
        ("yourapp r -t pl", ["plain"], ("a", ["a", "add"])),
        ("yourapp r -t -1", ["-1"], ("a", ["a", "add"])),
        ("yourapp r a path --target -2", ["-2ab"], ("--q", ["--quiet"])),
        ("yourapp r a --q", ["--quiet"]),
        ("aliasapp --global r --debug a --v", ["--verbose"]),
        ("yourapp repo --target 'https://example.test/a=b@c' a", ["a", "add"]),
        ('yourapp repo --target "a b" a', ["a", "add"]),
        ("yourapp repo add 'a b' --quiet https://example.test/x --v", ["--verbose"]),
        ("yourapp repo add -f j", ["json", "jsonl"]),
        ("yourapp repo --target https://example.test/x a", []),
        ("yourapp repo --target=a a", []),
        ("yourapp repo add --quiet=a --v", []),
        ("yourapp repo add --format=", []),
        ("yourapp repo add --format -- --v", []),
        ("yourapp repo add -- --v", []),
        ("./yourapp repo add --q", []),
        ("yourapp re|po", []),
        ("aliasapp repo a|dd", []),
        ("yourapp repo add --qui|et", []),
        ("yourapp repo add --qu|ZZ", []),
        ("yourapp repo add -f j|unk", []),
        ("yourapp repo add -f cs|ZZ", []),
        ("yourapp repo add \u03bb --q|uiet", []),
        ("yourapp repo add --q|:suffix", []),
        ("yourapp repo add --q| --format json", ["--quiet"]),
    ]
    for delimiter in "=:@":
        for prefix, suffix in (
            ("yourapp repo add --quiet", "--v"),
            ("yourapp repo add -f", "--v"),
            ("yourapp repo add --format", "--v"),
            ("yourapp repo add --debug", "--v"),
            ("yourapp repo add 'a b' --debug", "--v"),
            ("yourapp repo add one\\\\ two -v", "--q"),
            ("true; KM_TEST=yes aliasapp repo add \u03bb -v", "--q"),
        ):
            candidate = "--quiet" if suffix == "--q" else "--verbose"
            readline_cases.extend([
                (f"{prefix}{delimiter}yes {suffix}", []),
                (f"{prefix} {delimiter}yes {suffix}", [candidate]),
            ])
        readline_cases.extend([
            (f"yourapp repo --target{delimiter}yes a", []),
            (f"yourapp repo --target '{delimiter}yes' a", ["a", "add"]),
            (f"yourapp repo add --quiet{delimiter}|--v", []),
        ])
    readline(script, readline_cases)
    # The two root names have separate function identities even when their subtrees agree.
    root["name"] = "otherapp"
    root["aliases"] = []
    enriched.write_text(json.dumps(model))
    alternate = work / "alternate.bash"
    other_bytes = generate(tool, enriched, alternate)
    assert re.search(rb"^_km_completions_[0-9a-f]+", direct_bytes, re.M).group() != \
        re.search(rb"^_km_completions_[0-9a-f]+", other_bytes, re.M).group()
    run("bash", "--noprofile", "--norc", "-ec", 'source "$1"; source "$2"; complete -p yourapp otherapp',
        "test", direct, alternate)
    check_effects(direct, tool, exported, work, direct_bytes)
    print(f"41 token-array cases and {len(readline_cases)} Readline contexts passed")


if __name__ == "__main__":
    sample = Path(sys.argv[1]).resolve()
    tool = ["dotnet", str(Path(sys.argv[2]).resolve())]
    with tempfile.TemporaryDirectory(prefix="km-completions-shell-") as directory:
        test(tool, sample, Path(directory))
