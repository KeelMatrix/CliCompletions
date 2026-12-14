"""Exercise the publication gate against finalized and incomplete release fixtures."""

from base64 import b64decode
from datetime import date, timedelta
from io import BytesIO
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inspect_package as package
import validate_release as release


VERSION = "0.1.0"
TAG = "v" + VERSION
INSTALL = "dotnet tool install KeelMatrix.CliCompletions --version 0.1.0"
MANIFEST = "dotnet new tool-manifest"
WRONG = INSTALL.replace(VERSION, "0.1.1")
BLOCK = f"```bash\n{INSTALL}\n```\n"
README = f"## Install\n\nInstall the tool from NuGet.\n\n{BLOCK}"
NOTES = "### Added\n\n- Generate a completion file."
CHANGELOG = f"## [0.1.0] - 2026-01-01\n\n{NOTES}\n"
GUIDES = (release.ROOT / "README.md", release.PACKAGE_README)


def shipping_guide(source, finalized):
    guide = source.read_text(encoding="utf-8")
    if not finalized:
        return guide
    paragraphs = guide.split("\n\n")
    return "\n\n".join(paragraph for paragraph in paragraphs
                       if not any(marker in paragraph for marker in release.README_MARKERS[:2])).replace(
                           "## Installation (Coming Soon)", "## Install", 1)


def grammar_cases():
    command = "dotnet tool install"
    project = "KeelMatrix.CliCompletions"
    other = "Example.Tool"
    second_installs = (
        ("unrelated", f"{other} --version 1.2.3", True),
        ("project correct version", f"{project} --version {VERSION}", False),
        ("project conflicting version", f"{project} --version 0.1.1", False),
        ("project omitted version", project, False),
    )
    separator_prefixes = (
        ("bare operand", other),
        ("quoted operand", f'"{other}"'),
        ("bare separate value", f"{other} --version 1.2.3"),
        ("quoted separate value", f'{other} --version "1.2.3"'),
        ("bare attached value", f"{other} --version=1.2.3"),
        ("quoted attached value", f'{other} --version="1.2.3"'),
        ("bare source URL", f"{other} --add-source https://example.test/feed"),
        ("quoted source URL with semicolon", f'{other} --source="https://example.test/feed;variant"'),
    )
    for first_name, first in separator_prefixes:
        for space_name, space in (("joined", ""), ("space", " "), ("tab", "\t"), ("wrap", "\n")):
            for second_name, second, passes in second_installs:
                yield (f"separator {first_name}, {space_name}, {second_name}",
                       f"Run {command} {first};{space}{command} {second}.", passes)

    for operand, passes in ((other, True), (project, False)):
        head, tail = operand.split(".", 1)
        for name, argument, literal_operand in (
            ("bare", operand, True),
            ("double quoted", f'"{operand}"', True),
            ("single quoted", f"'{operand}'", True),
            ("curly quoted", f"“{operand}”", True),
            ("bare then quote", f'{head}."{tail}"', False),
            ("quote then bare", f'"{head}".{tail}', False),
            ("two adjacent quotes", f'"{head}."\'{tail}\'', False),
            ("unclosed quote", f'"{operand}', False),
        ):
            yield f"operand {operand} {name}", f"Run {command} {argument}.", passes and literal_operand

    option_forms = (
        ("separate bare", "--version 1.2.3", True),
        ("separate quoted", '--version "1.2.3"', True),
        ("equals bare", "--version=1.2.3", True),
        ("equals quoted", '--version="1.2.3"', True),
        ("colon bare", "--version:1.2.3", True),
        ("colon quoted", "--version:‘1.2.3’", True),
        ("quoted option and value", '"--tool-path=my tools"', True),
        ("separate dot path", "--tool-path .", True),
        ("attached dot path", "--tool-path=.", True),
        ("separate empty quoted", '--version ""', False),
        ("equals empty", "--version=", False),
        ("equals empty quoted", '--version=""', False),
        ("colon empty", "--version:", False),
        ("colon empty quoted", "--version:‘’", False),
        ("separate missing before option", "--version --local", False),
        ("separate missing before terminator", "--version --", False),
        ("separate missing before separator", "--version;dotnet tool install Other.Tool", False),
        ("separate missing before invocation", "--version dotnet tool install Other.Tool", False),
        ("separate bare then quote", '--version 1."2.3"', False),
        ("separate quote then bare", '--version "1."2.3', False),
        ("attached bare then quote", '--version=1."2.3"', False),
        ("attached quote then bare", '--version="1."2.3', False),
        ("unknown", "--unrecognized", False),
        ("option name bare then quote", '--ver"sion" 1.2.3', False),
        ("option name quote then bare", '"--ver"sion 1.2.3', False),
        ("option name with empty quote prefix", '""--version 1.2.3', False),
    )
    for name, option, passes in option_forms:
        yield f"option before operand, {name}", f"Run {command} {option} {other}.", passes
        punctuation = "" if option.endswith(("=", ":", ".")) else "."
        yield f"option after operand, {name}", f"Run {command} {other} {option}{punctuation}", passes
    yield "value missing at paragraph end", f"Run {command} {other} --version", False
    yield "value and operand missing at paragraph end", f"Run {command} --version", False

    for name, boolean, passes in (
        ("omitted", "--create-manifest-if-needed", True),
        ("separate false", "--create-manifest-if-needed false", True),
        ("separate quoted true", '--create-manifest-if-needed "true"', True),
        ("attached false", "--create-manifest-if-needed=false", True),
        ("attached quoted true", "--create-manifest-if-needed:‘true’", True),
        ("attached invalid", "--create-manifest-if-needed=maybe", False),
        ("attached empty", '--create-manifest-if-needed=""', False),
        ("separate mixed quotes", '--create-manifest-if-needed fa"lse"', False),
    ):
        yield f"Boolean before operand, {name}", f"Run {command} {boolean} {other}.", passes
        yield f"Boolean after operand, {name}", f"Run {command} {other} {boolean}.", passes
    for name, arguments, passes in (
        ("leading", f"-- {other}", True),
        ("trailing", f"{other} --", True),
        ("leading with flags and Boolean", f"--local --create-manifest-if-needed true -- {other}", True),
        ("leading followed by project", f"-- {project}", False),
        ("leading and no operand", "--", False),
        ("leading followed by an option", f"-- --local {other}", False),
        ("trailing followed by an option", f"{other} -- --version 1.2.3", False),
        ("repeated", f"-- -- {other}", False),
        ("leading then unrelated invocation", f"-- {other};{command} Other.Tool", True),
        ("trailing then unrelated invocation", f"{other} --;{command} Other.Tool", True),
        ("leading then competing invocation", f"-- {other};{command} {project}", False),
        ("trailing then competing invocation", f"{other} --;{command} {project}", False),
    ):
        yield f"terminator {name}", f"Run {command} {arguments}.", passes

    yield "quoted full unrelated invocation", f'Run "{command} --version 1.2.3 {other}".', True
    yield "quoted full invocation followed by an option", f'Run "{command} {other}" --version.', False
    yield "quoted full invocation missing value", f'Run "{command} {other} --version".', False
    yield "quoted full invocation with extra operand", f'Run "{command} {other} {project}".', False
    yield "absent operand", f"Run {command}", False
    yield "absent operand before separator", f"Run {command};{command} {other}.", False


def required_value_boundary_cases():
    command = "dotnet tool install"
    other = "Example.Tool"
    project = "KeelMatrix.CliCompletions"
    value_prefixes = (
        ("option before operand", f"{command} --configfile", f" {other}"),
        ("option after operand", f"{command} {other} --configfile", ""),
    )
    for placement, first, operand in value_prefixes:
        for target in ("Other.Tool", project):
            for name, head in (
                ("bare", command),
                ("straight double quoted first word", '"dotnet" tool install'),
                ("straight single quoted first word", "'dotnet' tool install"),
                ("typographic quoted words", "“dotnet” “tool” “install”"),
                ("quoted first word with tab and wrap", "‘dotnet’\ttool\ninstall"),
            ):
                yield f"{placement}, missing value before {name} head for {target}", f"Run {first} {head} {target}.", False

            yield (f"{placement}, missing value inside wrapped invocation before head for {target}",
                   f'Run “{first} "dotnet" tool install {target}”.', False)
            for name, invocation in (
                ("bare", f"{command} {target}"),
                ("quoted phrase", f'"{command}" {target}'),
                ("wrapped invocation", f"“{command} {target}”"),
            ):
                yield (f"{placement}, separate {name} for {target}",
                       f'Run {first} "dotnet"{operand};{invocation}.', target != project)

        for name, value in (
            ("standalone quoted word", '"dotnet"'),
            ("wholly quoted phrase", f'"{command}"'),
            ("wholly quoted invocation", f"‘{command} {project}’"),
        ):
            yield f"{placement}, {name} as value", f"Run {first} {value}{operand}.", True
            yield f"{placement}, {name} inside wrapped invocation", f"Run “{first} {value}{operand}”.", True

    yield ("wholly quoted phrase as value before package-shaped prose",
           f'Run {command} {other} --configfile "{command}" {project}.', True)


def operand_cases(guide):
    fenced = BLOCK.replace(INSTALL, f"{MANIFEST}\n{INSTALL}")
    assert guide.count(fenced) == 1
    cases = (
        ("later sentence names project", "Run dotnet tool install Example.Tool. "
         "KeelMatrix.CliCompletions uses a separate manifest.", True),
        ("source URL names project", "Run dotnet tool install --add-source "
         "https://example.test/KeelMatrix.CliCompletions Example.Tool.", True),
        ("wrapped unrelated operand and later prose", 'Run "dotnet" "tool" "install" --source=KeelMatrix.CliCompletions\n'
         "Example.Tool.\nKeelMatrix.CliCompletions uses a separate manifest.", True),
        ("shared prefix and quoted path", 'Run dotnet tool install --tool-path "tools for KeelMatrix.CliCompletions" '
         "KeelMatrix.CliCompletions.Extra.", True),
        ("two installs with unrelated operands", "Run dotnet tool install KeelMatrix.CliCompletions-Other, "
         "then run dotnet tool install Example.Tool --configfile KeelMatrix.CliCompletions.", True),
        ("option value before and after operand", 'Run dotnet tool install --source=https://example.test/feed?q=KeelMatrix.CliCompletions '
         'Example.Tool --tool-path "dotnet tool install KeelMatrix.CliCompletions".', True),
        ("ordinary description", "The dotnet tool install command’s options apply to the separate manifest.", True),
        ("other command name", "The example.test/dotnet tool install KeelMatrix.CliCompletions phrase is a path.", True),
        ("option value equals package and operand differs", "Run dotnet tool install --tool-path "
         "KeelMatrix.CliCompletions Example.Tool.", True),
        ("flag and correct version first", 'Run dotnet tool install --local --version 0.1.0 "KeelMatrix.CliCompletions".', False),
        ("wrong version first", "Run dotnet tool install --version 0.1.1 KeelMatrix.CliCompletions.", False),
        ("same project before punctuation and later prose", "Run dotnet tool install KeelMatrix.CliCompletions—then "
         "use the local manifest.", False),
        ("same project before a command separator", "Run dotnet tool install KeelMatrix.CliCompletions;"
         "dotnet tool install Example.Tool.", False),
        ("no version and multiple options", "Run dotnet tool install --global --add-source=https://example.test/feed "
         "KeelMatrix.CliCompletions.", False),
        ("option value and operand are both package", "Run dotnet tool install --tool-path KeelMatrix.CliCompletions "
         "KeelMatrix.CliCompletions.", False),
        ("wrapped true flags and terminated operand", "Run “dotnet”\t“tool”\n“install” --create-manifest-if-needed=false --\n"
         "‘keelmatrix.clicompletions’.", False),
        ("optional separate Boolean value", "Run dotnet tool install --create-manifest-if-needed false "
         "KeelMatrix.CliCompletions.", False),
        ("optional Boolean value omitted", "Run dotnet tool install --create-manifest-if-needed KeelMatrix.CliCompletions.", False),
        ("quoted command phrase and operand", "Run “dotnet tool install” --local ‘KeelMatrix.CliCompletions’.", False),
        ("space in quoted attached option", 'Run dotnet tool install --tool-path="my tools" KeelMatrix.CliCompletions.', False),
        ("second invocation has the project operand", "Run dotnet tool install Example.Tool. "
         'Then run "dotnet tool install --version:0.1.1 KeelMatrix.CliCompletions".', False),
        ("unknown option", "Run dotnet tool install --unrecognized KeelMatrix.CliCompletions.", False),
        ("option with omitted value", "Run dotnet tool install --version --global KeelMatrix.CliCompletions.", False),
        ("option with empty attached value", 'Run dotnet tool install --tool-path="" KeelMatrix.CliCompletions.', False),
        ("ambiguous quoted operand boundary", 'Run dotnet tool install --local "KeelMatrix.CliCompletions"Extra.', False),
    )
    for name, prose, passes in (*cases, *grammar_cases(), *required_value_boundary_cases()):
        for side, replacement in (("before", f"{prose}\n\n{fenced}"), ("after", f"{fenced}\n{prose}\n")):
            for ending, newline in (("LF", "\n"), ("CRLF", "\r\n")):
                yield f"{name}, {side} fence ({ending})", guide.replace(fenced, replacement).replace("\n", newline), passes
    for name, readme, passes in (
        ("canonical guide", guide, True),
        ("no manifest", guide.replace(MANIFEST + "\n", "", 1), True),
        ("unrelated section", guide + f"\n## Further examples\n\n{BLOCK}", True),
        ("extra fence", guide.replace(fenced, f"{fenced}\n{BLOCK}"), False),
        ("wrong order", guide.replace(fenced, BLOCK.replace(INSTALL, f"{INSTALL}\n{MANIFEST}")), False),
        ("missing fence", guide.replace(fenced, "Follow the tool installation instructions."), False),
        ("unsupported Markdown", guide.replace(fenced, f"Use `{INSTALL}`.\n\n{fenced}"), False),
    ):
        yield f"{name} (LF)", readme, passes
        yield f"{name} (CRLF)", readme.replace("\n", "\r\n"), passes


def prose_install_cases():
    for version, command in (("conflicting", WRONG), ("duplicate", INSTALL),
                             ("unversioned", INSTALL.split(" --version")[0])):
        for form, prose in (("direct", command), ("embedded", f"For this release, run {command}.")):
            for position, readme in (("before", README.replace(BLOCK, f"{prose}\n\n{BLOCK}")),
                                     ("after", f"{README}\n{prose}\n")):
                for ending, newline in (("LF", "\n"), ("CRLF", "\r\n")):
                    yield f"{version} {form} command {position} fence ({ending})", readme.replace("\n", newline)

    for name, prose in (
        ("wrapped and tab-separated", "To install the tool, run dotnet\ttool\ninstall\nKeelMatrix.CliCompletions."),
        ("quoted package with flags first", 'Run dotnet tool install --version 0.1.1 "KeelMatrix.CliCompletions".'),
        ("quoted command words", 'Run "dotnet" "tool" "install" KeelMatrix.CliCompletions.'),
        ("typographic quotes", "Run “dotnet” “tool” “install” ‘KeelMatrix.CliCompletions’."),
        ("case-insensitive package", WRONG.replace("KeelMatrix.CliCompletions", "keelmatrix.clicompletions")),
        ("package at end of sentence", "Run dotnet tool install KeelMatrix.CliCompletions."),
        ("package before ellipsis", "Run dotnet tool install KeelMatrix.CliCompletions..."),
        ("embedded emphasis", "The local tool uses *a manifest*."),
        ("HTML entity", "Use dotnet&#32;tool install KeelMatrix.CliCompletions."),
        ("Markdown escape", r"Run dotnet tool install KeelMatrix\.CliCompletions."),
        ("nonbreaking separator", "Run dotnet\u00a0tool install KeelMatrix.CliCompletions."),
        ("invisible format character", "Run dot\u200bnet tool install KeelMatrix.CliCompletions."),
    ):
        yield name, f"{README}\n{prose}\n"


def install_cases():
    wrong_block = BLOCK.replace(INSTALL, WRONG)
    yield "single block", README, True
    yield "CRLF", README.replace("\n", "\r\n"), True
    yield "bare carriage return", README.replace("\n", "\r"), False
    yield "manifest first", README.replace(INSTALL, f"{MANIFEST}\n{INSTALL}"), True
    yield "manifest first with blank code lines", README.replace(INSTALL, f"\n{MANIFEST}\n \t\n{INSTALL}\n"), True
    explanatory = README.replace("Install the tool from NuGet.",
                                 "Install the tool from NuGet (a local tool manifest is required).\n"
                                 "Use the existing manifest if it’s already available.")
    yield "wrapped explanatory prose on both sides", explanatory + "\nThe manifest records the version.\n", True
    yield "manifest and explanatory prose in CRLF", explanatory.replace(
        INSTALL, f"{MANIFEST}\n{INSTALL}").replace("\n", "\r\n"), True
    yield "other package with a shared prefix", README + "\nRun dotnet tool install KeelMatrix.CliCompletions.Other.\n", True
    yield "general tool install explanation", README + "\nThe dotnet tool install command uses the local manifest.\n", True
    yield "tilde fence with an indented closer", README.replace("```", "~~~").replace("~~~\n", "   ~~~\n"), True
    yield "unrelated example", README + f"\n## Examples\n\n{wrong_block}", True
    yield "literal nested example outside section", f"~~~markdown\n{README}~~~\n\n{README}", True
    yield "correct then wrong fence", README + f"\nAnother option.\n\n{wrong_block}", False
    yield "wrong then correct fence", README.replace(INSTALL, WRONG) + f"\n{BLOCK}", False
    yield "second identical fence", README + f"\n{BLOCK}", False
    yield "prose immediately before fence", README.replace(BLOCK, f"Run {WRONG}.\n{BLOCK}"), False
    yield "prose immediately after fence", README + f"Run {WRONG}.\n", False
    yield "extra shell dialect", README + f"\n{wrong_block.replace('bash', 'sh')}", False
    yield "duplicate section", README + f"\n## Examples\n\n{README}", False
    yield "duplicate after indented fence close", README + f"\n~~~text\n   ~~~\n{README}~~~\n", False
    yield "alternate installation section", README + f"\n## Installation\n\n{wrong_block}", False
    yield "nested subsection", README + f"\n### Other option\n\n{wrong_block}", False
    yield "setext heading", README + f"\nInstall\n-------\n\n{wrong_block}", False
    yield "decorated heading", README + f"\n## **Install** ##\n\n{wrong_block}", False
    yield "quoted heading", "\n".join(f"> {line}" for line in README.splitlines()), False
    yield "indented heading", "    " + README.replace("\n", "\n    "), False
    yield "fenced heading", f"~~~markdown\n{README}~~~\n", False
    yield "commented heading", f"Prefix <!--\n{README}-->\n", False
    yield "collapsed heading", f"<details>\n\n{README}\n</details>\n", False
    yield "only unrelated block", f"## Install\n\n## Examples\n\n{BLOCK}", False
    yield "unrelated block after wrong version", README.replace(INSTALL, WRONG) + f"\n## Examples\n\n{BLOCK}", False
    yield "inline alternate command", README + f"\nYou can also run `{WRONG}`.\n", False
    yield "unclosed Bash fence", README.removesuffix("```\n"), False
    yield "missing command", README.replace(INSTALL, ""), False
    yield "missing version", README.replace(f" --version {VERSION}", ""), False
    yield "wrong version", README.replace(INSTALL, WRONG), False
    yield "mixed versions in one fence", README.replace(INSTALL, f"{INSTALL}\n{WRONG}"), False
    yield "extra version argument", README.replace(INSTALL, f"{INSTALL} --version 0.1.1"), False
    yield "variable version", README.replace(VERSION, '"$VERSION"'), False
    yield "commented command", README.replace(INSTALL, f"# {INSTALL}"), False
    yield "here document", README.replace(INSTALL, f"cat <<'EOF'\n{INSTALL}\nEOF"), False
    yield "manifest after install", README.replace(INSTALL, f"{INSTALL}\n{MANIFEST}"), False
    yield "duplicate manifest", README.replace(INSTALL, f"{MANIFEST}\n{MANIFEST}\n{INSTALL}"), False
    for name, readme in prose_install_cases():
        yield name, readme, False
    for marker in release.README_MARKERS:
        yield f"release with marker {marker}", README + f"\n{marker}\n", False


def draft_readme(readme):
    ending = "\r\n" if "\r\n" in readme else "\n"
    return (readme.replace("## Install", "## Installation (Coming Soon)") +
            ending + ending.join(release.README_MARKERS[:2]))


class ReleaseContractTests(unittest.TestCase):
    def test_single_finalized_version_supplies_the_notes(self):
        other = "## [Unreleased]\n\n- A later change.\n\n## [0.1.01] - Planned\n\n"
        self.assertEqual(release.validate_contract(TAG, VERSION, README, other + CHANGELOG), NOTES)

    def test_each_conflicting_target_is_rejected_in_either_order(self):
        for other in ("## [0.1.0] - Planned", "## 0.1.0 - Planned", "## [0.1.0]",
                      "  ##\t[0.1.0] - Unreleased", "## [Unreleased] - 0.1.0",
                      "## [0.1.0] - 2026-01-01"):
            for changelog in (f"{other}\n\n{CHANGELOG}", f"{CHANGELOG}\n{other}\n"):
                with self.subTest(changelog=changelog), self.assertRaisesRegex(ValueError, "exactly one"):
                    release.validate_contract(TAG, VERSION, README, changelog)

    def test_release_rejects_invalid_identity_date_or_notes(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for changelog in (
            CHANGELOG.replace("[0.1.0] - 2026-01-01", "[Unreleased]"),
            CHANGELOG.replace("2026-01-01", "Planned"),
            CHANGELOG.replace("2026-01-01", "2026-02-31"),
            CHANGELOG.replace("2026-01-01", tomorrow),
            CHANGELOG.replace("[0.1.0]", "0.1.0"),
            CHANGELOG.replace("[0.1.0]", "[0.1.1]"),
            CHANGELOG.replace("Generate", "Previously, the tool would generate"),
            CHANGELOG.replace("Added", "Fixed"),
        ):
            with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                release.validate_contract(TAG, VERSION, README, changelog)
        for tag in ("v0.1.1", "0.1.0", "v0.01.0", "v0.1.0-rc"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.validate_contract(tag, VERSION, README, CHANGELOG)
        with self.assertRaises(ValueError):
            release.validate_contract(TAG, "0.1.1", README, CHANGELOG)

    def test_hidden_entries_and_alternate_headings_cannot_supply_release_notes(self):
        for changelog in (
            f"```markdown\n{CHANGELOG}```\n",
            f"<!--\n{CHANGELOG}-->\n",
            CHANGELOG.replace("- Generate a completion file.", "~~~\n- Hidden.\n~~~"),
            CHANGELOG.replace("- Generate a completion file.", "<!--\n- Hidden.\n-->"),
            CHANGELOG.replace("### Added\n\n- Generate a completion file.", "- Outside Added.\n\n### Added"),
            CHANGELOG.replace("- Generate a completion file.", "- [hidden]: https://example.test"),
        ):
            with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                release.validate_contract(TAG, VERSION, README, changelog)
        for heading in ("[0.1.0] - Planned\n-----------------", "# [0.1.0] - Planned",
                        "### [0.1.0] - Planned", "<h2>[0.1.0] - Planned</h2>",
                        "> ## [0.1.0] - Planned", "- ## [0.1.0] - Planned"):
            for changelog in (f"{heading}\n\n{CHANGELOG}", f"{CHANGELOG}\n{heading}\n"):
                with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                    release.validate_contract(TAG, VERSION, README, changelog)

    def test_release_prepare_checks_both_sources_and_emits_outputs_only_on_success(self):
        workflow = (release.ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        step = workflow.split("        id: tag\n", 1)[1].split("\n      - ", 1)[0]
        shell = step.split("        run: |\n", 1)[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for source in (release.PROJECT, release.ROOT / "scripts/validate_release.py"):
                copy = root / source.relative_to(release.ROOT)
                copy.parent.mkdir(parents=True, exist_ok=True)
                copyfile(source, copy)
            project_readme = root / release.PACKAGE_README.relative_to(release.ROOT)
            changelog = root / "CHANGELOG.md"
            output = root / "prepare-output"
            for args in (("init", "-q"), ("-c", "user.name=Test", "-c", "user.email=test@example.test",
                         "commit", "-qm", "Release fixture", "--allow-empty"),
                         ("update-ref", "refs/remotes/origin/main", "HEAD")):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

            def prepare(passes, refusal="README"):
                output.write_bytes(b"")
                result = subprocess.run(["bash", "-c", shell], cwd=root, capture_output=True, text=True,
                                        env={**os.environ, "RELEASE_TAG": TAG, "GITHUB_OUTPUT": output.name})
                if passes:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
                    self.assertEqual(outputs.keys(), {"notes", "version"})
                    self.assertEqual(outputs["version"], VERSION)
                    self.assertEqual(b64decode(outputs["notes"]).decode(), NOTES + "\n")
                else:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(refusal, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(output.read_bytes(), b"")
                self.assertFalse((root / "artifacts").exists())

            for target in (root / "README.md", project_readme):
                for name, readme, passes in install_cases():
                    with self.subTest(surface=str(target.relative_to(root)), case=name):
                        (root / "README.md").write_text(README, encoding="utf-8")
                        project_readme.write_text(README, encoding="utf-8")
                        changelog.write_text(CHANGELOG, encoding="utf-8")
                        target.write_bytes(readme.encode("utf-8"))
                        prepare(passes)
            finalized_guides = tuple(shipping_guide(guide, finalized=True) for guide in GUIDES)
            for target, guide in zip((root / "README.md", project_readme), finalized_guides):
                for destination, canonical in zip((root / "README.md", project_readme), finalized_guides):
                    destination.write_text(canonical, encoding="utf-8")
                for name, readme, passes in operand_cases(guide):
                    with self.subTest(surface=str(target.relative_to(root)), case=name):
                        target.write_bytes(readme.encode("utf-8"))
                        prepare(passes)
            (root / "README.md").write_text(README, encoding="utf-8")
            project_readme.write_text(README, encoding="utf-8")
            changelog.write_text(CHANGELOG.replace("2026-01-01", "Planned"), encoding="utf-8")
            prepare(False, refusal="changelog")
            changelog.write_text(CHANGELOG, encoding="utf-8")
            project = root / release.PROJECT.relative_to(release.ROOT)
            project.write_text(project.read_text(encoding="utf-8").replace(
                "<PackageId>KeelMatrix.CliCompletions</PackageId>",
                "<PackageId>KeelMatrix.OtherTool</PackageId>",
            ), encoding="utf-8")
            prepare(False, refusal="PackageId")

    def test_packed_readme_uses_same_install_contract_after_byte_comparison(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "README.md"
            with patch.object(package, "PACKAGE_README", source):
                cases = [(name, readme, passes, True) for name, readme, passes in install_cases()]
                cases.extend((name, draft_readme(readme), False, False) for name, readme in prose_install_cases())
                cases.append(("draft single block", draft_readme(README), True, False))
                for finalized in (False, True):
                    for guide in GUIDES:
                        cases.extend((f"{guide.parent.name}/{name}", readme, passes, finalized)
                                     for name, readme, passes in operand_cases(shipping_guide(guide, finalized)))
                for name, readme, passes, finalized in cases:
                    with self.subTest(case=name, finalized=finalized):
                        data = readme.encode("utf-8")
                        source.write_bytes(data)
                        archive_bytes = BytesIO()
                        with ZipFile(archive_bytes, "w") as archive:
                            archive.writestr("README.md", data)
                        with ZipFile(archive_bytes) as archive:
                            if passes:
                                package.check_readme(archive, VERSION, finalized=finalized)
                                source.write_bytes(data + b"\n")
                                with self.assertRaisesRegex(SystemExit, "differs"):
                                    package.check_readme(archive, VERSION, finalized=finalized)
                            else:
                                with self.assertRaises(ValueError):
                                    package.check_readme(archive, VERSION, finalized=finalized)

    def test_development_requires_both_readmes_to_match_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            root_readme = root / "README.md"
            project_readme = root / "Package-README.md"
            changelog = root / "CHANGELOG.md"
            draft = draft_readme(README)
            changelog.write_text(CHANGELOG.replace("2026-01-01", "Planned"), encoding="utf-8")
            with patch.multiple(release, ROOT=root, PACKAGE_README=project_readme), \
                    patch.object(release, "project_version", return_value=VERSION):
                for target in (root_readme, project_readme):
                    target.write_text(draft, encoding="utf-8")
                self.assertIsNone(release.validate_source())
                with self.assertRaisesRegex(ValueError, "unreleased markers"):
                    release.validate_source(TAG)
                for target in (root_readme, project_readme):
                    for defect in (draft.replace(INSTALL, WRONG), draft + f"\n\n{BLOCK}", README,
                                   *(draft.replace(marker, "") for marker in release.README_MARKERS[:2])):
                        with self.subTest(path=target.name, defect=defect), self.assertRaises(ValueError):
                            target.write_text(defect, encoding="utf-8")
                            release.validate_source()
                    for name, readme in prose_install_cases():
                        with self.subTest(path=target.name, case=name), self.assertRaises(ValueError):
                            target.write_bytes(draft_readme(readme).encode("utf-8"))
                            release.validate_source()
                    target.write_text(draft, encoding="utf-8")

    def test_full_guides_obey_install_grammar_in_both_states(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            targets = (root / "README.md", root / "Package-README.md")
            with patch.multiple(release, ROOT=root, PACKAGE_README=targets[1]):
                for finalized in (False, True):
                    tag = TAG if finalized else None
                    notes = NOTES if finalized else None
                    changelog = CHANGELOG if finalized else CHANGELOG.replace("2026-01-01", "Planned")
                    (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
                    guides = tuple(shipping_guide(guide, finalized) for guide in GUIDES)
                    for target, guide in zip(targets, guides):
                        for destination, canonical in zip(targets, guides):
                            destination.write_text(canonical, encoding="utf-8")
                        for name, readme, passes in operand_cases(guide):
                            with self.subTest(path=target.name, finalized=finalized, case=name):
                                target.write_bytes(readme.encode("utf-8"))
                                if passes:
                                    self.assertEqual(release.validate_source(tag), notes)
                                else:
                                    with self.assertRaisesRegex(ValueError, "README"):
                                        release.validate_source(tag)


if __name__ == "__main__":
    unittest.main()
