using System.Reflection;
using System.Security;
#if !DEBUG
using KeelMatrix.Telemetry;
#endif

namespace KeelMatrix.CliCompletions;

internal static class Program
{
    private const string Profile = "spectre-scalar-v1";
    private const string Help = """
        Generate a self-contained Bash completion file from a saved Spectre OpenCLI export.

        km-completions generate --input <file> --output <file> --profile spectre-scalar-v1
                                [--force] [--diagnostics text|json]
        km-completions --help
        km-completions --version

        Use a saved Spectre.Console.Cli 0.57.2 OpenCLI 0.1-draft export with
        case-sensitive names, flags, and scalar values. Source the result in
        GNU Bash 5.2 on Debian 13 Linux x64. Invoke the target by its exported
        executable name or an explicit root alias. Use the default Bash word
        breaks and an unquoted current token. Quote completed option values
        containing ':', '=' or '@' before a subcommand.

        --force              Replace an existing regular output file.
        --diagnostics MODE   Write error diagnostics as text (default) or JSON.
        """;

    private static int Main(string[] args)
    {
        using var cancellation = new CancellationTokenSource();
        ConsoleCancelEventHandler handler = (_, args) =>
        {
            args.Cancel = true;
            cancellation.Cancel();
        };
        Console.CancelKeyPress += handler;
        try
        {
            return Run(args, Console.Out, Console.Error, TrackSuccessfulGeneration, cancellation.Token);
        }
        finally
        {
            Console.CancelKeyPress -= handler;
        }
    }

    internal static int Run(
        string[] args, TextWriter stdout, TextWriter stderr, Action onCommitted, CancellationToken cancellationToken)
    {
        if (args is ["--help"] or ["generate", "--help"])
        {
            stdout.WriteLine(Help);
            return 0;
        }
        if (args is ["--version"])
        {
            var version = typeof(Program).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion;
            stdout.WriteLine(version.Split('+', 2)[0]);
            return 0;
        }

        var json = false;
        for (var index = 1; index < args.Length - 1; index++)
        {
            if (args[index] == "--diagnostics")
            {
                json = args[index + 1] == "json";
                break;
            }
        }

        try
        {
            var (input, output, force) = Parse(args);
            var paths = LocalFiles.Resolve(input, output);
            var (bytes, identity) = LocalFiles.Read(paths.Input, cancellationToken);
            var model = OpenCli.Read(bytes, cancellationToken);
            var script = BashEmitter.Generate(model, cancellationToken);
            LocalFiles.Commit(paths.Output, script, force, identity, beforeCommit: null, cancellationToken);
        }
        catch (Diagnostic diagnostic)
        {
            return Report(diagnostic, stderr, json);
        }
        catch (OperationCanceledException)
        {
            return Report(new Diagnostic(Code.Cancelled), stderr, json);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException
            or NotSupportedException or SecurityException or EntryPointNotFoundException or DllNotFoundException)
        {
            return Report(new Diagnostic(Code.Io), stderr, json);
        }

        onCommitted();
        stdout.WriteLine("Bash completion file generated.");
        return 0;
    }

    private static (string Input, string Output, bool Force) Parse(string[] args)
    {
        if (args.Length == 0 || args[0] != "generate")
        {
            throw new Diagnostic(Code.Usage);
        }

        var flags = new Dictionary<string, string?>(StringComparer.Ordinal);
        for (var index = 1; index < args.Length; index++)
        {
            var key = args[index];
            if (key == "--force" && flags.TryAdd(key, null))
            {
                continue;
            }
            if (key is not ("--input" or "--output" or "--profile" or "--diagnostics")
                || ++index >= args.Length || args[index].Length == 0
                || args[index].StartsWith("--", StringComparison.Ordinal)
                || !flags.TryAdd(key, args[index]))
            {
                throw new Diagnostic(Code.Usage);
            }
        }

        if (!flags.TryGetValue("--input", out var input) || !flags.TryGetValue("--output", out var output)
            || flags.GetValueOrDefault("--profile") != Profile
            || flags.GetValueOrDefault("--diagnostics") is not (null or "text" or "json"))
        {
            throw new Diagnostic(Code.Usage);
        }
        return (input!, output!, flags.ContainsKey("--force"));
    }

    private static int Report(Diagnostic diagnostic, TextWriter stderr, bool json)
    {
        diagnostic.Write(stderr, json);
        return diagnostic.ExitCode;
    }

#if !DEBUG
    private static readonly Lazy<Client> Telemetry = new(() => new Client("clicompletions", typeof(Program)));
#endif

    private static void TrackSuccessfulGeneration()
    {
#if !DEBUG
        var client = Telemetry.Value;
        client.TrackActivation();
        client.TrackHeartbeat();
#endif
    }
}
