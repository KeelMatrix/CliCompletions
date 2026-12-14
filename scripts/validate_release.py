"""Check the same structural release contract before tagging and before publication."""

from datetime import date
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "src/KeelMatrix.CliCompletions/KeelMatrix.CliCompletions.csproj"
PACKAGE_README = PROJECT.with_name("README.md")
PACKAGE = "KeelMatrix.CliCompletions"
README_MARKERS = (
    "This project is currently under active development",
    "Status: Unreleased",
    "Installation (Coming Soon)",
)


def install_block(readme, heading):
    """Find the first top-level Bash block in the named ATX section."""
    in_install = False
    block = []
    fence = None
    for line in readme.replace("\r\n", "\n").split("\n"):
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + rf"{{{len(fence)},}}[ \t]*", line):
                if in_install and shell:
                    return block
                fence = None
            elif in_install and shell:
                block.append(line)
            continue

        # Raw HTML can hide or wrap a section. Keep the install preamble and
        # section within the repository's ordinary Markdown convention.
        if re.match(r" {0,3}<", line):
            break
        if re.match(r" {0,3}#{1,6}(?:[ \t]|$)", line):
            if in_install:
                break
            in_install = line == heading
        opener = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if opener and (opener[1][0] != "`" or "`" not in opener[2]):
            fence = opener[1]
            shell = opener[2].strip() == "bash"
    raise ValueError("README needs a visible installation heading with a closed Bash block")


def validate_readme(readme, version, finalized):
    markers = tuple(marker in readme for marker in README_MARKERS)
    if finalized and any(markers):
        raise ValueError("The release README must have no unreleased markers")
    if not finalized and not all(markers):
        raise ValueError("The development README must identify the package as unreleased")

    heading = "## Install" if finalized else "## Installation (Coming Soon)"
    block = install_block(readme, heading)
    commands = [line for line in block if line.strip() and not line.lstrip().startswith("#")]
    install_prefix = f"dotnet tool install {PACKAGE}"
    install = f"{install_prefix} --version {version}"
    if commands[:1] == ["dotnet new tool-manifest"]:
        commands = commands[1:]
    if commands[:1] != [install] or any(line.startswith(install_prefix) for line in commands[1:]):
        raise ValueError("README installation block must start with the exact versioned tool install command")


def version_section(changelog, version):
    lines = changelog.split("\n")
    headings = [(index, match[1].strip()) for index, line in enumerate(lines)
                if (match := re.fullmatch(r" {0,3}##[ \t]+(.+)", line))]
    mentions = re.compile(r"(?<![\w.])" + re.escape(version) + r"(?![\w.])")
    ends = [index for index, _ in headings[1:]] + [len(lines)]
    sections = [(heading, "\n".join(lines[index + 1:end]).strip("\n"))
                for (index, heading), end in zip(headings, ends) if mentions.search(heading)]
    if len(sections) != 1:
        raise ValueError("The release version must have exactly one changelog section")

    # Accept a small block grammar. Every heading and item is visible Markdown.
    # In particular, a list or paragraph cannot open a fence or an HTML block.
    first_heading = headings[0][0]
    for index, line in enumerate(lines):
        if not line or (index == 0 and line == "# Changelog"):
            continue
        if "<" not in line and not any(ord(char) < 32 for char in line):
            if re.fullmatch(r"## (?:\[Unreleased\]|\[[0-9]+\.[0-9]+\.[0-9]+\] - (?:Planned|[0-9]{4}-[0-9]{2}-[0-9]{2}))", line):
                continue
            if index > first_heading and re.fullmatch(r"### [A-Za-z]+(?: [A-Za-z]+)*", line):
                continue
            if index > first_heading and line.startswith("- ") and line[2:3].isalpha():
                continue
            if index < first_heading and line[0].isalpha():
                continue
        raise ValueError("Use top-level changelog headings and plain, single-line entries")
    return sections[0]


def validate_contract(tag, version, readme, changelog):
    if not re.fullmatch(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", tag, re.ASCII) or tag != f"v{version}":
        raise ValueError("Release tag does not match the package version")
    validate_readme(readme, version, finalized=True)
    heading, body = version_section(changelog, version)
    match = re.fullmatch(r"\[" + re.escape(version) + r"\] - (\d{4}-\d{2}-\d{2})", heading, re.ASCII)
    try:
        finalized = match is not None and date.fromisoformat(match[1]) <= date.today()
    except ValueError:
        finalized = False
    if not finalized:
        raise ValueError("The changelog needs a finalized release heading and valid date")
    heading, _, items = body.partition("\n\n")
    entries = [line for line in items.split("\n") if line]
    if heading != "### Added" or not entries or any(not line.startswith("- ") for line in entries):
        raise ValueError("The first release must contain an Added section with consumer-facing entries")
    if re.search(r"\b(?:now|no longer|previously|formerly|used to|fixed|fixes|corrected|resolved|addressed|"
                 r"this removes|this fixes|changed from|planned|not yet published|TBD)\b", body, re.I):
        raise ValueError("The first release entry contains pre-release wording")

    return body


def validate_source(tag=None):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    package_readme = PACKAGE_README.read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    version = project_version()
    if tag is None and any(marker in readme for marker in README_MARKERS):
        validate_readme(readme, version, finalized=False)
        validate_readme(package_readme, version, finalized=False)
        heading, _ = version_section(changelog, version)
        if heading != f"[{version}] - Planned":
            raise ValueError("The changelog needs one planned section for the unreleased version")
        return None
    body = validate_contract(f"v{version}" if tag is None else tag, version, readme, changelog)
    validate_readme(package_readme, version, finalized=True)
    return body


def project_version():
    project = ET.parse(PROJECT)
    version = project.findtext(".//Version")
    for field in ("AssemblyVersion", "FileVersion"):
        if project.findtext(f".//{field}") != f"{version}.0":
            raise ValueError(f"{field} does not match the package version")
    return version


if __name__ == "__main__":
    try:
        if len(sys.argv) > 3 or (len(sys.argv) == 3 and sys.argv[2] != "--notes"):
            raise ValueError("Usage: python3 scripts/validate_release.py [<tag> [--notes]]")
        notes = validate_source(sys.argv[1] if len(sys.argv) > 1 else None)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(notes if len(sys.argv) == 3 else "Release documentation check passed")
