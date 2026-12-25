using AetherArchivist.Core;

namespace AetherArchivist.Wpf.ViewModels;

public sealed class HistoryEntryViewModel
{
    public HistoryEntryViewModel(HistoryEntryDto dto)
    {
        Dto = dto;
        Timestamp = dto.Timestamp;
        DisplayDate = dto.Timestamp.Replace("T", " ");
        if (DisplayDate.Length > 19)
            DisplayDate = DisplayDate[..19];
        Library = dto.Library;
        PlaylistUrl = dto.PlaylistUrl;
        TargetDir = dto.TargetDir;
        Engine = dto.Engine.ToUpperInvariant();
        Format = dto.AudioFormat.ToUpperInvariant();
        Complete = dto.Stats.Complete;
        NoMatch = dto.Stats.NoMatch;
        Failed = dto.Stats.Failed;
        Total = dto.Stats.Total;
        SizeDisplay = StatsFormatter.FormatSize(dto.TotalCollectionSizeBytes);
        Tracks = dto.Tracks.Select((t, i) => new HistoryTrackRow(
            i + 1,
            t.Artist,
            t.Title,
            t.Status,
            StatsFormatter.FormatDuration(t.TimeSeconds),
            t.SizeBytes > 0 ? StatsFormatter.FormatSize(t.SizeBytes) : "-")).ToList();
    }

    public HistoryEntryDto Dto { get; }
    public string Timestamp { get; }
    public string DisplayDate { get; }
    public string Library { get; }
    public string PlaylistUrl { get; }
    public string TargetDir { get; }
    public string Engine { get; }
    public string Format { get; }
    public int Complete { get; }
    public int NoMatch { get; }
    public int Failed { get; }
    public int Total { get; }
    public string SizeDisplay { get; }
    public IReadOnlyList<HistoryTrackRow> Tracks { get; }
}

public sealed record HistoryTrackRow(
    int Number,
    string Artist,
    string Title,
    string Status,
    string Elapsed,
    string Size);
