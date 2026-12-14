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
ATX_HEADING = re.compile(r"(#{1,6}) ([A-Za-z0-9][A-Za-z0-9 .()/-]*)")
INSTALL_HEADING = re.compile(r"\b(?:install|installation)\b", re.I)
FENCE = re.compile(r"(`{3,}|~{3,})([^\r\n]*)")
PLAIN_PROSE = re.compile(r"""[\w \t.,:;!?()/'"+=#%’‘“”–—-]+""")
INSTALL_INVOCATION = re.compile(
    r"""(?<![\w.-])dotnet['"’”]?\s+['"‘“]?tool['"’”]?\s+['"‘“]?install['"’”]?(?=\s)""",
    re.ASCII | re.IGNORECASE,
)
PACKAGE_WORD = re.compile(
    rf"(?<![\w.-]){re.escape(PACKAGE)}(?![\w-]|\.+[\w-])", re.ASCII | re.IGNORECASE,
)


def install_section(readme, heading):
    """Read the whole README using the block grammar described in CONTRIBUTING."""
    in_install = False
    seen_heading = False
    block = None
    fence = None
    prose = []
    readme = readme.replace("\r\n", "\n")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", readme):
        raise ValueError("README contains an unsupported control character")
    for number, line in enumerate(readme.split("\n"), start=1):
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + rf"{{{len(fence)},}}[ \t]*", line):
                fence = None
            elif in_install and line.strip(" \t"):
                block.append(line)
            continue

        if not line.strip(" \t"):
            if in_install:
                prose.append("")
            continue
        title = ATX_HEADING.fullmatch(line.rstrip(" \t"))
        if title:
            if INSTALL_HEADING.search(title[2]):
                if line != heading or seen_heading:
                    raise ValueError(f"README must have exactly one {heading} heading")
                seen_heading = True
                in_install = True
            elif len(title[1]) <= 2:
                in_install = False
            elif in_install:
                raise ValueError("README installation section cannot contain subheadings")
            continue
        opener = FENCE.fullmatch(line)
        if opener and (opener[1][0] != "`" or "`" not in opener[2]):
            fence = opener[1]
            if in_install:
                if block is not None or opener[2] != "bash":
                    raise ValueError("README installation section allows one Bash block")
                block = []
                prose.append("")
            continue
        # This grammar keeps HTML, indented blocks and other containers from
        # hiding a heading or supplying a second executable install example.
        if in_install:
            if line[0].isalpha() and "_" not in line and PLAIN_PROSE.fullmatch(line):
                prose.append(line)
                continue
        elif "<" not in line:
            if line[0].isalpha():
                continue
            if line.startswith(("> ", "|", "![", "`")):
                continue
        raise ValueError(f"README line {number} needs top-level headings and plain installation prose")
    if fence is not None or block is None:
        raise ValueError("README needs a visible installation heading with a closed Bash block")
    return block, "\n".join(prose).split("\n\n")


def count_install_commands(text):
    # Each install introducer owns the text up to the next one, within a
    # single prose paragraph or code line. The package ID may follow options.
    return sum(PACKAGE_WORD.search(arguments) is not None for arguments in INSTALL_INVOCATION.split(text)[1:])


def validate_readme(readme, version, finalized):
    markers = tuple(marker in readme for marker in README_MARKERS)
    if finalized and any(markers):
        raise ValueError("The release README must have no unreleased markers")
    if not finalized and not all(markers):
        raise ValueError("The development README must identify the package as unreleased")

    heading = "## Install" if finalized else "## Installation (Coming Soon)"
    block, paragraphs = install_section(readme, heading)
    if sum(count_install_commands(text) for text in (*block, *paragraphs)) != 1:
        raise ValueError("README installation section must contain exactly one command to install " + PACKAGE)
    install = f"dotnet tool install {PACKAGE} --version {version}"
    if block not in ([install], ["dotnet new tool-manifest", install]):
        raise ValueError("README installation block must contain only the exact versioned tool install command "
                         "and an optional preceding tool manifest command")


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
    readme = (ROOT / "README.md").read_bytes().decode("utf-8")
    package_readme = PACKAGE_README.read_bytes().decode("utf-8")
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
    if project.findtext(".//PackageId") != PACKAGE:
        raise ValueError("PackageId does not match " + PACKAGE)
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
