"""Check package inspection with in-memory archive entries and Git fixtures."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inspect_package as package


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def raster(width=512, height=512, pixels=None):
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = b"\0" * ((1 + width) * height) if pixels is None else pixels
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def png(*chunks):
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunk(kind, payload) for kind, payload in chunks)


class PackageIconTests(unittest.TestCase):
    def inspect(self, data, source, *, entry="icon.png", metadata="icon.png"):
        with ZipFile(BytesIO(), "w") as archive:
            if entry is not None:
                archive.writestr(entry, data)
            info = ET.Element("metadata")
            if metadata is not None:
                ET.SubElement(info, "icon").text = metadata
            with patch.object(package, "committed_file", return_value=source) as committed, redirect_stdout(StringIO()) as output:
                package.check_icon(archive, info, "frozen-sha")
                committed.assert_called_once_with("frozen-sha", "icon.png")
                self.assertIn(sha256(data).hexdigest(), output.getvalue())

    def test_requires_decodable_bounded_png(self):
        image = raster()
        self.inspect(image, image)
        for defect in (
            image[:24],
            image[:-12],
            image[:-1],
            image + chunk(b"IEND", b""),
            image[:-13] + bytes([image[-13] ^ 1]) + image[-12:],
            raster(pixels=b"\0"),
            raster(width=511),
            raster(height=513),
            image + b"\0" * 200_000,
            b"not a PNG",
        ):
            with self.subTest(size=len(defect)), self.assertRaises(SystemExit):
                self.inspect(defect, defect)

    def test_complete_idat_stream_and_scanline_shape(self):
        header = (b"IHDR", struct.pack(">IIBBBBB", 512, 512, 8, 0, 0, 0, 0))
        end = (b"IEND", b"")
        rows = bytes(513 * 512)
        compressed = zlib.compress(rows)
        # Split inside the zlib header and checksum, including an empty IDAT.
        split = png(header, *((b"IDAT", part) for part in
                    (compressed[:1], b"", compressed[1:-2], compressed[-2:])), end)
        self.inspect(split, split)
        for data in (
            compressed[:-4], compressed[:-1], compressed[:-1] + bytes([compressed[-1] ^ 1]),
            compressed[:len(compressed) // 2], compressed + zlib.compress(b""),
            zlib.compress(rows[:-1]), zlib.compress(rows + b"\0"),
            zlib.compress(b"\5" + rows[1:]), zlib.compress(rows * 20),
        ):
            invalid = png(header, (b"IDAT", data), end)
            with self.subTest(compressed=data[:20], size=len(data)), self.assertRaises(SystemExit):
                self.inspect(invalid, invalid)

    def test_critical_chunks_and_pixel_layout(self):
        header = (b"IHDR", struct.pack(">IIBBBBB", 512, 512, 8, 0, 0, 0, 0))
        palette_header = (b"IHDR", struct.pack(">IIBBBBB", 512, 512, 1, 3, 0, 0, 0))
        palette = (b"PLTE", b"\0" * 3)
        indexed = (b"IDAT", zlib.compress(bytes(65 * 512)))
        end = (b"IEND", b"")
        pixels = (b"IDAT", zlib.compress(bytes(513 * 512)))
        text = (b"tEXt", b"Comment\0fixture")
        valid = png(palette_header, palette, indexed, text, end)
        self.inspect(valid, valid)
        rgba = (b"IHDR", struct.pack(">IIBBBBB", 512, 512, 8, 6, 0, 0, 0))
        valid = png(rgba, (b"IDAT", zlib.compress(bytes(2049 * 512))), end)
        self.inspect(valid, valid)
        # The seven Adam7 passes have independent scanlines with filter bytes.
        pass_sizes = [(64, 64), (64, 64), (128, 64), (128, 128), (256, 128), (256, 256), (512, 256)]
        interlaced = (b"IHDR", header[1][:-1] + b"\1")
        adam7 = zlib.compress(bytes(sum((width + 1) * height for width, height in pass_sizes)))
        valid = png(interlaced, (b"IDAT", adam7), end)
        self.inspect(valid, valid)
        for parts in (
            (text, header, pixels, end), (header, header, pixels, end), (header, end),
            (header, pixels, text, (b"IDAT", b""), end), (header, pixels, (b"IEND", b"x")),
            (header, (b"IDAT", b""), end), (header, (b"ABCD", b""), pixels, end),
            (header, (b"tE0t", b""), pixels, end), (header, palette, pixels, end),
            (palette_header, indexed, end), (palette_header, indexed, palette, end),
            (palette_header, palette, palette, indexed, end),
            (palette_header, (b"PLTE", b"\0" * 9), indexed, end),
            (palette_header, palette, (b"IDAT", zlib.compress(b"\0\x80" + bytes(65 * 512 - 2))), end),
            (interlaced, pixels, end),
        ):
            invalid = png(*parts)
            with self.subTest(chunks=[kind for kind, _ in parts]), self.assertRaises(SystemExit):
                self.inspect(invalid, invalid)
        for invalid in (raster()[:8] + b"\x7f\xff\xff\xff" + raster()[12:],
                        raster()[:-5] + bytes([raster()[-5] ^ 1]) + raster()[-4:]):
            with self.assertRaises(SystemExit):
                self.inspect(invalid, invalid)

    def test_requires_archive_root_path_metadata_and_frozen_bytes(self):
        image = raster()
        for options in ({"entry": None}, {"entry": "images/icon.png"},
                        {"metadata": "images/icon.png"}, {"metadata": None}):
            with self.subTest(options=options), self.assertRaises(SystemExit):
                self.inspect(image, image, **options)
        with self.assertRaisesRegex(SystemExit, "frozen Git blob"):
            self.inspect(image, raster(pixels=b"\1" + b"\0" * (513 * 512 - 1)))

    def test_reads_regular_blob_from_frozen_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.STDOUT)

            git("init", "-q")
            payload = root / "example.txt"
            payload.write_bytes(b"original bytes\n")
            git("add", payload.name)
            git("-c", "user.name=Package Test", "-c", "user.email=test@example.test", "commit", "-qm", "Initial file")
            frozen = git("rev-parse", "HEAD").decode().strip()
            payload.write_bytes(b"changed in the checkout\n")
            git("add", payload.name)
            git("-c", "user.name=Package Test", "-c", "user.email=test@example.test", "commit", "-qm", "Change file")
            with patch.object(package, "ROOT", root):
                self.assertEqual(package.committed_file(frozen, payload.name), b"original bytes\n")
                with self.assertRaisesRegex(SystemExit, "frozen commit"):
                    package.committed_file(frozen, "missing.txt")


class PackedReadmeTests(unittest.TestCase):
    def test_checks_versioned_install_structure_in_actual_zip_entry(self):
        install = "dotnet tool install KeelMatrix.CliCompletions --version 0.1.0"
        fence = "```"
        valid = f"## Install\n\n{fence}bash\n{install}\n{fence}\n"
        hidden = f"~~~markdown\n{valid}~~~\n"
        wrong = valid.replace("0.1.0", "0.1.1") + f"\n## Examples\n\n{fence}bash\n{install}\n{fence}\n"
        unrelated = valid.replace("## Install\n", "## Install\n\n## Examples\n")
        for readme in (valid, hidden, wrong, unrelated):
            with self.subTest(readme=readme), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "README.md"
                source.write_bytes(readme.encode("utf-8"))
                with ZipFile(BytesIO(), "w") as archive, patch.object(package, "PACKAGE_README", source):
                    archive.writestr("README.md", source.read_bytes())
                    if readme == valid:
                        package.check_readme(archive, "0.1.0", finalized=True)
                        source.write_bytes(b"Different project README")
                        with self.assertRaisesRegex(SystemExit, "differs"):
                            package.check_readme(archive, "0.1.0", finalized=True)
                    else:
                        with self.assertRaises(ValueError):
                            package.check_readme(archive, "0.1.0", finalized=True)


if __name__ == "__main__":
    unittest.main()
