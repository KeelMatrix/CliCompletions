"""Exercise the publication gate against finalized and incomplete release fixtures."""

from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import validate_release as release


VERSION = "0.1.0"
TAG = "v" + VERSION
INSTALL = "dotnet tool install KeelMatrix.CliCompletions --version 0.1.0"
README = f"## Install\n\nInstall the tool from NuGet.\n\n```bash\n{INSTALL}\n```\n"
NOTES = "### Added\n\n- Generate a completion file."
CHANGELOG = f"## [0.1.0] - 2026-01-01\n\n{NOTES}\n"


class ReleaseContractTests(unittest.TestCase):
    def test_single_finalized_version_supplies_the_notes(self):
        other = "## [Unreleased]\n\n- A later change.\n\n## [0.1.01] - Planned\n\n"
        self.assertEqual(release.validate_contract(TAG, VERSION, README, other + CHANGELOG), NOTES)

    def test_each_conflicting_target_is_rejected_in_either_order(self):
        for other in ("## [0.1.0] - Planned", "## 0.1.0 - Planned", "## [0.1.0]",
                      "  ##\t[0.1.0] - Unreleased", "## [Unreleased] - 0.1.0",
                      "## [0.1.0] - 2026-01-01"):
            for changelog in (f"{other}\n\n{CHANGELOG}", f"{CHANGELOG}\n{other}\n"):
                with self.subTest(changelog=changelog), self.assertRaisesRegex(ValueError, "exactly one"):
                    release.validate_contract(TAG, VERSION, README, changelog)

    def test_release_rejects_invalid_identity_date_or_notes(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for changelog in (
            CHANGELOG.replace("[0.1.0] - 2026-01-01", "[Unreleased]"),
            CHANGELOG.replace("2026-01-01", "Planned"),
            CHANGELOG.replace("2026-01-01", "2026-02-31"),
            CHANGELOG.replace("2026-01-01", tomorrow),
            CHANGELOG.replace("[0.1.0]", "0.1.0"),
            CHANGELOG.replace("[0.1.0]", "[0.1.1]"),
            CHANGELOG.replace("Generate", "Previously, the tool would generate"),
            CHANGELOG.replace("Added", "Fixed"),
        ):
            with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                release.validate_contract(TAG, VERSION, README, changelog)
        for tag in ("v0.1.1", "0.1.0", "v0.01.0", "v0.1.0-rc"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.validate_contract(tag, VERSION, README, CHANGELOG)
        with self.assertRaises(ValueError):
            release.validate_contract(TAG, "0.1.1", README, CHANGELOG)

    def test_hidden_entries_and_alternate_headings_cannot_supply_release_notes(self):
        for changelog in (
            f"```markdown\n{CHANGELOG}```\n",
            f"<!--\n{CHANGELOG}-->\n",
            CHANGELOG.replace("- Generate a completion file.", "~~~\n- Hidden.\n~~~"),
            CHANGELOG.replace("- Generate a completion file.", "<!--\n- Hidden.\n-->"),
            CHANGELOG.replace("### Added\n\n- Generate a completion file.", "- Outside Added.\n\n### Added"),
            CHANGELOG.replace("- Generate a completion file.", "- [hidden]: https://example.test"),
        ):
            with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                release.validate_contract(TAG, VERSION, README, changelog)
        for heading in ("[0.1.0] - Planned\n-----------------", "# [0.1.0] - Planned",
                        "### [0.1.0] - Planned", "<h2>[0.1.0] - Planned</h2>",
                        "> ## [0.1.0] - Planned", "- ## [0.1.0] - Planned"):
            for changelog in (f"{heading}\n\n{CHANGELOG}", f"{CHANGELOG}\n{heading}\n"):
                with self.subTest(changelog=changelog), self.assertRaises(ValueError):
                    release.validate_contract(TAG, VERSION, README, changelog)

    def test_install_heading_and_command_must_be_visible_in_the_same_section(self):
        release.validate_readme(README.replace("```", "~~~"), VERSION, finalized=True)
        for readme in (
            f"~~~markdown\n## Install\n\n{INSTALL}\n~~~\n",
            f"~~~markdown\n{README}~~~\n",
            f"<!--\n{README}-->\n",
            f"<details>\n\n{README}\n</details>\n",
            f"    ## Install\n    {INSTALL}\n",
            f"> ## Install\n> {INSTALL}\n",
            README.replace("Install the tool from NuGet.", "## Examples\n\nInstall the tool from NuGet."),
            README.replace("bash", "markdown"),
            README.replace(INSTALL, f"# {INSTALL}"),
            README.replace(VERSION, "0.1.1") + f"\n## Examples\n\n```bash\n{INSTALL}\n```\n",
            README.replace(VERSION, "0.1.1") + f"\n```bash\n{INSTALL}\n```\n",
            README.replace(INSTALL, f"cat <<'EOF'\n{INSTALL}\nEOF"),
            README.replace("```\n", ""),
        ):
            with self.subTest(readme=readme), self.assertRaises(ValueError):
                release.validate_readme(readme, VERSION, finalized=True)

    def test_root_and_pack_input_independently_enforce_version_and_release_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project_readme = root / "src" / "README.md"
            project_readme.parent.mkdir()
            root_readme = root / "README.md"
            changelog = root / "CHANGELOG.md"
            changelog.write_text(CHANGELOG)
            with patch.multiple(release, ROOT=root, PACKAGE_README=project_readme), \
                    patch.object(release, "project_version", return_value=VERSION):
                root_readme.write_text(README)
                project_readme.write_text(README)
                self.assertEqual(release.validate_source(TAG), NOTES)
                for readme in (root_readme, project_readme):
                    for defect in (*(README + marker for marker in release.README_MARKERS),
                                   README.replace(VERSION, "0.1.1")):
                        readme.write_text(defect)
                        with self.subTest(path=readme, defect=defect), self.assertRaises(ValueError):
                            release.validate_source(TAG)
                        readme.write_text(README)
                for readme in (root_readme, project_readme):
                    readme.write_text(README.replace("## Install", "## Installation (Coming Soon)") + "\n"
                                      + "\n".join(release.README_MARKERS[:2]))
                changelog.write_text(CHANGELOG.replace("2026-01-01", "Planned"))
                self.assertIsNone(release.validate_source())
                with self.assertRaises(ValueError):
                    release.validate_source(TAG)


if __name__ == "__main__":
    unittest.main()
