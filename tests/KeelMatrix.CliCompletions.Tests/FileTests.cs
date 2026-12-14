using System.Globalization;
using System.Text;
using System.Text.Json;

namespace KeelMatrix.CliCompletions.Tests;

public sealed class FileTests : IDisposable
{
    private const string Valid = """
        {"opencli":"0.1-draft","command":{"name":"app"}}
        """;
    private readonly DirectoryInfo work = Directory.CreateTempSubdirectory("km-completions-tests-");

    [Fact]
    public void ExactInputCapSucceedsAndOneOverPreservesExistingOutput()
    {
        var input = PathFor("input.json");
        var output = PathFor("complete.bash");
        File.WriteAllText(input, Valid.PadRight(8 * 1024 * 1024));
        Assert.Equal(0, Invoke(input, output).Exit);
        var prior = File.ReadAllBytes(output);
        File.AppendAllText(input, " ");
        var failure = Invoke(input, output, force: true);
        AssertError(failure, 3, "CC_LIMIT", null);
        Assert.Equal(prior, File.ReadAllBytes(output));
        NoOwnedTemps();
    }

    [Fact]
    public void ValidLargeModelCanExceedScriptCapWithoutChangingDestination()
    {
        var input = PathFor("aliases.json");
        var output = PathFor("complete.bash");
        var aliases = Enumerable.Range(0, 115_000).Select(index =>
            "a" + index.ToString("D6", CultureInfo.InvariantCulture) + new string('x', 57));
        var command = new { name = "leaf", aliases };
        var document = new { opencli = "0.1-draft", command = new { name = "app", commands = new[] { command } } };
        File.WriteAllText(input, JsonSerializer.Serialize(document));
        File.WriteAllText(output, "prior");
        Assert.True(new FileInfo(input).Length < Limits.Input);
        AssertError(Invoke(input, output, true), 3, "CC_LIMIT", null);
        Assert.Equal("prior", File.ReadAllText(output));
        NoOwnedTemps();
    }


    [Fact]
    public void GenerationAndCancellationCallTelemetryOnlyAfterCommit()
    {
        var input = PathFor("input.json");
        var output = PathFor("complete.bash");
        var calls = 0;
        void OnSuccess()
        {
            Assert.True(File.Exists(output));
            calls++;
        }

        File.WriteAllText(input, Valid);
        var success = Invoke(input, output, onCommitted: OnSuccess);
        Assert.Equal(0, success.Exit);
        Assert.Equal("Bash completion file generated." + Environment.NewLine, success.Output);
        Assert.Equal("", success.Error);
        Assert.Equal(1, calls);

        var previous = File.ReadAllBytes(output);
        using var cancelled = new CancellationTokenSource();
        cancelled.Cancel();
        AssertError(Invoke(input, output, true, OnSuccess, cancelled.Token), 130, "CC_CANCELLED", null);
        AssertError(Invoke(input, output, false, OnSuccess), 4, "CC_EXISTS", null);
        File.WriteAllText(input, Valid.Replace("0.1-draft", "invalid", StringComparison.Ordinal));
        AssertError(Invoke(input, output, true, OnSuccess), 2, "CC_VERSION", "/opencli");
        using var text = new StringWriter(CultureInfo.InvariantCulture);
        Assert.Equal(0, Program.Run(["--help"], text, TextWriter.Null, OnSuccess, CancellationToken.None));
        Assert.Equal(0, Program.Run(["--version"], text, TextWriter.Null, OnSuccess, CancellationToken.None));
        Assert.Equal(1, calls);
        Assert.Equal(previous, File.ReadAllBytes(output));
        NoOwnedTemps();
    }

    [Fact]
    public void InvalidFilesAndUsageNeverEchoPathsOrTouchDestination()
    {
        var input = PathFor("private-input.json");
        var output = PathFor("result.bash");
        File.WriteAllText(output, "prior");

        AssertError(Invoke(input, output, true), 4, "CC_IO", null);
        AssertError(Invoke(work.FullName, output, true), 4, "CC_IO", null);
        File.WriteAllText(input, Valid);
        AssertError(Invoke(input, PathFor("./private-input.json"), true), 4, "CC_IO", null);
        Assert.Equal(Valid, File.ReadAllText(input));
        var inputLink = PathFor("input-link.json");
        File.CreateSymbolicLink(inputLink, input);
        AssertError(Invoke(inputLink, input, true), 4, "CC_IO", null);
        Assert.Equal(Valid, File.ReadAllText(input));
        AssertError(Invoke(input, PathFor("missing/complete.bash"), true), 4, "CC_IO", null);
        AssertError(Invoke(input, work.FullName, true), 4, "CC_IO", null);

        var link = PathFor("result-link.bash");
        File.CreateSymbolicLink(link, output);
        AssertError(Invoke(input, link, true), 4, "CC_IO", null);
        var dangling = PathFor("dangling.bash");
        File.CreateSymbolicLink(dangling, PathFor("absent"));
        AssertError(Invoke(input, dangling, false), 4, "CC_IO", null);
        Assert.NotNull(new FileInfo(dangling).LinkTarget);

        using var stderr = new StringWriter(CultureInfo.InvariantCulture);
        Assert.Equal(2, Program.Run(["generate", "--diagnostics", "json", "--private-input"], TextWriter.Null,
            stderr, () => throw new InvalidOperationException(), CancellationToken.None));
        AssertError((2, "", stderr.ToString()), 2, "CC_USAGE", null);
        Assert.Equal("prior", File.ReadAllText(output));
        NoOwnedTemps();
    }

    [Theory]
    [InlineData("", "Expected the generate command.")]
    [InlineData("generate --private-value", "Unrecognized generation option or argument.")]
    [InlineData("generate --help --force", "Use help or version without generation options.")]
    [InlineData("generate --input", "Supply a value for --input.")]
    [InlineData("generate --input secret --input secret", "Specify --input only once.")]
    [InlineData("generate --force --force", "Specify --force only once.")]
    [InlineData("generate", "Supply the required --input option.")]
    [InlineData("generate --input secret", "Supply the required --output option.")]
    [InlineData("generate --input secret --output secret", "Supply the required --profile option.")]
    [InlineData("generate --input secret --output secret --profile secret", "Use spectre-scalar-v1 for --profile.")]
    [InlineData("generate --input secret --output secret --profile spectre-scalar-v1 --diagnostics secret", "Use text or json for --diagnostics.")]
    public void UsageGuidanceUsesOnlySafeArguments(string command, string expected)
    {
        var args = command.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        using var stdout = new StringWriter(CultureInfo.InvariantCulture);
        using var stderr = new StringWriter(CultureInfo.InvariantCulture);
        var exit = Program.Run(args, stdout, stderr, () => throw new InvalidOperationException(), CancellationToken.None);
        Assert.Equal(2, exit);
        Assert.Equal("", stdout.ToString());
        Assert.StartsWith($"CC_USAGE {expected}", stderr.ToString(), StringComparison.Ordinal);
        Assert.DoesNotContain("secret", stderr.ToString(), StringComparison.Ordinal);
        Assert.DoesNotContain("--private-value", stderr.ToString(), StringComparison.Ordinal);
    }

    [Fact]
    public void BeforeCommitFailureOwnsOnlyItsTemporaryFile()
    {
        var output = PathFor("out.bash");
        var other = PathFor(".km-completions-unrelated.tmp");
        File.WriteAllText(output, "prior");
        File.WriteAllText(other, "unrelated");
        using var cancelled = new CancellationTokenSource();
        var bytes = Encoding.UTF8.GetBytes("new");

        Assert.Throws<OperationCanceledException>(() =>
            LocalFiles.Commit(output, bytes, true, null, cancelled.Cancel, cancelled.Token));
        Assert.Throws<IOException>(() =>
            LocalFiles.Commit(output, bytes, true, null, () => throw new IOException(), CancellationToken.None));
        Assert.Equal("prior", File.ReadAllText(output));
        Assert.Equal("unrelated", File.ReadAllText(other));
        Assert.Single(Directory.GetFiles(work.FullName, "*.tmp"));
    }

    [Fact]
    public async Task NonForceWritersRaceWithoutOverwriting()
    {
        var output = PathFor("out.bash");
        using var barrier = new Barrier(2);
        int Commit(string body)
        {
            try
            {
                LocalFiles.Commit(output, Encoding.UTF8.GetBytes(body), false, null,
                    () => Assert.True(barrier.SignalAndWait(TimeSpan.FromSeconds(10))), CancellationToken.None);
                return 0;
            }
            catch (Diagnostic error) when (error.Code == Code.Exists)
            {
                return 4;
            }
        }

        var results = await Task.WhenAll(Task.Run(() => Commit("first")), Task.Run(() => Commit("second")));
        Assert.Contains(0, results);
        Assert.Contains(4, results);
        Assert.Equal(results[0] == 0 ? "first" : "second", File.ReadAllText(output));
        NoOwnedTemps();
    }

    public void Dispose() => work.Delete(recursive: true);

    private string PathFor(string name) => Path.Combine(work.FullName, name);

    private void NoOwnedTemps() => Assert.Empty(Directory.GetFiles(work.FullName, ".km-completions-*.tmp"));

    private static (int Exit, string Output, string Error) Invoke(
        string input, string output, bool force = false, Action? onCommitted = null, CancellationToken cancellationToken = default)
    {
        string[] args = ["generate", "--input", input, "--output", output, "--profile", "spectre-scalar-v1", "--diagnostics", "json"];
        if (force)
        {
            args = [.. args, "--force"];
        }
        using var stdout = new StringWriter(CultureInfo.InvariantCulture);
        using var stderr = new StringWriter(CultureInfo.InvariantCulture);
        var exit = Program.Run(args, stdout, stderr, onCommitted ?? (() => { }), cancellationToken);
        return (exit, stdout.ToString(), stderr.ToString());
    }

    private static void AssertError((int Exit, string Output, string Error) result, int exit, string code, string? pointer)
    {
        Assert.Equal(exit, result.Exit);
        Assert.Equal("", result.Output);
        using var error = JsonDocument.Parse(result.Error);
        var json = error.RootElement;
        Assert.Equal(4, json.EnumerateObject().Count());
        Assert.Equal(1, json.GetProperty("schemaVersion").GetInt32());
        Assert.Equal("error", json.GetProperty("status").GetString());
        Assert.Equal(code, json.GetProperty("code").GetString());
        Assert.Equal(pointer, json.GetProperty("jsonPointer").GetString());
    }
}
