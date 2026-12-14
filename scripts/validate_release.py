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


def validate_readme(readme, version, finalized):
    install = f"dotnet tool install {PACKAGE} --version {version}"
    if install not in readme.splitlines():
        raise ValueError("README installation version does not match the package")
    markers = tuple(marker in readme for marker in README_MARKERS)
    if finalized and (any(markers) or "## Install" not in readme.splitlines()):
        raise ValueError("The release README must have an Install heading and no unreleased markers")
    if not finalized and not all(markers):
        raise ValueError("The development README must identify the package as unreleased")


def version_section(changelog, version):
    headings = list(re.finditer(r"(?m)^ {0,3}##[ \t]+(.+)$", changelog))
    mentions = re.compile(r"(?<![\w.])" + re.escape(version) + r"(?![\w.])")
    sections = [
        (heading[1].strip(), changelog[heading.end():next_start].strip())
        for heading, next_start in zip(headings, [h.start() for h in headings[1:]] + [len(changelog)])
        if mentions.search(heading[1])
    ]
    if len(sections) != 1:
        raise ValueError("The release version must have exactly one changelog section")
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
    paragraphs = re.findall(r"(?m)^### (.+)$", body)
    if paragraphs != ["Added"] or not re.search(r"(?m)^- \S", body):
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
        if len(sys.argv) not in (2, 3) or (len(sys.argv) == 3 and sys.argv[2] != "--notes"):
            raise ValueError("Usage: python3 scripts/validate_release.py <tag> [--notes]")
        notes = validate_source(sys.argv[1])
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(notes if len(sys.argv) == 3 else "Release contract passed")
