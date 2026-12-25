namespace AetherArchivist.Core;

public sealed record ThemePalette(
    string Name,
    string Bg,
    string Surface,
    string Border,
    string Accent,
    string Text,
    string Dim,
    string Success,
    string Warning,
    string Error)
{
    public static readonly ThemePalette Matrix = new(
        "matrix",
        Bg: "#050505",
        Surface: "#0D110D",
        Border: "#006600",
        Accent: "#00FF66",
        Text: "#E6FFE6",
        Dim: "#6B8F6B",
        Success: "#00E676",
        Warning: "#FFD54F",
        Error: "#FF5252");

    public static readonly ThemePalette Cyberpunk = new(
        "cyberpunk",
        Bg: "#0D0221",
        Surface: "#170A42",
        Border: "#9B5DE5",
        Accent: "#00F5D4",
        Text: "#FEE440",
        Dim: "#A592CC",
        Success: "#00F5D4",
        Warning: "#FEE440",
        Error: "#F15BB5");

    public static readonly ThemePalette Molten = new(
        "molten",
        Bg: "#1A0F0F",
        Surface: "#2D1616",
        Border: "#8A2424",
        Accent: "#FF4D4D",
        Text: "#FFDD80",
        Dim: "#B38A8A",
        Success: "#7CFF6B",
        Warning: "#FFC107",
        Error: "#FF5252");

    public static readonly IReadOnlyList<string> Names = new[] { "matrix", "cyberpunk", "molten" };

    public static ThemePalette Get(string? name) =>
        (name ?? string.Empty).Trim().ToLowerInvariant() switch
        {
            "cyberpunk" => Cyberpunk,
            "molten" => Molten,
            _ => Matrix,
        };
}
