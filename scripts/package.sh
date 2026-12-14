#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
export KEELMATRIX_NO_TELEMETRY=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1

project=src/KeelMatrix.CliCompletions/KeelMatrix.CliCompletions.csproj
version=$(python3 -c 'import sys; sys.path.insert(0, "scripts"); from validate_release import project_version; print(project_version())')
sample="$PWD/samples/YourApp/bin/Release/net10.0/yourapp"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
package_dir="$scratch/packages"
pack_args=()
inspect_args=()
if [[ -n "${RELEASE_TAG-}" ]]; then
    python3 scripts/validate_release.py "$RELEASE_TAG"
    inspect_args+=(--release)
else
    python3 scripts/validate_release.py
fi
if [[ "${1-}" == --without-icon && $# == 1 && -z "${RELEASE_TAG-}" && ! -e icon.png && ! -L icon.png ]]; then
    pack_args+=(-p:PackageIcon=)
    inspect_args+=(--without-icon)
elif (( $# )); then
    printf '%s\n' 'Invalid package validation arguments.' >&2
    exit 2
fi

set -x
dotnet pack "$project" -c Release --no-build -o "$package_dir" "${pack_args[@]}"
python3 scripts/inspect_package.py "$package_dir" "${inspect_args[@]}"
(
    cd "$scratch"
    export DOTNET_CLI_HOME="$scratch/cli-home" NUGET_PACKAGES="$scratch/isolated-packages"
    mkdir consumer
    cd consumer
    cat > NuGet.config <<'EOF'
<configuration><packageSources><clear /><add key="isolated" value="../packages" /></packageSources></configuration>
EOF
    dotnet new tool-manifest
    dotnet tool install KeelMatrix.CliCompletions --version "$version" --configfile NuGet.config
    installed_version=$(dotnet tool run km-completions -- --version)
    [[ "$installed_version" == "$version" ]]
    help=$(dotnet tool run km-completions -- --help)
    [[ "$help" == *'--profile spectre-scalar-v1'* && "$help" == *'--diagnostics text|json'* ]]
    mkdir bin
    ln -s "$sample" bin/yourapp
    export PATH="$PWD/bin:$PATH"
    yourapp cli opencli > app.opencli.json
    dotnet tool run km-completions -- generate --input app.opencli.json --output app.bash --profile spectre-scalar-v1
    source ./app.bash
    complete -p yourapp
    read -r _ _ function_name _ <<< "$(complete -p yourapp)"
    COMP_WORDS=(yourapp repo add --q)
    COMP_CWORD=3
    COMP_LINE=
    "$function_name" yourapp --q ""
    [[ "${COMPREPLY[*]}" == --quiet ]]
)
# Only the official package path exports artifacts for a running workflow.
if [[ -n "${PACKAGE_OUTPUT-}" && "${#pack_args[@]}" == 0 ]]; then
    cp -- "$package_dir/KeelMatrix.CliCompletions.$version.nupkg" \
          "$package_dir/KeelMatrix.CliCompletions.$version.snupkg" "$PACKAGE_OUTPUT/"
fi
