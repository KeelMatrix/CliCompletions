"""Verify exact package payloads, metadata, icon, and SourceLink."""

from hashlib import sha256
from io import BytesIO
import json
import re
import struct
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import zlib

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
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_COLOURS = {
    0: (1, {1, 2, 4, 8, 16}),
    2: (3, {8, 16}),
    3: (1, {1, 2, 4, 8}),
    4: (2, {8, 16}),
    6: (4, {8, 16}),
}
ADAM7 = (
    (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
    (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2),
)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def committed_file(commit, path):
    entry = subprocess.check_output(["git", "ls-tree", commit, "--", path], cwd=ROOT, text=True).strip().split()
    require(len(entry) == 4 and entry[0] in {"100644", "100755"} and entry[1] == "blob" and entry[3] == path,
            f"{path} must be a regular file in the frozen commit")
    return subprocess.check_output(["git", "cat-file", "blob", entry[2]], cwd=ROOT)


def png_chunks(data):
    require(data.startswith(PNG_SIGNATURE), "Package icon must have a PNG signature")
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        payload = offset + 8
        checksum = payload + length
        end = checksum + 4
        require(end <= len(data) and re.fullmatch(rb"[A-Za-z]{2}[A-Z][A-Za-z]", kind),
                "Package icon has an invalid PNG chunk length or type")
        require(zlib.crc32(data[offset + 4:checksum]) == struct.unpack_from(">I", data, checksum)[0],
                "Package icon has an invalid PNG chunk checksum")
        if kind == b"IEND":
            require(length == 0 and end == len(data), "Package icon must end at an empty PNG IEND chunk")
        yield kind, data[payload:checksum]
        if kind == b"IEND":
            return
        offset = end
    raise SystemExit("Package icon must end at a complete PNG IEND chunk")


def check_png_raster(compressed, width, height, bits_per_pixel, interlace):
    passes = ADAM7 if interlace else ((0, 0, 1, 1),)
    scanlines = []
    for x, y, dx, dy in passes:
        pass_width = (width - x + dx - 1) // dx
        pass_height = (height - y + dy - 1) // dy
        if pass_width and pass_height:
            stride = 1 + (pass_width * bits_per_pixel + 7) // 8
            scanlines.append((stride, pass_height))
    expected = sum(stride * count for stride, count in scanlines)

    # The zlib checksum and end marker must be consumed even if enough
    # pixels were available earlier. Bound output by the declared raster.
    stream = zlib.decompressobj()
    try:
        raster = stream.decompress(compressed, expected + 1)
    except zlib.error as error:
        raise SystemExit("Package icon has invalid PNG image compression") from error
    require(stream.eof and not stream.unused_data and len(raster) == expected,
            "Package icon must contain a single complete PNG raster of the declared size")
    offset = 0
    for stride, count in scanlines:
        end = offset + stride * count
        require(all(tag <= 4 for tag in raster[offset:end:stride]),
                "Package icon has an invalid PNG scanline filter")
        offset = end


def check_png_structure(data):
    chunks = png_chunks(data)
    kind, header = next(chunks)
    require(kind == b"IHDR" and len(header) == 13, "Package icon must start with one valid PNG header")
    width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", header)
    require((width, height) == (512, 512), "Package icon must be 512 by 512 pixels")
    require(colour in PNG_COLOURS and depth in PNG_COLOURS[colour][1]
            and compression == filtering == 0 and interlace in (0, 1),
            "Package icon uses an invalid PNG pixel format")

    compressed = bytearray()
    seen_idat = False
    closed_idat = False
    palette_size = 0
    for kind, payload in chunks:
        if kind == b"IDAT":
            require(not closed_idat, "Package icon PNG image data chunks must be consecutive")
            seen_idat = True
            compressed.extend(payload)
            continue
        closed_idat = seen_idat
        if kind == b"PLTE":
            require(not seen_idat and not palette_size and colour not in (0, 4)
                    and 0 < len(payload) <= 768 and len(payload) % 3 == 0,
                    "Package icon contains an invalid PNG palette")
            palette_size = len(payload) // 3
        elif kind != b"IEND":
            require(kind[0] in range(ord("a"), ord("z") + 1) and kind not in {b"acTL", b"fcTL", b"fdAT"},
                    "Package icon must be a static PNG with supported critical chunks")

    require(seen_idat and (colour != 3 or 0 < palette_size <= 2 ** depth),
            "Package icon is missing PNG image data or a valid indexed palette")
    channels, _ = PNG_COLOURS[colour]
    check_png_raster(compressed, width, height, channels * depth, interlace)
    return palette_size if colour == 3 else None


def check_icon(archive, metadata, commit):
    require([item.text for item in metadata.findall("{*}icon")] == [ICON], "Package icon path is incorrect")
    entries = [entry for entry in archive.infolist() if entry.filename == ICON]
    require(len(entries) == 1, "Expected exactly one package icon at archive root")
    require(0 < entries[0].file_size <= ICON_LIMIT, "Package icon exceeds the size limit or is empty")
    data = archive.read(entries[0])
    palette_size = check_png_structure(data)
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            image.load()
            if palette_size is not None:
                require(image.mode == "P" and image.getextrema()[1] < palette_size,
                        "Package icon has a pixel outside its PNG palette")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise SystemExit("Package icon could not be decoded as PNG") from error

    archive_digest = sha256(data).hexdigest()
    git_digest = sha256(committed_file(commit, ICON)).hexdigest()
    require(archive_digest == git_digest, "Package icon does not match the frozen Git blob")
    print(f"Icon SHA-256 (archive and frozen Git blob) {archive_digest} ({len(data)} bytes)")


def check_readme(archive, version, finalized):
    readme = archive.read("README.md")
    require(readme == PACKAGE_README.read_bytes(), "README.md differs from the shipping project README")
    validate_readme(readme.decode("utf-8"), version, finalized=finalized)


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
        check_readme(main, version, finalized)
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
