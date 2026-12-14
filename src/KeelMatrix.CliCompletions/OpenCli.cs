using System.Buffers;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Unicode;

namespace KeelMatrix.CliCompletions;

internal sealed record Command(
    string[] Spellings,
    bool Hidden,
    IReadOnlyList<Command> Children,
    IReadOnlyList<Option> Options);

internal sealed record Option(string[] Spellings, bool Hidden, bool TakesValue, string[] Choices);

internal sealed class OpenCli(CancellationToken cancellationToken)
{
    private static readonly SearchValues<char> OptionCharacters = SearchValues.Create("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-");
    private static readonly UTF8Encoding StrictUtf8 = new(false, true);
    private enum Shape { None, Document, Info, Command, Option, Argument, Arity, Metadata }

    private sealed record Field(string Name, Shape Shape = Shape.None, bool Items = false);

    // The same schema enforces allowed keys and locates text even when its JSON type is wrong.
    private static readonly Dictionary<Shape, Field[]> Fields = new()
    {
        [Shape.Document] = [new("opencli"), new("command", Shape.Command), new("info", Shape.Info)],
        [Shape.Info] = [new("title"), new("version"), new("description")],
        [Shape.Command] = [new("name"), new("aliases", Items: true), new("commands", Shape.Command, true),
            new("options", Shape.Option, true), new("arguments", Shape.Argument, true), new("description"),
            new("hidden"), new("examples", Items: true), new("metadata", Shape.Metadata, true)],
        [Shape.Option] = [new("name"), new("aliases", Items: true), new("arguments", Shape.Argument, true),
            new("description"), new("hidden"), new("recursive"), new("required"), new("group"),
            new("metadata", Shape.Metadata, true)],
        [Shape.Argument] = [new("name"), new("arity", Shape.Arity), new("acceptedValues", Items: true),
            new("required"), new("hidden"), new("description"), new("group"), new("metadata", Shape.Metadata, true)],
        [Shape.Arity] = [new("minimum"), new("maximum")],
        [Shape.Metadata] = [new("name"), new("value")],
    };

    private int commandCount;
    private int spellingCount;
    private int effectiveCount;
    private int choiceCount;

    internal static Command Read(ReadOnlyMemory<byte> input, CancellationToken cancellationToken)
    {
        if (input.Span.StartsWith("\uFEFF"u8))
        {
            input = input[3..];
        }

        try
        {
            var reader = new Utf8JsonReader(input.Span, new JsonReaderOptions { MaxDepth = Limits.JsonDepth + 1 });
            while (reader.Read())
            {
                cancellationToken.ThrowIfCancellationRequested();
                if (reader.TokenType is JsonTokenType.StartObject or JsonTokenType.StartArray)
                {
                    CheckLimit(reader.CurrentDepth + 1, Limits.JsonDepth, null);
                }
            }

            using var document = JsonDocument.Parse(input, new JsonDocumentOptions { MaxDepth = Limits.JsonDepth });
            var profile = new OpenCli(cancellationToken);
            // Framing establishes whether a pointer is reliable. Decode strings
            // before semantic validation if the input can contain bad text.
            if (!Utf8.IsValid(input.Span) || input.Span.IndexOf("\\u"u8) >= 0)
            {
                profile.ValidateText(document.RootElement, "", Shape.Document);
            }
            return profile.ReadDocument(document.RootElement);
        }
        catch (JsonException)
        {
            throw new Diagnostic(Code.Json);
        }
    }

    private void ValidateText(JsonElement element, string pointer, Shape shape = Shape.None, bool items = false)
    {
        cancellationToken.ThrowIfCancellationRequested();
        switch (element.ValueKind)
        {
            case JsonValueKind.String:
                _ = String(element, pointer);
                break;
            case JsonValueKind.Object:
                foreach (var property in element.EnumerateObject())
                {
                    var name = PropertyName(property, pointer);
                    var field = items ? null : FindField(shape, name);
                    if (field is null)
                    {
                        ValidateText(property.Value, pointer);
                    }
                    else
                    {
                        ValidateText(property.Value, pointer + "/" + field.Name, field.Shape, field.Items);
                    }
                }
                break;
            case JsonValueKind.Array:
                var index = 0;
                foreach (var item in element.EnumerateArray())
                {
                    ValidateText(item, items ? At(pointer, index) : pointer, items ? shape : Shape.None);
                    index++;
                }
                break;
        }
    }

    private Command ReadDocument(JsonElement document)
    {
        Object(document, "", Shape.Document);
        if (RequiredText(Property(document, "opencli"), "/opencli") != "0.1-draft")
        {
            throw new Diagnostic(Code.Version, "/opencli");
        }

        var info = Property(document, "info");
        if (!IsMissing(info))
        {
            Object(info, "/info", Shape.Info);
            DescriptiveFields(info, "/info", "title", "version", "description");
        }

        return ReadCommand(Property(document, "command"), "/command", 1, new HashSet<string>(StringComparer.Ordinal));
    }

    private Command ReadCommand(JsonElement node, string pointer, int depth, HashSet<string> inherited)
    {
        cancellationToken.ThrowIfCancellationRequested();
        CheckLimit(depth, Limits.CommandDepth, pointer);
        CheckLimit(++commandCount, Limits.Commands, pointer);
        Object(node, pointer, Shape.Command);
        var spellings = Spellings(node, pointer, isOption: false);
        var hidden = Flag(node, "hidden", pointer);
        DescriptiveFields(node, pointer, "description");
        Metadata(node, pointer);
        var examples = Array(node, "examples", pointer);
        var exampleIndex = 0;
        foreach (var example in Elements(examples))
        {
            cancellationToken.ThrowIfCancellationRequested();
            BoundedText(example, At(pointer + "/examples", exampleIndex), allowNull: false);
            exampleIndex++;
        }

        var arguments = Array(node, "arguments", pointer);
        var children = Array(node, "commands", pointer);
        if (Count(children) > 0 && Count(arguments) > 0)
        {
            throw new Diagnostic(Code.Profile, pointer + "/arguments");
        }
        var argumentIndex = 0;
        foreach (var argument in Elements(arguments))
        {
            _ = ReadArgument(argument, At(pointer + "/arguments", argumentIndex), isOption: false);
            argumentIndex++;
        }

        var options = new List<Option>();
        var optionArray = Array(node, "options", pointer);
        var spellingsInScope = new HashSet<string>(inherited, StringComparer.Ordinal);
        var optionElementIndex = 0;
        foreach (var optionElement in Elements(optionArray))
        {
            var optionPointer = At(pointer + "/options", optionElementIndex);
            var option = ReadOption(optionElement, optionPointer);
            foreach (var spelling in option.Spellings)
            {
                if (!spellingsInScope.Add(spelling))
                {
                    throw new Diagnostic(Code.Ambiguous, optionPointer);
                }
            }
            options.Add(option);
            optionElementIndex++;
        }
        effectiveCount += spellingsInScope.Count;
        CheckLimit(effectiveCount, Limits.EffectiveOptions, pointer + "/options");

        var names = new HashSet<string>(StringComparer.Ordinal);
        var commands = new List<Command>();
        var childElementIndex = 0;
        foreach (var childElement in Elements(children))
        {
            var childPointer = At(pointer + "/commands", childElementIndex);
            var child = ReadCommand(childElement, childPointer, depth + 1, spellingsInScope);
            foreach (var spelling in child.Spellings)
            {
                if (!names.Add(spelling))
                {
                    throw new Diagnostic(Code.Ambiguous, childPointer);
                }
            }
            commands.Add(child);
            childElementIndex++;
        }

        commands.Sort((left, right) => StringComparer.Ordinal.Compare(left.Spellings[0], right.Spellings[0]));
        options.Sort((left, right) => StringComparer.Ordinal.Compare(left.Spellings[0], right.Spellings[0]));
        return new Command(spellings, hidden, commands, options);
    }

    private Option ReadOption(JsonElement option, string pointer)
    {
        cancellationToken.ThrowIfCancellationRequested();
        Object(option, pointer, Shape.Option);
        var spellings = Spellings(option, pointer, isOption: true);
        var hidden = Flag(option, "hidden", pointer);
        _ = Flag(option, "recursive", pointer);
        _ = Flag(option, "required", pointer);
        DescriptiveFields(option, pointer, "description", "group");
        Metadata(option, pointer);

        var arguments = Array(option, "arguments", pointer);
        var count = Count(arguments);
        if (count > 1)
        {
            throw new Diagnostic(Code.Profile, pointer + "/arguments");
        }
        return new Option(spellings, hidden, count == 1,
            count == 1 ? ReadArgument(arguments[0], pointer + "/arguments/0", isOption: true) : []);
    }

    private string[] ReadArgument(JsonElement argument, string pointer, bool isOption)
    {
        cancellationToken.ThrowIfCancellationRequested();
        Object(argument, pointer, Shape.Argument);
        var required = Flag(argument, "required", pointer, defaultValue: true);
        _ = Flag(argument, "hidden", pointer);
        DescriptiveFields(argument, pointer, "name", "description", "group");
        Metadata(argument, pointer);

        var arity = Property(argument, "arity");
        Object(arity, pointer + "/arity", Shape.Arity);
        if (!IsOne(Property(arity, "minimum")) || !IsOne(Property(arity, "maximum")) || (isOption && !required))
        {
            throw new Diagnostic(Code.Profile, pointer + "/arity");
        }

        var values = Array(argument, "acceptedValues", pointer);
        var valuesPointer = pointer + "/acceptedValues";
        var count = Count(values);
        if (isOption)
        {
            CheckLimit(count, Limits.ChoicesPerOption, valuesPointer);
        }
        CheckLimit(choiceCount += count, Limits.Choices, valuesPointer);
        var choices = new SortedSet<string>(StringComparer.Ordinal);
        var index = 0;
        foreach (var item in Elements(values))
        {
            cancellationToken.ThrowIfCancellationRequested();
            var value = RequiredText(item, At(valuesPointer, index++));
            if (value.Length is 0 or > 256 || !value.All(IsChoiceCharacter))
            {
                throw new Diagnostic(Code.Profile, At(valuesPointer, index - 1));
            }
            choices.Add(value);
        }
        return [.. choices];
    }

    private string[] Spellings(JsonElement node, string pointer, bool isOption)
    {
        var name = Token(Property(node, "name"), pointer + "/name", isOption);
        var aliases = Array(node, "aliases", pointer);
        var count = Count(aliases);
        if (isOption)
        {
            CheckLimit(spellingCount += count + 1, Limits.Options, pointer);
        }

        var seen = new SortedSet<string>(StringComparer.Ordinal);
        var index = 0;
        foreach (var item in Elements(aliases))
        {
            cancellationToken.ThrowIfCancellationRequested();
            var aliasPointer = At(pointer + "/aliases", index++);
            var alias = Token(item, aliasPointer, isOption);
            if (alias == name || !seen.Add(alias))
            {
                throw new Diagnostic(Code.Ambiguous, aliasPointer);
            }
        }
        return [name, .. seen];
    }

    private static string Token(JsonElement value, string pointer, bool option)
    {
        var token = RequiredText(value, pointer);
        if (option ? !IsOption(token) : !IsCommand(token))
        {
            throw new Diagnostic(Code.Profile, pointer);
        }
        return token;
    }

    private static bool IsCommand(string token) =>
        token.Length is >= 1 and <= 64 && char.IsAsciiLetterOrDigit(token[0])
        && token.All(value => char.IsAsciiLetterOrDigit(value) || value is '_' or '.' or '-');

    private static bool IsOption(string token)
    {
        if (token.Length == 2)
        {
            return token[0] == '-' && char.IsAsciiLetterOrDigit(token[1]);
        }

        return token.Length is >= 3 and <= 65 && token.StartsWith("--", StringComparison.Ordinal)
            && char.IsAsciiLetterOrDigit(token[2])
            && token.AsSpan(3).IndexOfAnyExcept(OptionCharacters) == -1;
    }

    private static bool IsChoiceCharacter(char value) =>
        char.IsAsciiLetterOrDigit(value) || value is '.' or '_' or '/' or '+' or ',' or '-';

    private void Metadata(JsonElement node, string pointer)
    {
        var entries = Array(node, "metadata", pointer);
        var entryIndex = 0;
        foreach (var entry in Elements(entries))
        {
            cancellationToken.ThrowIfCancellationRequested();
            var entryPointer = At(pointer + "/metadata", entryIndex);
            Object(entry, entryPointer, Shape.Metadata);
            DescriptiveFields(entry, entryPointer, "name", "value");
            entryIndex++;
        }
    }

    private static void DescriptiveFields(JsonElement node, string pointer, params string[] keys)
    {
        foreach (var key in keys)
        {
            BoundedText(Property(node, key), pointer + "/" + key, allowNull: true);
        }
    }

    private static void BoundedText(JsonElement element, string pointer, bool allowNull)
    {
        if (allowNull && IsMissing(element))
        {
            return;
        }

        CheckLimit(StrictUtf8.GetByteCount(RequiredText(element, pointer)), Limits.Metadata, pointer);
    }

    private static void Object(JsonElement element, string pointer, Shape shape)
    {
        if (element.ValueKind != JsonValueKind.Object)
        {
            throw new Diagnostic(Code.Profile, pointer);
        }

        var seen = new HashSet<string>(StringComparer.Ordinal);
        foreach (var property in element.EnumerateObject())
        {
            var name = PropertyName(property, pointer);
            if (FindField(shape, name) is null)
            {
                throw new Diagnostic(Code.Profile, pointer);
            }
            if (!seen.Add(name))
            {
                throw new Diagnostic(Code.Json, pointer + "/" + name);
            }
        }
    }

    private static Field? FindField(Shape shape, string name)
    {
        if (Fields.TryGetValue(shape, out var fields))
        {
            foreach (var field in fields)
            {
                if (field.Name == name)
                {
                    return field;
                }
            }
        }
        return null;
    }

    private static string PropertyName(JsonProperty property, string pointer)
    {
        try
        {
            return property.Name;
        }
        catch (Exception error) when (error is InvalidOperationException or DecoderFallbackException)
        {
            throw new Diagnostic(Code.Json, pointer);
        }
    }

    private static JsonElement Array(JsonElement node, string key, string pointer)
    {
        var value = Property(node, key);
        return value.ValueKind == JsonValueKind.Array || IsMissing(value)
            ? value
            : throw new Diagnostic(Code.Profile, pointer + "/" + key);
    }

    private static bool Flag(JsonElement node, string key, string pointer, bool defaultValue = false) =>
        Property(node, key).ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.False => false,
            JsonValueKind.Null or JsonValueKind.Undefined => defaultValue,
            _ => throw new Diagnostic(Code.Profile, pointer + "/" + key),
        };

    private static string RequiredText(JsonElement element, string pointer) =>
        element.ValueKind == JsonValueKind.String ? String(element, pointer) : throw new Diagnostic(Code.Profile, pointer);

    private static string String(JsonElement element, string pointer)
    {
        try
        {
            return element.GetString()!;
        }
        catch (Exception error) when (error is InvalidOperationException or DecoderFallbackException)
        {
            throw new Diagnostic(Code.Json, pointer);
        }
    }

    private static JsonElement Property(JsonElement node, string key) =>
        node.TryGetProperty(key, out var value) ? value : default;

    private static bool IsMissing(JsonElement element) =>
        element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null;

    private static JsonElement.ArrayEnumerator Elements(JsonElement array) =>
        IsMissing(array) ? default : array.EnumerateArray();

    private static int Count(JsonElement array) => IsMissing(array) ? 0 : array.GetArrayLength();

    private static bool IsOne(JsonElement value) =>
        value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var number) && number == 1;

    private static string At(string pointer, int index) => pointer + "/" + index.ToString(CultureInfo.InvariantCulture);

    private static void CheckLimit(int count, int maximum, string? pointer)
    {
        if (count > maximum)
        {
            throw new Diagnostic(Code.Limit, pointer);
        }
    }
}
