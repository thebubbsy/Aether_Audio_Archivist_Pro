using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using AetherArchivist.Core;
using AetherArchivist.Wpf.ViewModels;

namespace AetherArchivist.Wpf.Views;

public partial class PlaylistPreviewWindow : Window
{
    private readonly List<TrackItemViewModel> _items;
    private readonly ICollectionView _view;

    public IReadOnlyList<int> SelectedIndices =>
        _items.Where(t => t.Selected).Select(t => t.Index).ToList();

    public PlaylistPreviewWindow(string name, string url, IReadOnlyList<TrackDto> tracks)
    {
        InitializeComponent();
        TitleText.Text = name;
        UrlText.Text = url;

        _items = tracks.Select((t, i) => new TrackItemViewModel(i, new TrackDto
        {
            Artist = t.Artist,
            Title = t.Title,
            Duration = t.Duration,
            Selected = true,
        }, (_, _) => UpdateCounts())).ToList();

        _view = CollectionViewSource.GetDefaultView(_items);
        _view.Filter = FilterItem;
        TracksGrid.ItemsSource = _view;
        UpdateCounts();
    }

    private bool FilterItem(object obj)
    {
        if (obj is not TrackItemViewModel vm) return false;
        var q = FilterBox.Text.Trim();
        if (string.IsNullOrEmpty(q)) return true;
        return vm.Artist.Contains(q, StringComparison.OrdinalIgnoreCase)
            || vm.Title.Contains(q, StringComparison.OrdinalIgnoreCase);
    }

    private void FilterBox_TextChanged(object sender, TextChangedEventArgs e)
    {
        _view.Refresh();
    }

    private void SelectAll_Click(object sender, RoutedEventArgs e)
    {
        foreach (TrackItemViewModel item in _view)
            item.Selected = true;
        UpdateCounts();
    }

    private void DeselectAll_Click(object sender, RoutedEventArgs e)
    {
        foreach (TrackItemViewModel item in _view)
            item.Selected = false;
        UpdateCounts();
    }

    private void Start_Click(object sender, RoutedEventArgs e)
    {
        if (SelectedIndices.Count == 0)
        {
            MessageBox.Show("Select at least one track.", "No Tracks Selected", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        DialogResult = true;
    }

    private void UpdateCounts()
    {
        var sel = _items.Count(i => i.Selected);
        CountsText.Text = $"Selected: {sel} / {_items.Count}";
    }
}
