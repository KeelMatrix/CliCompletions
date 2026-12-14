using System.Globalization;
using System.Text;

namespace KeelMatrix.CliCompletions.Tests;

public sealed class ProfileTests
{
    [Theory]
    [InlineData("", "Json", null)]
    [InlineData("{", "Json", null)]
    [InlineData("{/*comment*/}", "Json", null)]
    [InlineData("{\"opencli\":\"0.1-draft\",}", "Json", null)]
    [InlineData("null", "Profile", "")]
    [InlineData("{\"opencli\":null}", "Profile", "/opencli")]
    [InlineData("{\"opencli\":\"0.2\"}", "Version", "/opencli")]
    [InlineData("{\"opencli\":\"0.1-draft\",\"command\":null}", "Profile", "/command")]
    [InlineData("{\"opencli\":\"0.1-draft\",\"command\":{\"name\":\"app\",\"n\\u0061me\":\"other\"}}", "Json", "/command/name")]
    [InlineData("{\"opencli\":\"0.1-draft\",\"command\":{\"name\":\"app\",\"private-key\":1}}", "Profile", "/command")]
    public void ReportsOnlyKnownJsonLocations(string json, string code, string? expectedLocation)
    {
        var error = Assert.Throws<Diagnostic>(() => Parse(json));
        Assert.Equal(code, error.Code.ToString());
        Assert.Equal(expectedLocation, error.Pointer);
    }

    [Theory]
    [InlineData("{\"name\":\"app\",\"aliases\":[null]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"aliases\":[\"app\"]}", "Ambiguous")]
    [InlineData("{\"name\":\"app\",\"commands\":[null]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"commands\":[{\"name\":\"one\",\"aliases\":[\"two\"]},{\"name\":\"two\"}]}", "Ambiguous")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"-abc\"}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--bad=value\"}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"recursive\":\"false\"}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"aliases\":[\"-x\"]},{\"name\":\"-x\"}]}", "Ambiguous")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"recursive\":false}],\"commands\":[{\"name\":\"child\",\"options\":[{\"name\":\"--x\"}]}]}", "Ambiguous")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"hidden\":true}],\"commands\":[{\"name\":\"child\",\"hidden\":true,\"options\":[{\"name\":\"--x\"}]}]}", "Ambiguous")]
    [InlineData("{\"name\":\"app\",\"commands\":[{\"name\":\"child\"}],\"arguments\":[{\"arity\":{\"minimum\":1,\"maximum\":1}}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"arguments\":[{\"arity\":{\"minimum\":0,\"maximum\":1}}]}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"options\":[{\"name\":\"--x\",\"arguments\":[{\"required\":false,\"arity\":{\"minimum\":1,\"maximum\":1}}]}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"arguments\":[{\"arity\":{\"minimum\":1,\"maximum\":2}}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"arguments\":[{\"arity\":{\"minimum\":1,\"maximum\":1},\"acceptedValues\":[\"two words\"]}]}", "Profile")]
    [InlineData("{\"name\":\"app\",\"metadata\":[{\"name\":\"x\",\"value\":{}}]}", "Profile")]
    public void RejectsUnsupportedFieldsAndCollisions(string command, string code)
    {
        Assert.Equal(code, Assert.Throws<Diagnostic>(() => Parse(Document(command))).Code.ToString());
    }

    [Fact]
    public void CanonicalModelIgnoresDescriptionsPropertyOrderAndChoiceDuplicates()
    {
        const string first = """
            {"name":"app","aliases":["alt","app2"],"description":"ignored $(literal)",
            "commands":[{"name":"z"},{"name":"a"}],
            "options":[{"name":"--type","aliases":["-t"],"recursive":false,"arguments":[{"arity":{"minimum":1,"maximum":1},"acceptedValues":["json","csv","json"]}]}]}
            """;
        const string second = """
            {"options":[{"arguments":[{"acceptedValues":["csv","json"],"arity":{"maximum":1,"minimum":1}}],
            "aliases":["-t"],"name":"--type"}],"commands":[{"name":"a"},{"name":"z"}],"aliases":["app2","alt"],"name":"app"}
            """;
        var bytes = Generate(first);
        Assert.Equal(bytes, Generate(second));
        Assert.Equal(bytes, Generate(first));
        Assert.StartsWith("# SPDX-License-Identifier: MIT\n", Encoding.UTF8.GetString(bytes), StringComparison.Ordinal);
        Assert.DoesNotContain((byte)'\r', bytes);
        Assert.DoesNotContain("ignored", Encoding.UTF8.GetString(bytes), StringComparison.Ordinal);
        Assert.Equal(Generate("{\"name\":\"app\"}"),
            Generate("{\"name\":\"app\",\"hidden\":null,\"commands\":null,\"options\":null,\"arguments\":null,\"aliases\":null}"));
    }

    [Fact]
    public void ChecksEncodingAndJsonDepth()
    {
        var json = Encoding.UTF8.GetBytes(Document("{\"name\":\"app\"}"));
        byte[] withBom = [0xef, 0xbb, 0xbf, .. json];
        Assert.Equal("app", OpenCli.Read(withBom, TestContextToken).Spellings[0]);
        Assert.Equal(Code.Json, Assert.Throws<Diagnostic>(() => OpenCli.Read(new byte[] { 0xc0, 0xaf }, TestContextToken)).Code);
        Assert.Equal(Code.Json, Assert.Throws<Diagnostic>(() => Parse(Document("{\"name\":\"app\",\"description\":\"\\uD800\"}"))).Code);
        // The first input reaches the profile check. The second exceeds the JSON depth before schema validation.
        Assert.Equal(Code.Profile, Assert.Throws<Diagnostic>(() => Parse(NestedArrays(96))).Code);
        Assert.Equal(Code.Limit, Assert.Throws<Diagnostic>(() => Parse(NestedArrays(97))).Code);
    }

    [Theory]
    [InlineData("""{"opencli":"\uD800","command":{"name":"app"}}""", "/opencli")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"\uD800"}}""", "/command/name")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","aliases":["\uD800"]}}""", "/command/aliases/0")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","description":"\uD800"}}""", "/command/description")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","metadata":[{"value":"\uD800"}]}}""", "/command/metadata/0/value")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","options":[{"name":"--format","arguments":[{"arity":{"minimum":1,"maximum":1},"acceptedValues":["\uD800"]}]}]}}""", "/command/options/0/arguments/0/acceptedValues/0")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","\uD800":null}}""", "/command")]
    [InlineData("""{"opencli":"0.1-draft","command":[""", null)]
    public void InvalidJsonReportsOnlyKnownLocations(string json, string? expectedLocation)
    {
        var error = Assert.Throws<Diagnostic>(() => Parse(json));
        Assert.Equal(Code.Json, error.Code);
        Assert.Equal(expectedLocation, error.Pointer);
    }

    [Theory]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","description":"é!"}}""", "/command/description")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","aliases":["other","!"]}}""", "/command/aliases/1")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","metadata":[{"value":"!"}]}}""", "/command/metadata/0/value")]
    [InlineData("""{"opencli":"0.1-draft","command":{"name":"app","!private":null}}""", "/command")]
    [InlineData("{\"opencli\":\"0.1-draft\",\"command\":{\"name\":\"app\",\"description\":\"!", null)]
    [InlineData("""!{"opencli":"0.1-draft","command":{"name":"app"}}""", null)]
    public void InvalidUtf8ReportsOnlyKnownLocations(string json, string? expectedLocation)
    {
        var marker = json.IndexOf('!', StringComparison.Ordinal);
        byte[] bytes = [.. Encoding.UTF8.GetBytes(json[..marker]), 0xc0, 0xaf, .. Encoding.UTF8.GetBytes(json[(marker + 1)..])];
        var error = Assert.Throws<Diagnostic>(() => OpenCli.Read(bytes, TestContextToken));
        Assert.Equal(Code.Json, error.Code);
        Assert.Equal(expectedLocation, error.Pointer);
    }

    [Fact]
    public void ChecksCommandAndOptionExpansionLimits()
    {
        Assert.Single(Parse(Document(NestedCommands(32))).Children);
        TooLarge(NestedCommands(33));
        Assert.Equal(1_999, Parse(Document(Commands(1_999))).Children.Count);
        TooLarge(Commands(2_000));
        Assert.Equal(20_000, Parse(Document(OptionsAndLeaves(20_000, 0))).Options.Count);
        TooLarge(OptionsAndLeaves(20_001, 0));
        Assert.Equal(4, Parse(Document(OptionsAndLeaves(20_000, 4))).Children.Count);
        TooLarge(OptionsAndLeaves(20_000, 5));
    }

    [Fact]
    public void ChecksChoiceAndMetadataLimits()
    {
        Assert.Single(Parse(Document(Choices(1_024))).Options);
        TooLarge(Choices(1_025));
        Assert.Equal(20, Parse(Document(Choices(1_000, 20))).Options.Count);
        TooLarge(Choices(1_000, 21));
        var metadata = new string('é', 512 * 1024);
        var json = "{\"name\":\"app\",\"description\":\"" + metadata + "\"}";
        Assert.Equal("app", Parse(Document(json)).Spellings[0]);
        TooLarge(json.Insert(json.Length - 2, "x"));
    }

    [Fact]
    public void ChecksExactOutputCapAndCanCancelEmission()
    {
        using var script = new BoundedScript(TestContextToken);
        var chunk = new string('a', 1024 * 1024);
        for (var index = 0; index < 16; index++)
        {
            script.Write(chunk);
        }
        Assert.Equal(16 * 1024 * 1024, script.Length);
        Assert.Equal(Code.Limit, Assert.Throws<Diagnostic>(() => script.Write("a")).Code);

        using var cancelled = new CancellationTokenSource();
        cancelled.Cancel();
        var model = Parse(Document("{\"name\":\"app\"}"));
        Assert.Throws<OperationCanceledException>(() => BashEmitter.Generate(model, cancelled.Token));
        Assert.Throws<OperationCanceledException>(() => OpenCli.Read(Encoding.UTF8.GetBytes(Document("{\"name\":\"app\"}")), cancelled.Token));
    }

    private static CancellationToken TestContextToken => CancellationToken.None;

    private static Command Parse(string input) => OpenCli.Read(Encoding.UTF8.GetBytes(input), TestContextToken);

    private static byte[] Generate(string command) => BashEmitter.Generate(Parse(Document(command)), TestContextToken).ToArray();

    private static string Document(string command) => "{\"opencli\":\"0.1-draft\",\"command\":" + command + "}";

    private static void TooLarge(string command) => Assert.Equal(Code.Limit,
        Assert.Throws<Diagnostic>(() => Parse(Document(command))).Code);

    private static string NestedArrays(int depth) => new string('[', depth) + new string(']', depth);

    private static string NestedCommands(int depth)
    {
        var command = "{\"name\":\"leaf\"}";
        for (var index = 1; index < depth; index++)
        {
            command = "{\"name\":\"branch\",\"commands\":[" + command + "]}";
        }
        return command;
    }

    private static string Commands(int children) => OptionsAndLeaves(0, children);

    private static string OptionsAndLeaves(int options, int leaves)
    {
        var optionNodes = Enumerable.Range(0, options).Select(index => "{\"name\":\"--opt" + Index(index) + "\"}");
        var leafNodes = Enumerable.Range(0, leaves).Select(index => "{\"name\":\"leaf" + Index(index) + "\"}");
        return "{\"name\":\"app\",\"options\":[" + string.Join(',', optionNodes) +
            "],\"commands\":[" + string.Join(',', leafNodes) + "]}";
    }

    private static string Choices(int choices, int options = 1)
    {
        var values = string.Join(',', Enumerable.Range(0, choices).Select(index => "\"v" + Index(index) + "\""));
        var optionNodes = Enumerable.Range(0, options).Select(index =>
            "{\"name\":\"--opt" + Index(index) + "\",\"arguments\":[{\"arity\":{\"minimum\":1,\"maximum\":1},\"acceptedValues\":[" + values + "]}]}");
        return "{\"name\":\"app\",\"options\":[" + string.Join(',', optionNodes) + "]}";
    }

    private static string Index(int index) => index.ToString(CultureInfo.InvariantCulture);
}
