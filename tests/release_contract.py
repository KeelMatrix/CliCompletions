"""Exercise the publication gate against finalized and incomplete release fixtures."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_release import README_MARKERS, validate_contract, validate_readme


class ReleaseContractTests(unittest.TestCase):
    def test_finalized_release_and_negative_controls(self):
        readme = "## Install\ndotnet tool install KeelMatrix.CliCompletions --version 0.1.0\n"
        changelog = "## 0.1.0 - 2026-01-01\n\n### Added\n\n- Generate a completion file.\n"
        validate_contract("v0.1.0", "0.1.0", readme, changelog)
        for marker in README_MARKERS:
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                validate_contract("v0.1.0", "0.1.0", readme + marker, changelog)
            with self.assertRaises(ValueError):
                validate_readme(readme + marker, "0.1.0", finalized=True)
        for invalid in (
            changelog.replace("0.1.0 - 2026-01-01", "Unreleased"),
            changelog.replace("0.1.0 - 2026-01-01", "0.1.0 - Planned"),
            changelog.replace("2026-01-01", "2026-02-31"),
            changelog.replace("0.1.0 -", "0.1.1 -"),
            changelog.replace("Generate", "Previously, the tool would generate"),
            changelog.replace("Added", "Fixed"),
        ):
            with self.subTest(changelog=invalid), self.assertRaises(ValueError):
                validate_contract("v0.1.0", "0.1.0", readme, invalid)
        with self.assertRaises(ValueError):
            validate_contract("v0.1.1", "0.1.0", readme, changelog)
        with self.assertRaises(ValueError):
            validate_contract("v0.1.0", "0.1.0", readme.replace("0.1.0", "0.1.1"), changelog)


if __name__ == "__main__":
    unittest.main()
