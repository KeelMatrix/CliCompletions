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


def metadata_png(*, colour=6, depth=8, before=(), after=()):
    channels = (1, None, 3, 1, 2, None, 4)[colour]
    header = struct.pack(">IIBBBBB", 512, 512, depth, colour, 0, 0, 0)
    rows = bytes((1 + 64 * channels * depth) * 512)
    return png((b"IHDR", header), *before, (b"IDAT", zlib.compress(rows)), *after, (b"IEND", b""))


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

    def test_singleton_metadata_validity_placement_and_multiplicity(self):
        gamma = struct.pack(">I", 45455)
        chromaticities = struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)
        density = struct.pack(">IIB", 3780, 3780, 1)
        cases = (
            (b"gAMA", gamma, (gamma + b"\0", bytes(4), b"\x80\0\0\0")),
            (b"cHRM", chromaticities, (chromaticities[:-1], struct.pack(">II", 90000, 20000) + chromaticities[8:])),
            (b"sRGB", b"\3", (b"", b"\4", b"\0\0")),
            (b"sBIT", bytes([1, 2, 7, 8]), (bytes([8] * 3), bytes([1, 2, 0, 8]), bytes([1, 2, 9, 8]))),
            (b"pHYs", density, (density[:-1], density[:-1] + b"\2", b"\x80" + density[1:])),
            (b"bKGD", b"\0\xff" * 3, (bytes(4), b"\1\0" + bytes(4))),
        )
        for kind, payload, invalid in cases:
            singleton = (kind, payload)
            with self.subTest(chunk=kind):
                image = metadata_png(before=(singleton,))
                self.inspect(image, image)
            for label, image in (
                ("duplicate", metadata_png(before=(singleton, singleton))),
                ("after image data", metadata_png(after=(singleton,))),
                *((f"payload {value.hex()}", metadata_png(before=((kind, value),))) for value in invalid),
            ):
                with self.subTest(chunk=kind, defect=label), self.assertRaisesRegex(SystemExit, kind.decode()):
                    self.inspect(image, image)

        colour_chunks = ((b"sRGB", b"\0"), (b"gAMA", gamma), (b"cHRM", chromaticities))
        image = metadata_png(before=colour_chunks + ((b"pHYs", density[:-1] + b"\0"),))
        self.inspect(image, image)
        for kind, payload in ((b"gAMA", struct.pack(">I", 50000)),
                              (b"cHRM", struct.pack(">I", 31271) + chromaticities[4:])):
            for metadata in (((b"sRGB", b"\0"), (kind, payload)), ((kind, payload), (b"sRGB", b"\0"))):
                image = metadata_png(before=metadata)
                with self.subTest(chunk=kind, order=metadata), self.assertRaisesRegex(SystemExit, "agree with sRGB"):
                    self.inspect(image, image)

    def test_palette_and_colour_specific_metadata(self):
        palette = (b"PLTE", bytes(6))
        gamma = (b"gAMA", struct.pack(">I", 45455))
        density = (b"pHYs", struct.pack(">IIB", 3780, 3780, 1))
        alpha = (b"tRNS", b"\0")
        background = (b"bKGD", b"\1")
        significant = (b"sBIT", bytes([8] * 3))
        for before in (
            (gamma, significant, palette, density, alpha, background),
            (palette, (b"tRNS", b"\0\xff")),
        ):
            image = metadata_png(colour=3, depth=1, before=before)
            self.inspect(image, image)
        for before in (
            (palette, gamma), (palette, significant), (palette, (b"sRGB", b"\x01")),
            (alpha, palette), (background, palette), (alpha,), (background,),
            (palette, (b"tRNS", b"")), (palette, (b"tRNS", bytes(3))), (palette, alpha, alpha),
            (palette, (b"bKGD", b"\2")), (palette, (b"bKGD", b"\1\0")),
        ):
            image = metadata_png(colour=3, depth=1, before=before)
            with self.subTest(chunks=before), self.assertRaises(SystemExit):
                self.inspect(image, image)
        image = metadata_png(colour=3, depth=1, before=(palette,), after=(alpha,))
        with self.assertRaisesRegex(SystemExit, "misplaced PNG tRNS"):
            self.inspect(image, image)

        for colour, depth, count in ((0, 1, 1), (0, 16, 1), (2, 8, 3), (2, 16, 3), (4, 8, 1), (6, 16, 3)):
            sample = struct.pack(">H", (1 << depth) - 1)
            background = (b"bKGD", sample * count)
            significant = (b"sBIT", bytes([depth]) * (count + (colour in (4, 6))))
            palette_chunks = (palette,) if colour == 2 else ()
            before = (significant, *palette_chunks, background)
            transparency = (b"tRNS", sample * count)
            valid = before if colour in (4, 6) else (*before, transparency)
            with self.subTest(colour=colour, depth=depth):
                image = metadata_png(colour=colour, depth=depth, before=valid)
                self.inspect(image, image)
            invalid = [(b"bKGD", b"\0")]
            if colour in (4, 6):
                invalid.append(transparency)
            else:
                invalid.append((b"tRNS", sample * count + b"\0"))
            if depth < 16 and colour in (0, 2):
                invalid.append((b"tRNS", struct.pack(">H", 1 << depth) * count))
            for entry in invalid:
                image = metadata_png(colour=colour, depth=depth, before=(entry,))
                with self.subTest(colour=colour, depth=depth, entry=entry), self.assertRaises(SystemExit):
                    self.inspect(image, image)

        # A suggested truecolor palette must also precede these optional chunks.
        for kind in (b"bKGD", b"tRNS"):
            image = metadata_png(colour=2, before=((kind, bytes(6)), palette))
            with self.assertRaisesRegex(SystemExit, "invalid PNG palette"):
                self.inspect(image, image)

    def test_repeatable_text_metadata_and_unsupported_chunks(self):
        image = metadata_png(before=((b"tEXt", b"Comment\0"),),
                             after=((b"tEXt", b"Comment\0again\n"), (b"tEXt", b"\xe9" * 79 + b"\0caf\xe9")))
        self.inspect(image, image)
        for payload in (b"Comment", b"\0empty keyword", b"A" * 80 + b"\0", b" leading\0", b"trailing \0",
                        b"two  spaces\0", b"non\xa0breaking\0", b"bad\x7fkeyword\0", b"Comment\0null\0",
                        b"Comment\0control\x80"):
            image = metadata_png(after=((b"tEXt", payload),))
            with self.subTest(payload=payload), self.assertRaisesRegex(SystemExit, "invalid PNG tEXt"):
                self.inspect(image, image)
        for kind in (b"acTL", b"fcTL", b"fdAT", b"iCCP", b"eXIf", b"zTXt", b"iTXt", b"hIST", b"vpAg"):
            image = metadata_png(before=((kind, b""),))
            with self.subTest(chunk=kind), self.assertRaisesRegex(SystemExit, "Unsupported package icon PNG chunk"):
                self.inspect(image, image)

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
            blob = git("rev-parse", "HEAD:example.txt").decode().strip()
            git("update-index", "--cacheinfo", f"120000,{blob},example.txt")
            git("-c", "user.name=Package Test", "-c", "user.email=test@example.test", "commit", "-qm", "Use symlink mode")
            with patch.object(package, "ROOT", root):
                self.assertEqual(package.committed_file(frozen, payload.name), b"original bytes\n")
                with self.assertRaisesRegex(SystemExit, "frozen commit"):
                    package.committed_file(frozen, "missing.txt")
                with self.assertRaisesRegex(SystemExit, "regular file"):
                    package.committed_file("HEAD", payload.name)


if __name__ == "__main__":
    unittest.main()
