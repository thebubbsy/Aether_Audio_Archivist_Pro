namespace AetherArchivist.Core;

public enum LaunchMode
{
    Gui,
    Tui,
    Help,
    Version,
}

public sealed class CliOptions
{
    public LaunchMode Mode { get; init; } = LaunchMode.Gui;
    public string? Url { get; init; }
    public string? Library { get; init; }
    public int? Threads { get; init; }
    public string? Engine { get; init; }
    public string? Theme { get; init; }
    public string? Format { get; init; }
    public string? Quality { get; init; }
    public string? OutputDir { get; init; }
    public bool IncludeRecommended { get; init; }

    public static CliOptions Parse(IEnumerable<string> args)
    {
        var mode = LaunchMode.Gui;
        string? url = null;
        string? library = null;
        int? threads = null;
        string? engine = null;
        string? theme = null;
        string? format = null;
        string? quality = null;
        string? outputDir = null;
        bool includeRecommended = false;

        var list = args.ToList();
        for (int i = 0; i < list.Count; i++)
        {
            var arg = list[i];
            switch (arg)
            {
                case "--gui":
                    mode = LaunchMode.Gui;
                    break;
                case "--tui":
                    mode = LaunchMode.Tui;
                    break;
                case "-h":
                case "--help":
                    mode = LaunchMode.Help;
                    break;
                case "-v":
                case "--version":
                    mode = LaunchMode.Version;
                    break;
                case "--url":
                    url = ReadValue(list, ref i);
                    break;
                case "--library":
                    library = ReadValue(list, ref i);
                    break;
                case "--threads":
                    if (int.TryParse(ReadValue(list, ref i), out var parsed))
                        threads = Math.Clamp(parsed, 1, 64);
                    break;
                case "--engine":
                    var e = ReadValue(list, ref i)?.ToLowerInvariant();
                    if (e is "cpu" or "gpu") engine = e;
                    break;
                case "--theme":
                    var t = ReadValue(list, ref i)?.ToLowerInvariant();
                    if (t is "win2k" or "matrix" or "cyberpunk" or "molten") theme = t;
                    break;
                case "--format":
                    var f = ReadValue(list, ref i)?.ToLowerInvariant();
                    if (f is "mp3" or "m4a" or "flac") format = f;
                    break;
                case "--quality":
                    var q = ReadValue(list, ref i);
                    if (q is "320" or "0" or "192") quality = q;
                    break;
                case "--output-dir":
                    outputDir = ReadValue(list, ref i);
                    break;
                case "--include-recommended":
                    includeRecommended = true;
                    break;
            }
        }

        return new CliOptions
        {
            Mode = mode,
            Url = url,
            Library = library,
            Threads = threads,
            Engine = engine,
            Theme = theme,
            Format = format,
            Quality = quality,
            OutputDir = outputDir,
            IncludeRecommended = includeRecommended,
        };
    }

    public IReadOnlyList<string> BuildEngineArguments(bool tuiMode)
    {
        var args = new List<string> { tuiMode ? "--tui" : "--rpc" };
        if (tuiMode)
        {
            if (!string.IsNullOrWhiteSpace(Url)) { args.Add("--url"); args.Add(Url); }
            if (!string.IsNullOrWhiteSpace(Library)) { args.Add("--library"); args.Add(Library); }
            if (Threads.HasValue) { args.Add("--threads"); args.Add(Threads.Value.ToString()); }
            if (!string.IsNullOrWhiteSpace(Engine)) { args.Add("--engine"); args.Add(Engine); }
            if (!string.IsNullOrWhiteSpace(Theme)) { args.Add("--theme"); args.Add(Theme); }
            if (!string.IsNullOrWhiteSpace(Format)) { args.Add("--format"); args.Add(Format); }
            if (!string.IsNullOrWhiteSpace(Quality)) { args.Add("--quality"); args.Add(Quality); }
            if (!string.IsNullOrWhiteSpace(OutputDir)) { args.Add("--output-dir"); args.Add(OutputDir); }
            if (IncludeRecommended) { args.Add("--include-recommended"); }
        }
        return args;
    }

    public static string UsageText =>
        """
        Aether Audio Archivist Pro v2.0.0 — Architected by Matthew Bubb

        Usage:
          AetherArchivist.exe [options]

        Modes:
          --gui                     Launch the native WPF GUI (default)
          --tui                     Launch the Textual terminal UI in a console window
          --help, -h                Show this help message
          --version, -v             Show version information

        Options:
          --url <spotify-url>       Spotify playlist or album URL
          --library <name>          Target library folder name
          --threads <1-64>          Concurrent download workers
          --engine <cpu|gpu>        Processing engine
          --theme <name>            Visual theme: win2k | matrix | cyberpunk | molten
          --format <fmt>            Audio format: mp3 | m4a | flac
          --quality <q>             MP3 quality: 320 | 0 (V0) | 192
          --output-dir <path>       Custom output root directory
          --include-recommended     Include Spotify recommended tracks
        """;

    private static string? ReadValue(List<string> list, ref int index)
    {
        if (index + 1 >= list.Count) return null;
        index++;
        return list[index];
    }
}
