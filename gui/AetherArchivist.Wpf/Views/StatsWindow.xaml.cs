using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows;
using AetherArchivist.Core;

namespace AetherArchivist.Wpf.Views;

public partial class StatsWindow : Window
{
    private readonly string _targetDir;

    public StatsWindow(MissionMetricsDto m, string targetDir)
    {
        InitializeComponent();
        _targetDir = targetDir;

        var (cFrac, nFrac, fFrac) = StatsFormatter.ComputeRatio(m.Complete, m.NoMatch, m.Failed, m.Total);
        if (m.Total > 0)
        {
            CompleteCol.Width = new GridLength(Math.Max(cFrac, 0), GridUnitType.Star);
            NoMatchCol.Width = new GridLength(Math.Max(nFrac, 0), GridUnitType.Star);
            FailedCol.Width = new GridLength(Math.Max(fFrac, 0), GridUnitType.Star);
        }

        OutcomeSummary.Text =
            $"Targeted: {m.Total}  |  Archived: {m.Complete} ({m.SuccessRate:F1}%)  |  Miss: {m.NoMatch}  |  Failed: {m.Failed}";

        var t = new StringBuilder();
        t.AppendLine($"Harvest (Scrape):        {StatsFormatter.FormatDuration(m.HarvestDurationSeconds)}");
        t.AppendLine($"Ingestion (Download):    {StatsFormatter.FormatDuration(m.IngestDurationSeconds)}");
        t.AppendLine($"Total Wall Clock:        {StatsFormatter.FormatDuration(m.CombinedDurationSeconds)}");
        t.AppendLine($"Avg Time / Track:        {StatsFormatter.FormatDuration(m.AvgTimePerSong)}");
        t.AppendLine($"Median Time / Track:     {StatsFormatter.FormatDuration(m.MedianTimePerSong)}");
        t.AppendLine($"Throughput:              {m.ThroughputTracksPerMin:F1} tracks/min");
        if (!string.IsNullOrWhiteSpace(m.FastestTrack))
            t.AppendLine($"Fastest Track:           {StatsFormatter.FormatDuration(m.FastestTime)}  {m.FastestTrack}");
        if (!string.IsNullOrWhiteSpace(m.SlowestTrack))
            t.AppendLine($"Slowest Track:           {StatsFormatter.FormatDuration(m.SlowestTime)}  {m.SlowestTrack}");
        TemporalText.Text = t.ToString().TrimEnd();

        var s = new StringBuilder();
        s.AppendLine($"Total Collection Size:   {StatsFormatter.FormatSize(m.TotalSizeBytes)}");
        s.AppendLine($"Average Track Size:      {StatsFormatter.FormatSize((long)m.AvgSizeBytes)}");
        s.AppendLine($"Median Track Size:       {StatsFormatter.FormatSize(m.MedianSizeBytes)}");
        s.AppendLine($"Data Throughput:         {m.DataRateKbps:F1} KB/s");
        if (!string.IsNullOrWhiteSpace(m.LargestTrack))
            s.AppendLine($"Largest Track:           {StatsFormatter.FormatSize(m.LargestSizeBytes)}  {m.LargestTrack}");
        if (!string.IsNullOrWhiteSpace(m.SmallestTrack))
            s.AppendLine($"Smallest Track:          {StatsFormatter.FormatSize(m.SmallestSizeBytes)}  {m.SmallestTrack}");
        StorageText.Text = s.ToString().TrimEnd();
    }

    private void OpenFolder_Click(object sender, RoutedEventArgs e)
    {
        if (string.IsNullOrWhiteSpace(_targetDir) || !Directory.Exists(_targetDir))
            return;
        try
        {
            Process.Start(new ProcessStartInfo { FileName = _targetDir, UseShellExecute = true });
        }
        catch
        {
        }
    }
}
