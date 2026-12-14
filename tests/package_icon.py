"""Check official package inspection with in-memory PNG data and Git fixtures."""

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


if __name__ == "__main__":
    unittest.main()
