"""Verify exact package payloads, metadata, icon, and SourceLink."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image

from validate_release import PACKAGE, PACKAGE_README, PROJECT, ROOT, project_version, validate_readme, validate_source

URL = "https://github.com/KeelMatrix/CliCompletions"
TAGS = {
    "bash", "shell-completion", "opencli", "spectre-console", "dotnet-tool",
    "keelmatrix-public-product", "keelmatrix-primary",
}
DESCRIPTION = "Generate a self-contained Bash completion file from a saved Spectre OpenCLI export."
TOOL = "tools/net10.0/any/"
ICON = "icon.png"
ICON_LIMIT = 200_000
PNG_END = b"\0\0\0\0IEND\xaeB\x60\x82"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def committed_file(commit, path):
    entry = subprocess.check_output(["git", "ls-tree", commit, "--", path], cwd=ROOT, text=True).strip().split()
    require(len(entry) == 4 and entry[0] in {"100644", "100755"} and entry[1] == "blob" and entry[3] == path,
            f"{path} must be a regular file in the frozen commit")
    return subprocess.check_output(["git", "cat-file", "blob", entry[2]], cwd=ROOT)


def has_complete_png_end(data):
    # Pillow's chunk verification stops when it reads the IEND header.
    offset = 8
    while offset + len(PNG_END) <= len(data):
        if data[offset + 4:offset + 8] == b"IEND":
            return data[offset:] == PNG_END
        offset += 12 + int.from_bytes(data[offset:offset + 4], "big")
    return False


def check_icon(archive, metadata, commit):
    require([item.text for item in metadata.findall("{*}icon")] == [ICON], "Package icon path is incorrect")
    entries = [entry for entry in archive.infolist() if entry.filename == ICON]
    require(len(entries) == 1, "Expected exactly one package icon at archive root")
    require(0 < entries[0].file_size <= ICON_LIMIT, "Package icon exceeds the size limit or is empty")
    data = archive.read(entries[0])
    require(has_complete_png_end(data), "Package icon must end at a complete PNG end chunk")
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            require(image.size == (512, 512), "Package icon must be 512 by 512 pixels")
            image.verify()
        # verify() checks chunks. Reopen to decode the actual pixels as well.
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise SystemExit("Package icon could not be decoded as PNG") from error

    archive_digest = sha256(data).hexdigest()
    git_digest = sha256(committed_file(commit, ICON)).hexdigest()
    require(archive_digest == git_digest, "Package icon does not match the frozen Git blob")
    print(f"Icon SHA-256 (archive and frozen Git blob) {archive_digest} ({len(data)} bytes)")


def check_archives(directory, icon, finalized):
    version = project_version()
    nuspec = f"{PACKAGE}.nuspec"
    name = f"{PACKAGE}.{version}"
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    required = {
        "_rels/.rels", nuspec, "[Content_Types].xml",
        "package/services/metadata/core-properties/nuget.psmdcp",
    }
    symbols = TOOL + PACKAGE + ".pdb"
    expected = {
        *required, "LICENSE", "README.md", "THIRD-PARTY-NOTICES.md", symbols,
        *(TOOL + file for file in (
            "DotnetToolSettings.xml", f"{PACKAGE}.dll", f"{PACKAGE}.deps.json",
            f"{PACKAGE}.runtimeconfig.json", "KeelMatrix.Telemetry.dll",
        )),
    }
    if icon:
        expected.add(ICON)
    require({path.name for path in directory.iterdir()} == {name + ".nupkg", name + ".snupkg"},
            "Expected exactly the tool package and symbol package")
    with ZipFile(directory / (name + ".nupkg")) as main, ZipFile(directory / (name + ".snupkg")) as debug:
        require(sorted(main.namelist()) == sorted(expected), f"Unexpected tool archive entries: {main.namelist()}")
        require(sorted(debug.namelist()) == sorted(required | {symbols}), f"Unexpected symbol archive entries: {debug.namelist()}")
        for archive in (main, debug):
            metadata = ET.fromstring(archive.read(nuspec)).find("{*}metadata")
            require(metadata is not None, "Package metadata is missing")
            commit_metadata = metadata.find("{*}repository")
            require(commit_metadata is not None and all(commit_metadata.get(key) == value for key, value in
                    {"commit": commit, "type": "git", "url": URL}.items()), "Repository URL or source commit mismatch")
            require(metadata.findtext("{*}id") == PACKAGE and metadata.findtext("{*}version") == version,
                    "Package identity does not match the project")
        metadata = ET.fromstring(main.read(nuspec)).find("{*}metadata")
        for key, value in {
            "authors": "KeelMatrix", "projectUrl": URL, "license": "MIT",
            "readme": "README.md", "description": DESCRIPTION,
        }.items():
            require(metadata.findtext("{*}" + key) == value, f"Incorrect {key} in tool package")
        license_element = metadata.find("{*}license")
        require(license_element.get("type") == "expression", "Expected an MIT license expression")
        package_types = metadata.findall("{*}packageTypes/{*}packageType")
        require([item.get("name") for item in package_types] == ["DotnetTool"], "Tool package type is missing")
        require(set(metadata.findtext("{*}tags", "").split()) == TAGS, "Unexpected package tags")
        project_tags = ET.parse(PROJECT).findtext(".//PackageTags").split(";")
        require(set(project_tags) == TAGS and len(project_tags) == len(TAGS), "Project/package tags disagree")
        manifest = json.loads((ROOT / "keelmatrix.website.json").read_text())
        require(manifest == {"schemaVersion": 1, "packages": {PACKAGE: {
            "visibility": "public-product", "role": "primary"
        }}}, "Incorrect website classification")

        settings = ET.fromstring(main.read(TOOL + "DotnetToolSettings.xml"))
        commands = settings.findall("./Commands/Command")
        require(len(commands) == 1 and commands[0].attrib == {
            "Name": "km-completions", "EntryPoint": PACKAGE + ".dll", "Runner": "dotnet"
        }, "Tool command registration is incorrect")
        config = json.loads(main.read(TOOL + PACKAGE + ".runtimeconfig.json"))
        require(config["runtimeOptions"]["tfm"] == "net10.0", "Unexpected runtime target")
        deps = json.loads(main.read(TOOL + PACKAGE + ".deps.json"))
        require(set(deps["libraries"]) == {f"{PACKAGE}/{version}", "KeelMatrix.Telemetry/0.1.1"},
                "Unexpected dependency in runtime payload")
        require(not metadata.findall("{*}dependencies/{*}group/{*}dependency"), "Unexpected external tool dependencies")

        pdb = debug.read(symbols)
        require(main.read(symbols) == pdb and pdb.startswith(b"BSJB"), "Missing or different portable symbols")
        source = f"https://raw.githubusercontent.com/KeelMatrix/CliCompletions/{commit}/".encode()
        require(source in pdb, "SourceLink does not point to this commit")
        for doc in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
            require(main.read(doc) == (ROOT / doc).read_bytes(), f"{doc} differs from the repository version")
        readme = main.read("README.md")
        require(readme == PACKAGE_README.read_bytes(), "README.md differs from the shipping project README")
        validate_readme(readme.decode(), version, finalized=finalized)
        if icon:
            check_icon(main, metadata, commit)
        else:
            require(metadata.find("{*}icon") is None, "Iconless development artifact declares an icon")
        print(f"{name}.nupkg ({len(main.namelist())} entries) and .snupkg ({len(debug.namelist())} entries) inspected")
        print(f"SourceLink commit {commit}")


if __name__ == "__main__":
    options = sys.argv[2:]
    if any(option not in ("--without-icon", "--release") for option in options):
        raise SystemExit("Unknown package inspection option")
    finalized = validate_source() is not None
    if "--release" in options and not finalized:
        raise SystemExit("Release package requires finalized documentation")
    check_archives(Path(sys.argv[1]), "--without-icon" not in options, finalized)
