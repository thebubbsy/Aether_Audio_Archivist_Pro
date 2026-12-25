using AetherArchivist.Core;

namespace AetherArchivist.Wpf.ViewModels;

public sealed class TrackItemViewModel : ObservableObject
{
    private bool _selected = true;
    private string _status = "WAITING FOR PROPAGATION";
    private string _speedOrSize = string.Empty;
    private readonly Action<int, bool>? _onSelectionChanged;
    private bool _suppressCallback;

    public TrackItemViewModel(int index, TrackDto dto, Action<int, bool>? onSelectionChanged = null)
    {
        Index = index;
        Artist = dto.Artist;
        Title = dto.Title;
        Duration = dto.Duration;
        _selected = dto.Selected;
        _status = dto.Status;
        if (dto.SizeBytes > 0)
            _speedOrSize = StatsFormatter.FormatSize(dto.SizeBytes);
        _onSelectionChanged = onSelectionChanged;
    }

    public int Index { get; }
    public int DisplayNumber => Index + 1;
    public string Artist { get; }
    public string Title { get; }
    public string Duration { get; }

    public bool Selected
    {
        get => _selected;
        set
        {
            if (SetProperty(ref _selected, value) && !_suppressCallback)
                _onSelectionChanged?.Invoke(Index, value);
        }
    }

    public void SetSelectedSilent(bool value)
    {
        _suppressCallback = true;
        try { SetProperty(ref _selected, value, nameof(Selected)); }
        finally { _suppressCallback = false; }
    }

    public string Status
    {
        get => _status;
        set
        {
            if (SetProperty(ref _status, value))
                OnPropertyChanged(nameof(StatusBadge));
        }
    }

    public string StatusBadge => Status switch
    {
        "WAITING FOR PROPAGATION" => "[ WAIT ]",
        "MATCHING" => "[ SRCH ]",
        "QUEUED" => "[ REDY ]",
        "ARCHIVING" => "[ ARCH ]",
        "COMPLETE" => "[ DONE ]",
        "FAILED" => "[ FAIL ]",
        "NO MATCH" => "[ MISS ]",
        "AWAITING USER DECISION" => "[ USER ]",
        "ALREADY ARCHIVED" => "[ SKIP ]",
        "CANCELLED" => "[ CANC ]",
        _ => Status,
    };

    public string SpeedOrSize
    {
        get => _speedOrSize;
        set => SetProperty(ref _speedOrSize, value);
    }
}
