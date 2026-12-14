"""Fail validation when NuGet reports vulnerable dependencies or audit problems."""

import json
import subprocess

result = subprocess.check_output(
    ["dotnet", "package", "list", "--include-transitive", "--vulnerable", "--no-restore", "--format", "json"],
    text=True,
)
print(result, end="")
report = json.loads(result)
if report.get("problems") or report.get("sources") != ["https://api.nuget.org/v3/index.json"]:
    raise SystemExit("NuGet advisory query did not use the expected source successfully")
if not report.get("projects") or any(project.get("frameworks") for project in report["projects"]):
    raise SystemExit("NuGet reported vulnerable packages or did not audit any project")
