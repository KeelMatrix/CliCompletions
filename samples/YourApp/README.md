# Sample Spectre CLI

Build the sample and put its apphost on PATH before generating completions.

```bash
export KEELMATRIX_NO_TELEMETRY=1
dotnet build samples/YourApp -c Release
export PATH="$PWD/samples/YourApp/bin/Release/net10.0:$PATH"
yourapp cli opencli > app.opencli.json
```

Follow the [tool quick start](../../README.md) to generate and source the script. The sample has a `repo` branch with alias `r`, an `add` command with alias `a`, and inherited `--target` (`-t`) and `--verbose` (`-v`) options. Type `yourapp repo --target 'https://example.test/path' add --q` and press Tab to complete `--quiet`. Try `yourapp r -t '-1 text' a` and press Tab twice to see the leaf name and alias after a completed scalar containing a blank.
