# KeelMatrix.CliCompletions

![Status: Unreleased](https://img.shields.io/badge/Status-Unreleased-yellow)

Generate a self-contained Bash completion file from a saved Spectre OpenCLI export.

> [!IMPORTANT]
> This project is currently under active development and has not yet
> been released. The NuGet package is not available at this time.
> Installation instructions are provided in anticipation of the first
> public release.

`spectre-scalar-v1` accepts a saved OpenCLI `0.1-draft` export from Spectre.Console.Cli 0.57.2 with case-sensitive names, flags, and single required option values. It excludes optional and variadic values, short option clusters, equals-value syntax, branch positionals, default commands, response files, and dynamic completion. The supported environment is Debian 13 Linux x64 with .NET 10 and GNU Bash 5.2.

## Installation (Coming Soon)

In a directory for the target app, create a local tool manifest if you do not already have one.

```bash
dotnet new tool-manifest
dotnet tool install KeelMatrix.CliCompletions --version 0.1.0
```

## Quick start

Run these commands from the directory with the tool manifest. The example assumes your app is on PATH as `yourapp` and exports that exact executable name.

```bash
yourapp cli opencli > app.opencli.json
dotnet tool run km-completions -- generate --input app.opencli.json --output app.bash --profile spectre-scalar-v1
source ./app.bash
```

For the [sample Spectre app](https://github.com/KeelMatrix/CliCompletions/tree/main/samples/YourApp), type `yourapp repo a` and press Tab twice to see `add` and its alias. Try `yourapp repo add --f` to complete `--format`. Generate again with `--force` to replace the existing script, then source it again to refresh the registration.

## Completion behavior

The script registers the exported root executable and its explicit root aliases. Invoke the target by one of those names. Invocations such as `./yourapp`, `dotnet yourapp.dll`, and arbitrary shell aliases are outside the profile. The script uses Bash builtins and needs no helper executable, target invocation, network, or bash-completion library.

Branch options remain available in descendants, including when Spectre exports `recursive: false`. Hidden options are consumed without being suggested. Hidden commands and their descendants yield no suggestions. Completed leaf positionals are opaque and receive no suggestions themselves. Unknown completed branches and options stop suggestions. `--` ends completion suggestions. Case-sensitive matching follows Spectre's default `CaseSensitivity.All`. The profile selection is an explicit contract with the app's maintainer.

Use Bash's default word breaks and place the cursor at the end of an unquoted word. Use a space between an option and its value. Attached spellings using `=`, `:`, or `@` stop suggestions. Before a subcommand, quote completed option values containing `:`, `=`, or `@`. For example, type `yourapp repo --target 'https://example.test/a' a` before pressing Tab. Unquoted forms can yield no suggestions. Completion inside an unfinished quoted token is outside the supported context.

Completed literal quotes and escapes are interpreted before matching commands and options. A completed `--` ends suggestions, including when quoted. An option-like word in place of a scalar value stops suggestions. Digit-led values such as `-1.5` and completed literals such as `'-1 text'` can be consumed as data. See the [Bash completion profile](https://github.com/KeelMatrix/CliCompletions/blob/main/docs/spectre-scalar-v1.md#bash-completion) for the supported shell context.

The tool suggests declared `acceptedValues` that the pinned tokenizer can consume as scalars. Missing or null choices produce no suggestions. Option spellings must also be usable by that tokenizer to appear in completion. The Spectre exporter does not infer enum choices. The [profile reference](https://github.com/KeelMatrix/CliCompletions/blob/main/docs/spectre-scalar-v1.md) lists the accepted fields, spelling rules, and limits.

## Errors and output

Errors are written to stderr. `--diagnostics json` emits one object with `schemaVersion`, `status`, `code`, and `jsonPointer`. Text is the default and gives specific guidance for argument errors. For example, an option with arity 0..1 fails with `CC_PROFILE`, exit 2, and a pointer to the option argument's arity. Invalid UTF-8 or an undecodable Unicode escape in a known JSON string reports its safe location when the document is framed, even if a field type or profile rule also fails. The previous output remains intact.

| Exit | Meaning |
| --- | --- |
| 0 | Generation, help, or version succeeded |
| 2 | Invalid usage, JSON, version, or profile |
| 3 | Resource limit |
| 4 | Input/output error or destination conflict |
| 130 | Cancelled before commit |

Generation reads and validates the entire input before it touches the destination. Use regular local files and an existing output directory. Linux resolves path components in filesystem order, including symlinks followed by parent traversal. Input and output must refer to different files. The tool refuses output symlinks and requires `--force` to replace a regular file. A successful rename installs the whole script on ordinary local filesystems. See the [file and diagnostic contract](docs/spectre-scalar-v1.md#files-and-diagnostics).

## Privacy and security

After a successful commit, KeelMatrix.Telemetry can store local delivery state and send usage events over HTTPS. Set `KEELMATRIX_NO_TELEMETRY=1` to opt out. See [privacy](https://github.com/KeelMatrix/CliCompletions/blob/main/PRIVACY.md) and [security reporting](https://github.com/KeelMatrix/CliCompletions/blob/main/SECURITY.md).
