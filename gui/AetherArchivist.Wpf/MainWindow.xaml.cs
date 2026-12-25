using System.Windows;
using System.Windows.Input;
using AetherArchivist.Core;
using AetherArchivist.Wpf.ViewModels;
using AetherArchivist.Wpf.Views;
using Microsoft.Win32;

namespace AetherArchivist.Wpf;

public partial class MainWindow : Window
{
    private readonly MainViewModel _vm;
    private bool _closingDone;

    public MainWindow(MainViewModel vm)
    {
        InitializeComponent();
        _vm = vm;
        DataContext = vm;

        _vm.AmbiguityRequested += OnAmbiguityRequested;
        _vm.MissionReportReady += OnMissionReportReady;
        _vm.OpsLogAppended += () => OpsLogBox.ScrollToEnd();
        _vm.WdLogAppended += () => WdLogBox.ScrollToEnd();

        Loaded += async (_, _) => await _vm.InitializeAsync();
        Closing += OnWindowClosing;
    }

    private async void OnWindowClosing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        if (_closingDone) return;
        e.Cancel = true;
        _closingDone = true;
        await _vm.DisposeAsync();
        Close();
    }

    private void PasteUrl_Click(object sender, RoutedEventArgs e)
    {
        if (Clipboard.ContainsText())
            _vm.Url = Clipboard.GetText().Trim();
    }

    private void BrowseOutputDir_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog
        {
            Title = "Select Output Root Directory for Audio Libraries",
        };
        if (dialog.ShowDialog(this) == true)
            _vm.OutputDir = dialog.FolderName;
    }

    private void CopyOpsLog_Click(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrEmpty(_vm.OpsLogText))
            Clipboard.SetText(_vm.OpsLogText);
    }

    private void PreviewWatchdog_Click(object sender, RoutedEventArgs e)
    {
        OpenWatchdogPreview();
    }

    private void WatchdogGrid_MouseDoubleClick(object sender, MouseButtonEventArgs e)
    {
        OpenWatchdogPreview();
    }

    private async void OpenWatchdogPreview()
    {
        var entry = _vm.SelectedWatchdogEntry;
        if (entry is null) return;
        if (entry.Tracks.Count == 0)
        {
            MessageBox.Show("This playlist is still scanning or contains no tracks.", "Preview", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        var dlg = new PlaylistPreviewWindow(entry.Name, entry.Url, entry.Tracks)
        {
            Owner = this,
        };
        if (dlg.ShowDialog() == true)
            await _vm.StartWatchdogPlaylistAsync(entry.Index, dlg.SelectedIndices);
    }

    private async void OnAmbiguityRequested(AmbiguityRequestDto req)
    {
        var dlg = new ResolveMatchWindow(req) { Owner = this };
        dlg.ShowDialog();
        await _vm.ResolveAmbiguityAsync(req.RequestId, dlg.SelectedChoiceIndex, dlg.CustomUrl);
    }

    private void OnMissionReportReady(MissionMetricsDto metrics, string targetDir)
    {
        var dlg = new StatsWindow(metrics, targetDir) { Owner = this };
        dlg.ShowDialog();
    }
}
