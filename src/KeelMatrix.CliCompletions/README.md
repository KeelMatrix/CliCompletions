# KeelMatrix.CliCompletions

![Status: Unreleased](https://img.shields.io/badge/Status-Unreleased-yellow)

Generate a Bash completion file for your Spectre.Console.Cli application from a saved OpenCLI export. Ship or source the resulting file directly. It runs with Bash builtins.

> This project is currently under active development and has not yet been released. The installation command is for the forthcoming NuGet package.

## Installation (Coming Soon)

Use Debian 13 Linux x64, .NET 10, and GNU Bash 5.2. Create the tool manifest in the directory where you want to keep the completion file if you do not already have one.

```bash
dotnet new tool-manifest
dotnet tool install KeelMatrix.CliCompletions --version 0.1.0
```

## Quick start

With your Spectre.Console.Cli 0.57.2 application on PATH as `yourapp`, run these commands from the directory with the tool manifest.

```bash
yourapp cli opencli > app.opencli.json
dotnet tool run km-completions -- generate --input app.opencli.json --output app.bash --profile spectre-scalar-v1
source ./app.bash
```

Try `yourapp repo add --q` and press Tab with the [sample app](https://github.com/KeelMatrix/CliCompletions/tree/main/samples/YourApp). To refresh an existing script, generate again with `--force` and source it.

## Supported profile

`spectre-scalar-v1` accepts OpenCLI `0.1-draft` with case-sensitive names and options with zero or one required value. The script completes commands, explicit aliases, inherited options, and declared finite choices that the pinned tokenizer can consume. Use the exported executable name, default word breaks, and the end of an unquoted word. Separate an option and its value with a space. Before a subcommand, quote completed values containing `:`, `=`, or `@`. Optional and variadic values, clustered options, default commands, branch positionals, response files, and dynamic completion are outside the profile.

Completed literal quotes and escapes are interpreted before matching. A completed `--`, including when quoted, stops suggestions. Digit-led values such as `-1.5` and completed literals such as `'-1 text'` can be consumed as data. See the [Bash completion profile](https://github.com/KeelMatrix/CliCompletions/blob/main/docs/spectre-scalar-v1.md#bash-completion).

Use local files and an existing output directory. Input and output must refer to different files. Errors go to stderr with specific argument guidance in text mode and a stable code and safe location in JSON mode. Known JSON strings that fail UTF-8 or Unicode escape decoding retain their location when the document is framed, even if a field type or profile rule also fails. See the [profile reference](https://github.com/KeelMatrix/CliCompletions/blob/main/docs/spectre-scalar-v1.md#document-shape) and [file and diagnostic contract](https://github.com/KeelMatrix/CliCompletions/blob/main/docs/spectre-scalar-v1.md#files-and-diagnostics).

See the [privacy notice](https://github.com/KeelMatrix/CliCompletions/blob/main/PRIVACY.md) for enabled telemetry and opt-out. Report vulnerabilities through the [security policy](https://github.com/KeelMatrix/CliCompletions/blob/main/SECURITY.md).
