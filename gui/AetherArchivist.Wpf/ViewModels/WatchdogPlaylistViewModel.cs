using AetherArchivist.Core;

namespace AetherArchivist.Wpf.ViewModels;

public sealed class WatchdogPlaylistViewModel : ObservableObject
{
    private string _name;
    private int _trackCount;
    private string _status;

    public WatchdogPlaylistViewModel(WatchdogEntryDto dto)
    {
        Index = dto.Index;
        Url = dto.Url;
        _name = dto.Name;
        _trackCount = dto.TrackCount;
        _status = dto.Status;
        Tracks = dto.Tracks;
    }

    public int Index { get; }
    public int DisplayNumber => Index + 1;
    public string Url { get; }
    public List<TrackDto> Tracks { get; private set; }

    public string Name
    {
        get => _name;
        set => SetProperty(ref _name, value);
    }

    public int TrackCount
    {
        get => _trackCount;
        set => SetProperty(ref _trackCount, value);
    }

    public string Status
    {
        get => _status;
        set => SetProperty(ref _status, value);
    }

    public void UpdateFrom(WatchdogEntryDto dto)
    {
        Name = dto.Name;
        TrackCount = dto.TrackCount;
        Status = dto.Status;
        if (dto.Tracks is { Count: > 0 })
            Tracks = dto.Tracks;
    }
}
