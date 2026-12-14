# Spectre scalar profile

Use a saved Spectre.Console.Cli 0.57.2 OpenCLI export and explicitly select `--profile spectre-scalar-v1`. Matching is ordinal and case-sensitive. The profile models the producer's default case-sensitive scalar grammar.

## Document shape

JSON uses strict UTF-8 and may start with a UTF-8 BOM. Comments, trailing commas, duplicate properties, unknown structural fields, null array elements, and conflicting spellings are refused. A document needs `opencli: "0.1-draft"` and one root `command` object with a valid name.

| Object | Allowed fields |
| --- | --- |
| Document | `opencli`, `command`, `info` |
| Info | `title`, `version`, `description` |
| Command | `name`, `aliases`, `commands`, `options`, `arguments`, `description`, `hidden`, `examples`, `metadata` |
| Option | `name`, `aliases`, `arguments`, `description`, `hidden`, `recursive`, `required`, `group`, `metadata` |
| Argument | `name`, `arity`, `acceptedValues`, `required`, `hidden`, `description`, `group`, `metadata` |
| Arity | `minimum`, `maximum` |
| Metadata entry | `name`, `value` |

Optional arrays can be absent or null. Booleans can be absent or null. Hidden and recursive default to false. Descriptive fields and metadata scalars are strings or null. Examples are strings. Info, examples, descriptive fields, metadata, and `recursive` do not affect generation.

- Root and command spellings match `[A-Za-z0-9][A-Za-z0-9_.-]{0,63}`. The same rules apply to aliases.
- Long option spellings match `--[A-Za-z0-9][A-Za-z0-9-]{0,62}`. Short spellings match `-[A-Za-z0-9]`. The same rules apply to aliases.
- Options take zero arguments or one required argument with integer arity `1..1`. Leaf positionals also require arity `1..1`. A command with children cannot declare positional arguments.
- Declared option choices come from `acceptedValues` strings matching `[A-Za-z0-9._/+,-]+`, up to 256 characters. Repeated values collapse ordinally. Spectre's regular export typically has no choices. Positionals receive no suggestions. The Bash rules below determine which declared options and choices can be offered.
- Sibling command spellings must be distinct. Option spellings must be distinct across the entire effective scope of a command, including inherited options and hidden spellings.

## Bash completion

Use Bash 5.2 with default word breaks and the cursor at the end of an unquoted word. Invoke the target by its exported name or an explicit root alias. Separate options from values with whitespace. Quote completed scalar values containing `:`, `=`, or `@` before a subcommand. An attached spelling such as `--format=json` stops suggestions.

The script recognizes ordinary single quotes, double quotes, and backslash escapes in completed literal words. For example, `'repo'` follows the same command as `repo`, and a completed `"--"` terminates suggestions. A completed unknown option, short cluster, or lone dash stops suggestions even when a scalar value is expected. A dash followed by an ASCII digit can be scalar or leaf positional data. For example, quoting or escaping the blank in `-1 text` keeps it in one completed word. Other completed leaf positionals are opaque.

For a visible option awaiting a scalar, the script offers only declared choices that can be consumed as a scalar. For example, `-1.5` is a candidate, while `--other`, `-xz`, `-`, and `--` are option-like words. The document spelling rules also allow entries that the pinned tokenizer cannot use as options. The script excludes digit-leading option spellings such as `-1` and `--1name`, and single-letter long spellings such as `--x`. Other spellings for the same option remain available.

The script declines completion when it cannot establish the completed word literally, including shell expansions, or when completing a fragment would change an existing word's suffix. An unfinished quoted current word is outside the supported context.

The generated script is UTF-8 without BOM, uses LF, and emits a canonical ordinal model with no timestamps or filesystem paths. A second script for the same root replaces its registration when sourced. Scripts for different executables can coexist.

## Limits

| Resource | Maximum |
| --- | ---: |
| Input bytes | 8 MiB |
| Nested JSON containers | 96 |
| Command depth, counting the root | 32 |
| Commands, including hidden nodes and root | 2,000 |
| Option spellings and aliases before inheritance | 20,000 |
| Effective option spellings summed across command nodes | 100,000 |
| Declared choices across the document | 20,000 |
| Declared choices per option | 1,024 |
| UTF-8 bytes per ignored descriptive or metadata string | 1 MiB |
| Generated script bytes | 16 MiB |

## Files and diagnostics

Use explicit local paths. Linux resolves the supplied path components in filesystem order. A missing intermediate directory fails, even if the next component is a parent traversal. The tool reads one regular input file and then builds the complete script before creating a uniquely named sibling temporary file. It refuses a destination symlink, a non-regular destination, a missing output directory, and an output that resolves to the same file as the input. Without `--force`, concurrent writers cannot overwrite a destination created by another writer. With `--force`, a successful same-directory rename replaces the prior file as one operation. Cancellation before rename preserves the prior destination and removes the owned temporary file. Completion after rename reports success. These guarantees apply to ordinary local filesystems in caller-controlled directories. They exclude crash durability, network-filesystem transactions, and hostile directory races.

The tool writes a fixed text success line to stdout. Errors go to stderr. Text usage errors identify the missing, duplicate, conflicting, unrecognized, or invalid argument without echoing supplied values. `--diagnostics json` writes one object with schema version 1, status `error`, a stable code, and `jsonPointer`. If a framed JSON string at a known field or array item contains invalid UTF-8 or an undecodable Unicode escape, the pointer identifies that location. An unreadable key or malformed string under an unknown key uses the nearest schema-known parent. Once the document is framed within the JSON depth limit, the first decoding failure in document order is reported before field type or other profile validation. Errors without reliable input structure, such as a malformed document prefix or a truncated JSON token, have a null pointer. User values, file paths, and exception text are excluded.

| Code | Exit | Meaning |
| --- | ---: | --- |
| `CC_USAGE` | 2 | Invalid command or flag combination |
| `CC_JSON` | 2 | Invalid UTF-8 or JSON, including duplicate keys |
| `CC_VERSION` | 2 | Unsupported OpenCLI version |
| `CC_PROFILE` | 2 | Field, spelling, or structure outside the profile |
| `CC_AMBIGUOUS` | 2 | Colliding command or option spellings |
| `CC_LIMIT` | 3 | Fixed resource limit exceeded |
| `CC_EXISTS` | 4 | Existing regular destination without `--force` |
| `CC_IO` | 4 | Input/output failure, including unsupported file types |
| `CC_CANCELLED` | 130 | Cancelled before output commit |

## Compatibility

The profile ID `spectre-scalar-v1` fixes the accepted Spectre producer, OpenCLI draft, field grammar, defaults, and completion behavior above. Existing accepted exports and safe diagnostic locations are compatibility cases. JSON error readers can rely on the four fields and stable code meanings in schema version 1. Text guidance can change without a schema revision. Regenerate and source scripts after upgrading the generator to pick up compatible corrections. Generated scripts have no dependency on the installed tool.

Use a new profile ID for incompatible changes to the accepted grammar or completion semantics, and a new diagnostic schema version for incompatible changes to the error shape or code meanings. Record version changes in the changelog before release. See the [contributor checks](../CONTRIBUTING.md) for the preserved cases.
