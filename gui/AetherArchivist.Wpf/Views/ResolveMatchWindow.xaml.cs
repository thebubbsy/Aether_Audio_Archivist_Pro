using System.Windows;
using System.Windows.Input;
using AetherArchivist.Core;

namespace AetherArchivist.Wpf.Views;

public partial class ResolveMatchWindow : Window
{
    public sealed record CandidateRow(
        int Choice,
        string Title,
        string ChannelDisplay,
        string DurationDisplay,
        string ViewsDisplay,
        string ScoreDisplay);

    public int SelectedChoiceIndex { get; private set; }
    public string? CustomUrl { get; private set; }

    public ResolveMatchWindow(AmbiguityRequestDto req)
    {
        InitializeComponent();
        TrackHeader.Text = $"{req.Artist} — {req.Title} ({req.Duration})";

        var rows = req.Candidates.Select((c, i) => new CandidateRow(
            i + 1,
            c.Title,
            c.ChannelIsVerified ? $"{c.Channel} ✓" : c.Channel,
            StatsFormatter.FormatTrackDuration(c.Duration),
            StatsFormatter.FormatViews(c.ViewCount),
            c.Score.ToString("F2"))).ToList();

        CandidatesGrid.ItemsSource = rows;
        if (rows.Count > 0)
            CandidatesGrid.SelectedIndex = 0;
    }

    private void UseSelected_Click(object sender, RoutedEventArgs e)
    {
        if (CandidatesGrid.SelectedItem is CandidateRow row)
        {
            SelectedChoiceIndex = row.Choice;
            DialogResult = true;
        }
    }

    private void CandidatesGrid_MouseDoubleClick(object sender, MouseButtonEventArgs e)
    {
        UseSelected_Click(sender, e);
    }

    private void UseCustomUrl_Click(object sender, RoutedEventArgs e)
    {
        var url = CustomUrlBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(url))
        {
            MessageBox.Show("Paste a YouTube URL first.", "Custom URL", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        SelectedChoiceIndex = 0;
        CustomUrl = url;
        DialogResult = true;
    }

    private void Skip_Click(object sender, RoutedEventArgs e)
    {
        SelectedChoiceIndex = 0;
        CustomUrl = null;
        DialogResult = false;
    }
}
