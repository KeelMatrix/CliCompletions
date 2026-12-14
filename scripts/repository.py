"""Check Git ignore coverage for ordinary build and IDE artifacts."""

from pathlib import Path
import subprocess
import tempfile

from validate_release import validate_source

PATHS = (".vs/workspace", ".idea/workspace.xml", ".vscode/settings.json", "src/x/bin/x",
         "src/x/obj/x", "src/x.csproj.user", "src/x.suo", "src/x.userprefs",
         "TestResults/result.trx", "artifacts/example.nupkg", "samples/run.log", ".env.local")


def missing_ignores(directory):
    return [
        path for path in PATHS
        if subprocess.run(["git", "check-ignore", "-q", "--", path], cwd=directory).returncode != 0
    ]


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    validate_source()
    missing = missing_ignores(root)
    if missing:
        raise SystemExit(f"Unignored generated paths: {', '.join(missing)}")
    with tempfile.TemporaryDirectory(prefix="km-ignore-") as directory:
        subprocess.run(["git", "init", "-q", directory], check=True)
        ignore = (root / ".gitignore").read_text().splitlines()
        (Path(directory) / ".gitignore").write_text("\n".join(line for line in ignore if line != ".vs/"))
        if missing_ignores(directory) != [".vs/workspace"]:
            raise SystemExit("Ignore negative control did not detect the missing .vs rule")
    print("Repository ignore checks passed")
