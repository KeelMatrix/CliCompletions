using System.Globalization;
using System.Security.Cryptography;
using System.Text;

namespace KeelMatrix.CliCompletions;

internal static class BashEmitter
{
    private const string FunctionPlaceholder = "__KM_FUNCTION__00000000000000000000";
    private const string FunctionPrefix = "_km_completions_";
    private static readonly string[] Template = ReadTemplate();

    internal static ReadOnlyMemory<byte> Generate(Command root, CancellationToken cancellationToken)
    {
        using var output = new BoundedScript(cancellationToken);
        var choiceOptions = new List<Option>();
        var functionOffsets = new List<int>(2);
        var nextNode = 0;
        foreach (var line in Template)
        {
            switch (line)
            {
                case "__KM_NODES__":
                    WriteCommand(root, output, choiceOptions, ref nextNode);
                    break;
                case "__KM_CHOICES__":
                    for (var index = 0; index < choiceOptions.Count; index++)
                    {
                        output.Write($"            {Number(index + 2)}) choices=(");
                        WriteWords(output, choiceOptions[index].Choices);
                        output.Line(") ;;");
                    }
                    break;
                default:
                    if (line.Contains("__KM_ROOTS__", StringComparison.Ordinal))
                    {
                        output.Line(line.Replace("__KM_ROOTS__", string.Join(' ', root.Spellings.Select(Quote)), StringComparison.Ordinal));
                        break;
                    }
                    var placeholder = line.IndexOf("__KM_FUNCTION__", StringComparison.Ordinal);
                    if (placeholder != -1)
                    {
                        output.Write(line[..placeholder]);
                        functionOffsets.Add(output.Length);
                        output.Write(FunctionPlaceholder);
                        var suffix = line[(placeholder + "__KM_FUNCTION__".Length)..];
                        if (suffix.EndsWith("__KM_REGISTRATION__", StringComparison.Ordinal))
                        {
                            output.Write(suffix[..^"__KM_REGISTRATION__".Length]);
                            WriteWords(output, root.Spellings);
                            output.Line("");
                            break;
                        }
                        output.Line(suffix);
                        break;
                    }
                    output.Line(line);
                    break;
            }
        }

        var script = output.Bytes;
        var hash = Convert.ToHexStringLower(SHA256.HashData(script.Span));
        var identity = FunctionPrefix + hash[..(FunctionPlaceholder.Length - FunctionPrefix.Length)];
        foreach (var offset in functionOffsets)
        {
            Encoding.ASCII.GetBytes(identity, script.Span[offset..]);
        }
        return script;
    }

    private static void WriteCommand(Command command, BoundedScript output, List<Option> choiceOptions, ref int nextNode)
    {
        var node = nextNode++;
        output.Line($"                {Number(node)})");
        if (command.Hidden)
        {
            output.Line("                    return 0 ;;");
            return;
        }

        var childNode = nextNode;
        foreach (var child in command.Children)
        {
            foreach (var spelling in child.Spellings)
            {
                output.Line($"                    children[{Quote("x" + spelling)}]={Number(childNode)}");
            }
            if (!child.Hidden)
            {
                output.Write("                    child_names+=(");
                WriteWords(output, child.Spellings);
                output.Line(")");
            }
            childNode += NodeCount(child);
        }

        foreach (var option in command.Options)
        {
            // The document grammar accepts a wider spelling set than the
            // pinned tokenizer can consume. Keep those names out of Bash state.
            var spellings = Array.FindAll(option.Spellings, IsProducerOption);
            if (spellings.Length == 0)
            {
                continue;
            }

            var value = option.TakesValue ? 1 : 0;
            if (!option.Hidden && option.Choices.Length > 0)
            {
                value = choiceOptions.Count + 2;
                choiceOptions.Add(option);
            }
            foreach (var spelling in spellings)
            {
                output.Line($"                    options[{Quote("x" + spelling)}]={Number(value)}");
            }
            if (!option.Hidden)
            {
                output.Write("                    option_names+=(");
                WriteWords(output, spellings);
                output.Line(")");
            }
        }
        output.Line("                    ;;");

        foreach (var child in command.Children)
        {
            WriteCommand(child, output, choiceOptions, ref nextNode);
        }
    }

    private static bool IsProducerOption(string spelling) =>
        spelling.Length == 2 ? char.IsAsciiLetter(spelling[1])
        : spelling.Length >= 4 && char.IsAsciiLetter(spelling[2]);

    private static int NodeCount(Command command)
    {
        var count = 1;
        if (!command.Hidden)
        {
            foreach (var child in command.Children)
            {
                count += NodeCount(child);
            }
        }
        return count;
    }

    private static void WriteWords(BoundedScript output, string[] words)
    {
        for (var index = 0; index < words.Length; index++)
        {
            if (index > 0)
            {
                output.Write(" ");
            }
            output.Write(Quote(words[index]));
        }
    }

    private static string Quote(string value) => "'" + value.Replace("'", "'\\''", StringComparison.Ordinal) + "'";

    private static string Number(int value) => value.ToString(CultureInfo.InvariantCulture);

    private static string[] ReadTemplate()
    {
        using var stream = typeof(BashEmitter).Assembly.GetManifestResourceStream("KeelMatrix.CliCompletions.Completion.bash")!;
        using var reader = new StreamReader(stream);
        var lines = new List<string>();
        while (reader.ReadLine() is { } line)
        {
            lines.Add(line);
        }
        return [.. lines];
    }
}

internal sealed class BoundedScript(CancellationToken cancellationToken) : IDisposable
{
    private readonly MemoryStream stream = new(4096);

    internal int Length => (int)stream.Length;
    internal Memory<byte> Bytes => stream.GetBuffer().AsMemory(0, Length);

    internal void Line(string line)
    {
        Write(line);
        Write("\n");
    }

    internal void Write(string value)
    {
        cancellationToken.ThrowIfCancellationRequested();
        var length = Encoding.UTF8.GetByteCount(value);
        var start = Length;
        if (length > Limits.Output - start)
        {
            throw new Diagnostic(Code.Limit);
        }
        stream.SetLength(start + length);
        Encoding.UTF8.GetBytes(value, stream.GetBuffer().AsSpan(start, length));
    }

    public void Dispose() => stream.Dispose();
}
