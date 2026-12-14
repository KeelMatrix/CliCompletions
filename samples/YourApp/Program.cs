using Spectre.Console.Cli;

var app = new CommandApp();
app.Configure(config =>
{
    config.SetApplicationName("yourapp");
    config.AddBranch<RepoSettings>("repo", branch =>
    {
        branch.AddCommand<AddCommand>("add").WithAlias("a");
        branch.AddCommand<AddCommand>("hidden").IsHidden();
    }).WithAlias("r");
    config.AddCommand<StatusCommand>("status");
});
return app.Run(args);

internal class RepoSettings : CommandSettings
{
    [CommandOption("-t|--target <TARGET>")]
    public string? Target { get; init; }

    [CommandOption("-v|--verbose")]
    public bool Verbose { get; init; }

    [CommandOption("--debug", IsHidden = true)]
    public bool Debug { get; init; }

    [CommandOption("-i|--hidden-value <VALUE>", IsHidden = true)]
    public string? HiddenValue { get; init; }
}

internal sealed class AddSettings : RepoSettings
{
    [CommandArgument(0, "<LOCATION>")]
    public string? Location { get; init; }

    [CommandOption("-f|--format <FORMAT>")]
    public string? Format { get; init; }

    [CommandOption("--quiet")]
    public bool Quiet { get; init; }
}

internal sealed class AddCommand : Command<AddSettings>
{
    public override int Execute(CommandContext context, AddSettings settings, CancellationToken cancellationToken) => 0;
}

internal sealed class StatusCommand : Command<CommandSettings>
{
    public override int Execute(CommandContext context, CommandSettings settings, CancellationToken cancellationToken) => 0;
}
