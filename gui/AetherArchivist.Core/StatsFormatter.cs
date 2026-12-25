namespace AetherArchivist.Core;

public static class StatsFormatter
{
    public static string FormatDuration(double seconds)
    {
        if (seconds < 0) seconds = 0;
        if (seconds < 60)
            return $"{seconds:F1}s";
        var total = (int)Math.Round(seconds);
        var m = total / 60;
        var s = total % 60;
        if (m < 60)
            return $"{m}m {s}s";
        var h = m / 60;
        m %= 60;
        return $"{h}h {m}m {s}s";
    }

    public static string FormatTrackDuration(int seconds)
    {
        if (seconds < 0) seconds = 0;
        var m = seconds / 60;
        var s = seconds % 60;
        return $"{m}:{s:D2}";
    }

    public static string FormatSize(long bytes)
    {
        if (bytes < 0) bytes = 0;
        double mb = bytes / (1024.0 * 1024.0);
        if (mb >= 1024.0)
            return $"{mb / 1024.0:F2} GB";
        return $"{mb:F2} MB";
    }

    public static string FormatSpeed(double bytesPerSecond)
    {
        if (bytesPerSecond <= 0) return string.Empty;
        double kbps = bytesPerSecond / 1024.0;
        if (kbps >= 1024.0)
            return $"{kbps / 1024.0:F2} MB/s";
        return $"{kbps:F0} KB/s";
    }

    public static (double CompleteFraction, double NoMatchFraction, double FailedFraction) ComputeRatio(
        int complete, int noMatch, int failed, int total)
    {
        if (total <= 0)
            return (0, 0, 0);
        return (
            Math.Clamp((double)complete / total, 0, 1),
            Math.Clamp((double)noMatch / total, 0, 1),
            Math.Clamp((double)failed / total, 0, 1));
    }

    public static string FormatViews(long views)
    {
        if (views >= 1_000_000_000) return $"{views / 1_000_000_000.0:F1}B";
        if (views >= 1_000_000) return $"{views / 1_000_000.0:F1}M";
        if (views >= 1_000) return $"{views / 1_000.0:F1}K";
        return views.ToString();
    }
}
