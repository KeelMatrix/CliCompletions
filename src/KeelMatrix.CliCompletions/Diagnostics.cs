using System.Text.Json;

namespace KeelMatrix.CliCompletions;

internal enum Code
{
    Usage,
    Json,
    Version,
    Profile,
    Ambiguous,
    Limit,
    Exists,
    Io,
    Cancelled,
}

internal sealed class Diagnostic(Code code, string? pointer = null, string? guidance = null) : Exception
{
    internal Code Code { get; } = code;
    internal string? Pointer { get; } = pointer;

    internal int ExitCode => Code switch
    {
        Code.Limit => 3,
        Code.Exists or Code.Io => 4,
        Code.Cancelled => 130,
        _ => 2,
    };

    internal void Write(TextWriter writer, bool json)
    {
        var name = $"CC_{Code.ToString().ToUpperInvariant()}";
        if (json)
        {
            writer.WriteLine(JsonSerializer.Serialize(new
            {
                schemaVersion = 1,
                status = "error",
                code = name,
                jsonPointer = Pointer,
            }));
            return;
        }

        var message = Code switch
        {
            Code.Usage => $"{guidance} Run km-completions --help.",
            Code.Json => "Invalid JSON or UTF-8.",
            Code.Version => "Unsupported OpenCLI version.",
            Code.Profile => "Input is outside the spectre-scalar-v1 profile.",
            Code.Ambiguous => "An option or command spelling is ambiguous.",
            Code.Limit => "A generation limit was exceeded.",
            Code.Exists => "The output file already exists.",
            Code.Cancelled => "Generation cancelled.",
            _ => "Could not read input or commit the output file.",
        };
        writer.WriteLine(Pointer is null ? $"{name} {message}" : $"{name} {message} ({Pointer})");
    }
}

internal static class Limits
{
    internal const int Input = 8 * 1024 * 1024;
    internal const int JsonDepth = 96;
    internal const int CommandDepth = 32;
    internal const int Commands = 2_000;
    internal const int Options = 20_000;
    internal const int EffectiveOptions = 100_000;
    internal const int Choices = 20_000;
    internal const int ChoicesPerOption = 1_024;
    internal const int Metadata = 1024 * 1024;
    internal const int Output = 16 * 1024 * 1024;
}
