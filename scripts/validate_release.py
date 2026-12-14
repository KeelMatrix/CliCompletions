"""Check the same structural release contract before tagging and before publication."""

from datetime import date
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "src/KeelMatrix.CliCompletions/KeelMatrix.CliCompletions.csproj"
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


def validate_contract(tag, version, readme, changelog):
    if not re.fullmatch(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", tag, re.ASCII) or tag != f"v{version}":
        raise ValueError("Release tag does not match the package version")
    validate_readme(readme, version, finalized=True)
    sections = re.split(r"(?m)^## ", changelog)
    entry = next((section for section in sections[1:] if section.startswith(version + " - ")), "")
    heading, _, body = entry.partition("\n")
    match = re.fullmatch(re.escape(version) + r" - (\d{4}-\d{2}-\d{2})", heading, re.ASCII)
    if not match or date.fromisoformat(match[1]) > date.today():
        raise ValueError("The changelog needs a finalized release heading and valid date")
    if len([section for section in sections[1:] if section.startswith(version + " - ")]) != 1:
        raise ValueError("The release version must appear once in the changelog")
    paragraphs = re.findall(r"(?m)^### (.+)$", body)
    if paragraphs != ["Added"] or not re.search(r"(?m)^- \S", body):
        raise ValueError("The first release must contain an Added section with consumer-facing entries")
    if re.search(r"\b(?:now|no longer|previously|formerly|used to|fixed|fixes|corrected|resolved|addressed|"
                 r"this removes|this fixes|changed from|planned|not yet published|TBD)\b", body, re.I):
        raise ValueError("The first release entry contains pre-release wording")


def validate_source():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    version = project_version()
    if any(marker in readme for marker in README_MARKERS):
        validate_readme(readme, version, finalized=False)
        return False
    validate_contract(f"v{version}", version, readme, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    return True


def project_version():
    project = ET.parse(PROJECT)
    version = project.findtext(".//Version")
    for field in ("AssemblyVersion", "FileVersion"):
        if project.findtext(f".//{field}") != f"{version}.0":
            raise ValueError(f"{field} does not match the package version")
    return version


if __name__ == "__main__":
    try:
        validate_contract(sys.argv[1], project_version(), (ROOT / "README.md").read_text(encoding="utf-8"),
                          (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    except (IndexError, ValueError) as error:
        raise SystemExit(str(error)) from error
    print("Release contract passed")
