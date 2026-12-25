using System.Text.Json;
using System.Text.Json.Serialization;

namespace AetherArchivist.Core;

public sealed class RpcCommand
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("cmd")]
    public string Cmd { get; set; } = string.Empty;

    [JsonPropertyName("params")]
    public object? Params { get; set; }
}

public sealed class RpcEnvelope
{
    [JsonPropertyName("type")]
    public string Type { get; set; } = string.Empty;

    [JsonPropertyName("id")]
    public string? Id { get; set; }

    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("event")]
    public string? Event { get; set; }

    [JsonPropertyName("data")]
    public JsonElement Data { get; set; }

    [JsonPropertyName("error")]
    public string? Error { get; set; }
}

public sealed class AppSettingsDto
{
    [JsonPropertyName("visual_theme")]
    public string VisualTheme { get; set; } = ThemePalette.DefaultName;

    [JsonPropertyName("library")]
    public string Library { get; set; } = "Aether_Archive";

    [JsonPropertyName("threads")]
    public int Threads { get; set; } = 16;

    [JsonPropertyName("engine")]
    public string Engine { get; set; } = "cpu";

    [JsonPropertyName("audio_format")]
    public string AudioFormat { get; set; } = "mp3";

    [JsonPropertyName("audio_quality")]
    public string AudioQuality { get; set; } = "320";

    [JsonPropertyName("output_dir")]
    public string OutputDir { get; set; } = string.Empty;

    [JsonPropertyName("include_recommended")]
    public bool IncludeRecommended { get; set; }

    [JsonPropertyName("auto_open_folder")]
    public bool AutoOpenFolder { get; set; } = true;
}

public sealed class SystemInfoDto
{
    [JsonPropertyName("platform")]
    public string Platform { get; set; } = string.Empty;

    [JsonPropertyName("frozen")]
    public bool Frozen { get; set; }

    [JsonPropertyName("data_dir")]
    public string DataDir { get; set; } = string.Empty;

    [JsonPropertyName("ffmpeg_ok")]
    public bool FfmpegOk { get; set; }

    [JsonPropertyName("playwright_ok")]
    public bool PlaywrightOk { get; set; }

    [JsonPropertyName("cuda_available")]
    public bool CudaAvailable { get; set; }
}

public sealed class TrackDto
{
    [JsonPropertyName("artist")]
    public string Artist { get; set; } = string.Empty;

    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("duration")]
    public string Duration { get; set; } = "0:00";

    [JsonPropertyName("track_num")]
    public int TrackNum { get; set; }

    [JsonPropertyName("selected")]
    public bool Selected { get; set; } = true;

    [JsonPropertyName("status")]
    public string Status { get; set; } = "WAITING FOR PROPAGATION";

    [JsonPropertyName("time_seconds")]
    public double TimeSeconds { get; set; }

    [JsonPropertyName("size_bytes")]
    public long SizeBytes { get; set; }
}

public sealed class CandidateDto
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("url")]
    public string Url { get; set; } = string.Empty;

    [JsonPropertyName("title")]
    public string Title { get; set; } = "Unknown";

    [JsonPropertyName("channel")]
    public string Channel { get; set; } = "Unknown";

    [JsonPropertyName("duration")]
    public int Duration { get; set; }

    [JsonPropertyName("view_count")]
    public long ViewCount { get; set; }

    [JsonPropertyName("channel_is_verified")]
    public bool ChannelIsVerified { get; set; }

    [JsonPropertyName("score")]
    public double Score { get; set; }
}

public sealed class AmbiguityRequestDto
{
    [JsonPropertyName("request_id")]
    public string RequestId { get; set; } = string.Empty;

    [JsonPropertyName("index")]
    public int Index { get; set; }

    [JsonPropertyName("artist")]
    public string Artist { get; set; } = string.Empty;

    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("duration")]
    public string Duration { get; set; } = "0:00";

    [JsonPropertyName("candidates")]
    public List<CandidateDto> Candidates { get; set; } = new();
}

public sealed class TelemetryDto
{
    [JsonPropertyName("harvest_seconds")]
    public double HarvestSeconds { get; set; }

    [JsonPropertyName("ingest_seconds")]
    public double IngestSeconds { get; set; }

    [JsonPropertyName("total_size_bytes")]
    public long TotalSizeBytes { get; set; }

    [JsonPropertyName("rate_per_min")]
    public double RatePerMin { get; set; }

    [JsonPropertyName("complete")]
    public int Complete { get; set; }

    [JsonPropertyName("no_match")]
    public int NoMatch { get; set; }

    [JsonPropertyName("failed")]
    public int Failed { get; set; }

    [JsonPropertyName("total")]
    public int Total { get; set; }

    [JsonPropertyName("progress")]
    public int Progress { get; set; }

    [JsonPropertyName("sparkline")]
    public List<int> Sparkline { get; set; } = new();

    [JsonPropertyName("is_scraping")]
    public bool IsScraping { get; set; }

    [JsonPropertyName("is_ingesting")]
    public bool IsIngesting { get; set; }
}

public sealed class MissionMetricsDto
{
    [JsonPropertyName("total")]
    public int Total { get; set; }

    [JsonPropertyName("complete")]
    public int Complete { get; set; }

    [JsonPropertyName("no_match")]
    public int NoMatch { get; set; }

    [JsonPropertyName("failed")]
    public int Failed { get; set; }

    [JsonPropertyName("success_rate")]
    public double SuccessRate { get; set; }

    [JsonPropertyName("harvest_duration_seconds")]
    public double HarvestDurationSeconds { get; set; }

    [JsonPropertyName("ingest_duration_seconds")]
    public double IngestDurationSeconds { get; set; }

    [JsonPropertyName("combined_duration_seconds")]
    public double CombinedDurationSeconds { get; set; }

    [JsonPropertyName("avg_time_per_song")]
    public double AvgTimePerSong { get; set; }

    [JsonPropertyName("median_time_per_song")]
    public double MedianTimePerSong { get; set; }

    [JsonPropertyName("fastest_time")]
    public double FastestTime { get; set; }

    [JsonPropertyName("fastest_track")]
    public string? FastestTrack { get; set; }

    [JsonPropertyName("slowest_time")]
    public double SlowestTime { get; set; }

    [JsonPropertyName("slowest_track")]
    public string? SlowestTrack { get; set; }

    [JsonPropertyName("total_size_bytes")]
    public long TotalSizeBytes { get; set; }

    [JsonPropertyName("avg_size_bytes")]
    public double AvgSizeBytes { get; set; }

    [JsonPropertyName("median_size_bytes")]
    public long MedianSizeBytes { get; set; }

    [JsonPropertyName("largest_size_bytes")]
    public long LargestSizeBytes { get; set; }

    [JsonPropertyName("largest_track")]
    public string? LargestTrack { get; set; }

    [JsonPropertyName("smallest_size_bytes")]
    public long SmallestSizeBytes { get; set; }

    [JsonPropertyName("smallest_track")]
    public string? SmallestTrack { get; set; }

    [JsonPropertyName("throughput_tracks_per_min")]
    public double ThroughputTracksPerMin { get; set; }

    [JsonPropertyName("data_rate_kbps")]
    public double DataRateKbps { get; set; }
}

public sealed class MissionStatsDto
{
    [JsonPropertyName("total")]
    public int Total { get; set; }

    [JsonPropertyName("complete")]
    public int Complete { get; set; }

    [JsonPropertyName("no_match")]
    public int NoMatch { get; set; }

    [JsonPropertyName("failed")]
    public int Failed { get; set; }
}

public sealed class HistoryEntryDto
{
    [JsonPropertyName("timestamp")]
    public string Timestamp { get; set; } = string.Empty;

    [JsonPropertyName("playlist_id")]
    public string PlaylistId { get; set; } = string.Empty;

    [JsonPropertyName("playlist_url")]
    public string PlaylistUrl { get; set; } = string.Empty;

    [JsonPropertyName("library")]
    public string Library { get; set; } = string.Empty;

    [JsonPropertyName("target_dir")]
    public string TargetDir { get; set; } = string.Empty;

    [JsonPropertyName("engine")]
    public string Engine { get; set; } = "cpu";

    [JsonPropertyName("audio_format")]
    public string AudioFormat { get; set; } = "mp3";

    [JsonPropertyName("audio_quality")]
    public string AudioQuality { get; set; } = "320";

    [JsonPropertyName("harvest_duration_seconds")]
    public double HarvestDurationSeconds { get; set; }

    [JsonPropertyName("ingest_duration_seconds")]
    public double IngestDurationSeconds { get; set; }

    [JsonPropertyName("total_collection_size_bytes")]
    public long TotalCollectionSizeBytes { get; set; }

    [JsonPropertyName("stats")]
    public MissionStatsDto Stats { get; set; } = new();

    [JsonPropertyName("tracks")]
    public List<TrackDto> Tracks { get; set; } = new();
}

public sealed class WatchdogEntryDto
{
    [JsonPropertyName("index")]
    public int Index { get; set; }

    [JsonPropertyName("url")]
    public string Url { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = "Scanning...";

    [JsonPropertyName("track_count")]
    public int TrackCount { get; set; }

    [JsonPropertyName("status")]
    public string Status { get; set; } = "SCANNING";

    [JsonPropertyName("tracks")]
    public List<TrackDto> Tracks { get; set; } = new();
}
