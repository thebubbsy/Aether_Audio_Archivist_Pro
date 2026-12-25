using System.Collections.ObjectModel;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using AetherArchivist.Core;
using AetherArchivist.Wpf.Services;

namespace AetherArchivist.Wpf.ViewModels;

public sealed class MainViewModel : ObservableObject, IAsyncDisposable
{
    private readonly EngineHost _host;
    private readonly CliOptions _initialOptions;
    private readonly StringBuilder _opsLogBuilder = new();
    private readonly StringBuilder _wdLogBuilder = new();
    private bool _initializing = true;

    private string _url = string.Empty;
    private string _library = "Aether_Archive";
    private string _outputDir = string.Empty;
    private int _threads = 16;
    private string _engine = "cpu";
    private string _visualTheme = ThemePalette.DefaultName;
    private string _audioFormat = "mp3";
    private string _audioQuality = "320";
    private bool _includeRecommended;
    private bool _autoOpenFolder = true;
    private int _selectedTabIndex;

    private bool _ffmpegOk;
    private bool _playwrightOk;
    private bool _cudaAvailable;
    private string _ffmpegStatus = "FFmpeg: Checking...";
    private string _playwrightStatus = "Chromium: Checking...";
    private string _cudaStatus = "CUDA: Checking...";

    private bool _isBootstrapping;
    private string _bootstrapMessage = string.Empty;
    private int _bootstrapPercent;

    private string _harvestTimerText = "HARVEST: 0.0s";
    private string _ingestTimerText = "INGEST: 0.0s";
    private string _totalSizeText = "SIZE: 0.00 MB";
    private string _rateText = "RATE: 0.0/min";
    private string _countsText = "DONE: 0  |  MISS: 0  |  FAIL: 0  |  TOTAL: 0";
    private double _progressValue;
    private double _progressMax = 100;
    private bool _autoScrollLog = true;
    private string _opsLogText = string.Empty;
    private PointCollection _sparklinePoints = new();
    private string _currentTargetDir = string.Empty;
    private MissionMetricsDto? _lastMetrics;
    private bool _isMissionBusy;
    private bool _isScraping;
    private bool _isIngesting;

    private bool _watchdogRunning;
    private string _watchdogStatusText = "STOPPED";
    private string _watchdogCountsText = "PLAYLISTS: 0  |  TOTAL TRACKS: 0  |  PROCESSED: 0";
    private string _manualWatchdogUrl = string.Empty;
    private string _wdLogText = string.Empty;
    private WatchdogPlaylistViewModel? _selectedWatchdogEntry;

    private HistoryEntryViewModel? _selectedHistoryEntry;

    public MainViewModel(EngineHost host, CliOptions initialOptions)
    {
        _host = host;
        _initialOptions = initialOptions;

        if (!string.IsNullOrWhiteSpace(initialOptions.Url)) _url = initialOptions.Url;
        if (!string.IsNullOrWhiteSpace(initialOptions.Library)) _library = initialOptions.Library;
        if (initialOptions.Threads.HasValue) _threads = initialOptions.Threads.Value;
        if (!string.IsNullOrWhiteSpace(initialOptions.Engine)) _engine = initialOptions.Engine;
        if (!string.IsNullOrWhiteSpace(initialOptions.Theme)) _visualTheme = initialOptions.Theme;
        if (!string.IsNullOrWhiteSpace(initialOptions.Format)) _audioFormat = initialOptions.Format;
        if (!string.IsNullOrWhiteSpace(initialOptions.Quality)) _audioQuality = initialOptions.Quality;
        if (!string.IsNullOrWhiteSpace(initialOptions.OutputDir)) _outputDir = initialOptions.OutputDir;
        if (initialOptions.IncludeRecommended) _includeRecommended = true;

        _host.EventReceived += OnHostEvent;
        _host.EngineError += msg => RunOnUi(() => AppendOpsLog($"[STDERR] {msg}"));
        _host.EngineExited += code => RunOnUi(() => AppendOpsLog($"[SYSTEM] Engine exited (code {code})."));

        InitializeMissionCommand = new AsyncRelayCommand(InitializeMissionAsync);
        StartWatchdogFromLaunchpadCommand = new AsyncRelayCommand(StartWatchdogFromLaunchpadAsync);
        SelectAllCommand = new AsyncRelayCommand(() => SendSafeAsync("select_all"));
        SelectNoneCommand = new AsyncRelayCommand(() => SendSafeAsync("select_none"));
        StartIngestCommand = new AsyncRelayCommand(StartIngestAsync);
        CancelMissionCommand = new AsyncRelayCommand(() => SendSafeAsync("cancel_mission"));
        OpenFolderCommand = new AsyncRelayCommand(OpenCurrentFolderAsync);
        ToggleWatchdogCommand = new AsyncRelayCommand(ToggleWatchdogAsync);
        ScanClipboardHistoryCommand = new AsyncRelayCommand(() => SendSafeAsync("watchdog_scan_history"));
        AddWatchdogUrlCommand = new AsyncRelayCommand(AddManualWatchdogUrlAsync);
        StartSelectedWatchdogCommand = new AsyncRelayCommand(StartSelectedWatchdogAsync);
        ProcessAllWatchdogCommand = new AsyncRelayCommand(ProcessAllWatchdogAsync);
        RemoveWatchdogCommand = new AsyncRelayCommand(RemoveSelectedWatchdogAsync);
        ClearWatchdogCommand = new AsyncRelayCommand(() => SendSafeAsync("watchdog_clear"));
        RefreshHistoryCommand = new AsyncRelayCommand(LoadHistoryAsync);
        DeleteHistoryCommand = new AsyncRelayCommand(DeleteSelectedHistoryAsync);
        RerunHistoryCommand = new AsyncRelayCommand(RerunSelectedHistoryAsync);
        OpenHistoryFolderCommand = new AsyncRelayCommand(OpenSelectedHistoryFolderAsync);
        ClearOpsLogCommand = new RelayCommand(() => { _opsLogBuilder.Clear(); OpsLogText = string.Empty; });
        LaunchTuiCommand = new RelayCommand(LaunchTui);
        ShowLastReportCommand = new RelayCommand(() =>
        {
            if (_lastMetrics is not null)
                MissionReportReady?.Invoke(_lastMetrics, _currentTargetDir);
        });
    }

    public event Action<AmbiguityRequestDto>? AmbiguityRequested;
    public event Action<MissionMetricsDto, string>? MissionReportReady;
    public event Action? OpsLogAppended;
    public event Action? WdLogAppended;

    public ObservableCollection<TrackItemViewModel> Tracks { get; } = new();
    public ObservableCollection<WatchdogPlaylistViewModel> WatchdogEntries { get; } = new();
    public ObservableCollection<HistoryEntryViewModel> HistoryEntries { get; } = new();

    public IReadOnlyList<string> ThemeOptions { get; } = ThemePalette.Names;
    public IReadOnlyList<string> EngineOptions { get; } = new[] { "cpu", "gpu" };
    public IReadOnlyList<string> FormatOptions { get; } = new[] { "mp3", "m4a", "flac" };
    public IReadOnlyList<string> QualityOptions { get; } = new[] { "320", "0", "192" };

    public AsyncRelayCommand InitializeMissionCommand { get; }
    public AsyncRelayCommand StartWatchdogFromLaunchpadCommand { get; }
    public AsyncRelayCommand SelectAllCommand { get; }
    public AsyncRelayCommand SelectNoneCommand { get; }
    public AsyncRelayCommand StartIngestCommand { get; }
    public AsyncRelayCommand CancelMissionCommand { get; }
    public AsyncRelayCommand OpenFolderCommand { get; }
    public AsyncRelayCommand ToggleWatchdogCommand { get; }
    public AsyncRelayCommand ScanClipboardHistoryCommand { get; }
    public AsyncRelayCommand AddWatchdogUrlCommand { get; }
    public AsyncRelayCommand StartSelectedWatchdogCommand { get; }
    public AsyncRelayCommand ProcessAllWatchdogCommand { get; }
    public AsyncRelayCommand RemoveWatchdogCommand { get; }
    public AsyncRelayCommand ClearWatchdogCommand { get; }
    public AsyncRelayCommand RefreshHistoryCommand { get; }
    public AsyncRelayCommand DeleteHistoryCommand { get; }
    public AsyncRelayCommand RerunHistoryCommand { get; }
    public AsyncRelayCommand OpenHistoryFolderCommand { get; }
    public RelayCommand ClearOpsLogCommand { get; }
    public RelayCommand LaunchTuiCommand { get; }
    public RelayCommand ShowLastReportCommand { get; }

    public string Url { get => _url; set => SetProperty(ref _url, value); }
    public string Library { get => _library; set { if (SetProperty(ref _library, value)) SaveSettingsSoon(); } }
    public string OutputDir { get => _outputDir; set { if (SetProperty(ref _outputDir, value)) SaveSettingsSoon(); } }
    public int Threads { get => _threads; set { if (SetProperty(ref _threads, Math.Clamp(value, 1, 64))) SaveSettingsSoon(); } }
    public string Engine { get => _engine; set { if (SetProperty(ref _engine, value)) SaveSettingsSoon(); } }
    public string AudioFormat { get => _audioFormat; set { if (SetProperty(ref _audioFormat, value)) SaveSettingsSoon(); } }
    public string AudioQuality { get => _audioQuality; set { if (SetProperty(ref _audioQuality, value)) SaveSettingsSoon(); } }
    public bool IncludeRecommended { get => _includeRecommended; set { if (SetProperty(ref _includeRecommended, value)) SaveSettingsSoon(); } }
    public bool AutoOpenFolder { get => _autoOpenFolder; set { if (SetProperty(ref _autoOpenFolder, value)) SaveSettingsSoon(); } }
    public int SelectedTabIndex { get => _selectedTabIndex; set => SetProperty(ref _selectedTabIndex, value); }

    public string VisualTheme
    {
        get => _visualTheme;
        set
        {
            if (SetProperty(ref _visualTheme, value))
            {
                App.ApplyTheme(value);
                SaveSettingsSoon();
            }
        }
    }

    public string FfmpegStatus { get => _ffmpegStatus; set => SetProperty(ref _ffmpegStatus, value); }
    public string PlaywrightStatus { get => _playwrightStatus; set => SetProperty(ref _playwrightStatus, value); }
    public string CudaStatus { get => _cudaStatus; set => SetProperty(ref _cudaStatus, value); }
    public bool IsBootstrapping { get => _isBootstrapping; set => SetProperty(ref _isBootstrapping, value); }
    public string BootstrapMessage { get => _bootstrapMessage; set => SetProperty(ref _bootstrapMessage, value); }
    public int BootstrapPercent { get => _bootstrapPercent; set => SetProperty(ref _bootstrapPercent, value); }

    public string HarvestTimerText { get => _harvestTimerText; set => SetProperty(ref _harvestTimerText, value); }
    public string IngestTimerText { get => _ingestTimerText; set => SetProperty(ref _ingestTimerText, value); }
    public string TotalSizeText { get => _totalSizeText; set => SetProperty(ref _totalSizeText, value); }
    public string RateText { get => _rateText; set => SetProperty(ref _rateText, value); }
    public string CountsText { get => _countsText; set => SetProperty(ref _countsText, value); }
    public double ProgressValue { get => _progressValue; set => SetProperty(ref _progressValue, value); }
    public double ProgressMax { get => _progressMax; set => SetProperty(ref _progressMax, value); }
    public bool AutoScrollLog { get => _autoScrollLog; set => SetProperty(ref _autoScrollLog, value); }
    public string OpsLogText { get => _opsLogText; set => SetProperty(ref _opsLogText, value); }
    public PointCollection SparklinePoints { get => _sparklinePoints; set => SetProperty(ref _sparklinePoints, value); }
    public bool IsMissionBusy { get => _isMissionBusy; set => SetProperty(ref _isMissionBusy, value); }
    public bool HasLastReport => _lastMetrics is not null;

    public bool WatchdogRunning
    {
        get => _watchdogRunning;
        set
        {
            if (SetProperty(ref _watchdogRunning, value))
                OnPropertyChanged(nameof(WatchdogToggleLabel));
        }
    }

    public string WatchdogToggleLabel => WatchdogRunning ? "Stop Watchdog" : "Start Watchdog";
    public string WatchdogStatusText { get => _watchdogStatusText; set => SetProperty(ref _watchdogStatusText, value); }
    public string WatchdogCountsText { get => _watchdogCountsText; set => SetProperty(ref _watchdogCountsText, value); }
    public string ManualWatchdogUrl { get => _manualWatchdogUrl; set => SetProperty(ref _manualWatchdogUrl, value); }
    public string WdLogText { get => _wdLogText; set => SetProperty(ref _wdLogText, value); }
    public WatchdogPlaylistViewModel? SelectedWatchdogEntry { get => _selectedWatchdogEntry; set => SetProperty(ref _selectedWatchdogEntry, value); }
    public HistoryEntryViewModel? SelectedHistoryEntry { get => _selectedHistoryEntry; set => SetProperty(ref _selectedHistoryEntry, value); }

    public async Task InitializeAsync()
    {
        try
        {
            AppendOpsLog("[SYSTEM] Starting Aether Python engine...");
            await _host.StartAsync();
            await LoadHistoryAsync();
            _initializing = false;

            // Check / bootstrap dependencies in background without freezing UI
            IsBootstrapping = true;
            BootstrapMessage = "Checking FFmpeg and Chromium...";
            var bootResp = await _host.SendAsync("bootstrap", new { install_missing = true });
            if (bootResp.Ok)
            {
                var info = RpcProtocol.DeserializeData<SystemInfoDto>(bootResp.Data);
                if (info is not null) ApplySystemInfo(info);
            }
            IsBootstrapping = false;
        }
        catch (Exception ex)
        {
            IsBootstrapping = false;
            _initializing = false;
            AppendOpsLog($"[ERROR] Startup failed: {ex.Message}");
            MessageBox.Show(
                $"Failed to initialize Aether engine:\n{ex.Message}",
                "Aether Audio Archivist Pro",
                MessageBoxButton.OK,
                MessageBoxImage.Error);
        }
    }

    public async Task ResolveAmbiguityAsync(string requestId, int choiceIndex, string? customUrl = null)
    {
        await SendSafeAsync("resolve_ambiguity", new
        {
            request_id = requestId,
            choice_index = choiceIndex,
            custom_url = customUrl,
        });
    }

    public async Task StartWatchdogPlaylistAsync(int index, IReadOnlyList<int>? selectedIndices = null)
    {
        Tracks.Clear();
        SelectedTabIndex = 1;
        await SendSafeAsync("watchdog_start_playlist", new
        {
            index,
            selected_indices = selectedIndices,
            config = BuildMissionConfig(),
        });
    }

    private object BuildMissionConfig() => new
    {
        library = Library,
        threads = Threads,
        engine = Engine,
        audio_format = AudioFormat,
        audio_quality = AudioQuality,
        output_dir = OutputDir,
        include_recommended = IncludeRecommended,
        auto_open_folder = AutoOpenFolder,
    };

    private async Task InitializeMissionAsync()
    {
        if (string.IsNullOrWhiteSpace(Url))
        {
            MessageBox.Show("Paste a Spotify playlist or album URL first.", "Missing URL", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        Tracks.Clear();
        SelectedTabIndex = 1;
        var resp = await SendSafeAsync("start_harvest", new
        {
            url = Url.Trim(),
            library = Library,
            threads = Threads,
            engine = Engine,
            audio_format = AudioFormat,
            audio_quality = AudioQuality,
            output_dir = OutputDir,
            include_recommended = IncludeRecommended,
            auto_open_folder = AutoOpenFolder,
            auto_ingest = false,
        });
        if (resp is { Ok: false })
            AppendOpsLog($"[ERROR] {resp.Error}");
    }

    private async Task StartIngestAsync()
    {
        if (_isScraping)
        {
            AppendOpsLog("[WARN] Still harvesting tracks. Please wait.");
            return;
        }
        if (_isIngesting)
        {
            AppendOpsLog("[WARN] Ingestion already active.");
            return;
        }
        var resp = await SendSafeAsync("start_ingest");
        if (resp is { Ok: false })
            AppendOpsLog($"[WARN] {resp.Error}");
    }

    private async Task StartWatchdogFromLaunchpadAsync()
    {
        SelectedTabIndex = 2;
        if (!WatchdogRunning)
            await SendSafeAsync("watchdog_start", new { scan_history = true });
    }

    private async Task ToggleWatchdogAsync()
    {
        if (WatchdogRunning)
            await SendSafeAsync("watchdog_stop");
        else
            await SendSafeAsync("watchdog_start", new { scan_history = true });
    }

    private async Task AddManualWatchdogUrlAsync()
    {
        if (string.IsNullOrWhiteSpace(ManualWatchdogUrl))
            return;
        var resp = await SendSafeAsync("watchdog_add_url", new { url = ManualWatchdogUrl.Trim() });
        if (resp is { Ok: true })
            ManualWatchdogUrl = string.Empty;
        else if (resp is not null)
            AppendWdLog($"[WARN] {resp.Error}");
    }

    private async Task StartSelectedWatchdogAsync()
    {
        if (SelectedWatchdogEntry is null) return;
        await StartWatchdogPlaylistAsync(SelectedWatchdogEntry.Index);
    }

    private async Task ProcessAllWatchdogAsync()
    {
        Tracks.Clear();
        SelectedTabIndex = 1;
        var resp = await SendSafeAsync("watchdog_process_all", new { config = BuildMissionConfig() });
        if (resp is { Ok: false })
            AppendWdLog($"[WARN] {resp.Error}");
    }

    private async Task RemoveSelectedWatchdogAsync()
    {
        if (SelectedWatchdogEntry is null) return;
        await SendSafeAsync("watchdog_remove", new { index = SelectedWatchdogEntry.Index });
    }

    private async Task OpenCurrentFolderAsync()
    {
        await SendSafeAsync("open_folder", new
        {
            path = string.IsNullOrWhiteSpace(_currentTargetDir) ? null : _currentTargetDir,
            library = Library,
            output_dir = OutputDir,
        });
    }

    private async Task LoadHistoryAsync()
    {
        var resp = await SendSafeAsync("get_history");
        if (resp is null || !resp.Ok) return;
        if (resp.Data.TryGetProperty("entries", out var arr))
        {
            var dtos = RpcProtocol.DeserializeData<List<HistoryEntryDto>>(arr) ?? new List<HistoryEntryDto>();
            HistoryEntries.Clear();
            foreach (var dto in dtos)
                HistoryEntries.Add(new HistoryEntryViewModel(dto));
        }
    }

    private async Task DeleteSelectedHistoryAsync()
    {
        if (SelectedHistoryEntry is null) return;
        var resp = await SendSafeAsync("delete_history_entry", new { key = SelectedHistoryEntry.Timestamp });
        if (resp is { Ok: true })
            await LoadHistoryAsync();
    }

    private async Task RerunSelectedHistoryAsync()
    {
        if (SelectedHistoryEntry is null) return;
        Url = SelectedHistoryEntry.PlaylistUrl;
        Library = SelectedHistoryEntry.Library;
        await InitializeMissionAsync();
    }

    private async Task OpenSelectedHistoryFolderAsync()
    {
        if (SelectedHistoryEntry is null) return;
        await SendSafeAsync("open_folder", new
        {
            path = string.IsNullOrWhiteSpace(SelectedHistoryEntry.TargetDir) ? null : SelectedHistoryEntry.TargetDir,
            library = SelectedHistoryEntry.Library,
            output_dir = OutputDir,
        });
    }

    private void LaunchTui()
    {
        var opts = new CliOptions
        {
            Mode = LaunchMode.Tui,
            Url = Url,
            Library = Library,
            Threads = Threads,
            Engine = Engine,
            Theme = VisualTheme,
            Format = AudioFormat,
            Quality = AudioQuality,
            OutputDir = OutputDir,
            IncludeRecommended = IncludeRecommended,
        };
        try
        {
            EngineHost.LaunchTuiProcess(opts);
            AppendOpsLog("[SYSTEM] Launched Textual TUI window.");
        }
        catch (Exception ex)
        {
            AppendOpsLog($"[ERROR] Failed to launch TUI: {ex.Message}");
            MessageBox.Show($"Failed to launch TUI:\n{ex.Message}", "Launch TUI", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void SaveSettingsSoon()
    {
        if (_initializing || !_host.IsRunning) return;
        _ = SendSafeAsync("save_settings", new
        {
            visual_theme = VisualTheme,
            library = Library,
            threads = Threads,
            engine = Engine,
            audio_format = AudioFormat,
            audio_quality = AudioQuality,
            output_dir = OutputDir,
            include_recommended = IncludeRecommended,
            auto_open_folder = AutoOpenFolder,
        });
    }

    private async Task<RpcEnvelope?> SendSafeAsync(string cmd, object? parameters = null)
    {
        try
        {
            if (!_host.IsRunning) return null;
            return await _host.SendAsync(cmd, parameters);
        }
        catch (Exception ex)
        {
            RunOnUi(() => AppendOpsLog($"[RPC ERROR] {cmd}: {ex.Message}"));
            return null;
        }
    }

    private void OnHostEvent(string eventName, JsonElement data)
    {
        RunOnUi(() => HandleEventOnUi(eventName, data));
    }

    private void HandleEventOnUi(string eventName, JsonElement data)
    {
        switch (eventName)
        {
            case "ready":
                if (data.TryGetProperty("settings", out var sElem))
                {
                    var s = RpcProtocol.DeserializeData<AppSettingsDto>(sElem);
                    if (s is not null)
                    {
                        if (string.IsNullOrWhiteSpace(_initialOptions.Theme)) VisualTheme = s.VisualTheme;
                        if (string.IsNullOrWhiteSpace(_initialOptions.Library)) Library = s.Library;
                        if (!_initialOptions.Threads.HasValue) Threads = s.Threads;
                        if (string.IsNullOrWhiteSpace(_initialOptions.Engine)) Engine = s.Engine;
                        if (string.IsNullOrWhiteSpace(_initialOptions.Format)) AudioFormat = s.AudioFormat;
                        if (string.IsNullOrWhiteSpace(_initialOptions.Quality)) AudioQuality = s.AudioQuality;
                        if (string.IsNullOrWhiteSpace(_initialOptions.OutputDir)) OutputDir = s.OutputDir;
                        if (!_initialOptions.IncludeRecommended) IncludeRecommended = s.IncludeRecommended;
                        AutoOpenFolder = s.AutoOpenFolder;
                    }
                }
                if (data.TryGetProperty("system_info", out var iElem))
                {
                    var info = RpcProtocol.DeserializeData<SystemInfoDto>(iElem);
                    if (info is not null) ApplySystemInfo(info);
                }
                break;

            case "bootstrap_progress":
                IsBootstrapping = true;
                if (data.TryGetProperty("message", out var bm))
                    BootstrapMessage = bm.GetString() ?? string.Empty;
                if (data.TryGetProperty("percent", out var bp) && bp.ValueKind == JsonValueKind.Number)
                    BootstrapPercent = bp.GetInt32();
                AppendOpsLog($"[BOOTSTRAP] {BootstrapMessage}");
                break;

            case "log":
                var msg = data.TryGetProperty("message", out var lm) ? lm.GetString() ?? string.Empty : string.Empty;
                var scope = data.TryGetProperty("scope", out var ls) ? ls.GetString() ?? "archivist" : "archivist";
                if (scope == "watchdog") AppendWdLog(msg);
                else AppendOpsLog(msg);
                break;

            case "mission_started":
                Tracks.Clear();
                if (data.TryGetProperty("target_dir", out var td))
                    _currentTargetDir = td.GetString() ?? string.Empty;
                _isScraping = true;
                IsMissionBusy = true;
                break;

            case "track_added":
                if (data.TryGetProperty("index", out var ai) && data.TryGetProperty("track", out var tElem))
                {
                    var dto = RpcProtocol.DeserializeData<TrackDto>(tElem);
                    if (dto is not null)
                    {
                        var vm = new TrackItemViewModel(ai.GetInt32(), dto, (idx, sel) =>
                        {
                            _ = SendSafeAsync("set_track_selection", new { indices = new[] { idx }, selected = sel });
                        });
                        Tracks.Add(vm);
                    }
                }
                break;

            case "track_updated":
                if (data.TryGetProperty("index", out var ui))
                {
                    var idx = ui.GetInt32();
                    var item = Tracks.FirstOrDefault(t => t.Index == idx);
                    if (item is not null)
                    {
                        if (data.TryGetProperty("status", out var st))
                            item.Status = st.GetString() ?? item.Status;
                        if (data.TryGetProperty("selected", out var sel))
                            item.SetSelectedSilent(sel.GetBoolean());
                        if (data.TryGetProperty("speed_bps", out var sp))
                            item.SpeedOrSize = StatsFormatter.FormatSpeed(sp.GetDouble());
                        if (data.TryGetProperty("size_bytes", out var sb))
                            item.SpeedOrSize = StatsFormatter.FormatSize(sb.GetInt64());
                    }
                }
                break;

            case "harvest_complete":
                _isScraping = false;
                break;

            case "telemetry":
                var tel = RpcProtocol.DeserializeData<TelemetryDto>(data);
                if (tel is not null)
                {
                    _isScraping = tel.IsScraping;
                    _isIngesting = tel.IsIngesting;
                    IsMissionBusy = tel.IsScraping || tel.IsIngesting;
                    HarvestTimerText = $"HARVEST: {tel.HarvestSeconds:F1}s";
                    IngestTimerText = $"INGEST: {tel.IngestSeconds:F1}s";
                    TotalSizeText = $"SIZE: {StatsFormatter.FormatSize(tel.TotalSizeBytes)}";
                    RateText = $"RATE: {tel.RatePerMin:F1}/min";
                    CountsText = $"DONE: {tel.Complete}  |  MISS: {tel.NoMatch}  |  FAIL: {tel.Failed}  |  TOTAL: {tel.Total}";
                    ProgressMax = Math.Max(1, tel.Total);
                    ProgressValue = tel.Progress;
                    SparklinePoints = BuildSparklinePoints(tel.Sparkline, 120, 26);
                }
                break;

            case "ambiguity_request":
                var req = RpcProtocol.DeserializeData<AmbiguityRequestDto>(data);
                if (req is not null)
                    AmbiguityRequested?.Invoke(req);
                break;

            case "mission_complete":
                _isScraping = false;
                _isIngesting = false;
                IsMissionBusy = false;
                if (data.TryGetProperty("target_dir", out var mtd))
                    _currentTargetDir = mtd.GetString() ?? _currentTargetDir;
                if (data.TryGetProperty("metrics", out var me))
                {
                    _lastMetrics = RpcProtocol.DeserializeData<MissionMetricsDto>(me);
                    OnPropertyChanged(nameof(HasLastReport));
                    if (_lastMetrics is not null)
                        MissionReportReady?.Invoke(_lastMetrics, _currentTargetDir);
                }
                _ = LoadHistoryAsync();
                break;

            case "mission_cancelled":
                _isScraping = false;
                _isIngesting = false;
                IsMissionBusy = false;
                break;

            case "watchdog_status":
                if (data.TryGetProperty("is_running", out var wr))
                    WatchdogRunning = wr.GetBoolean();
                if (data.TryGetProperty("state", out var ws))
                    WatchdogStatusText = ws.GetString() ?? string.Empty;
                var pCount = data.TryGetProperty("playlist_count", out var pc) ? pc.GetInt32() : 0;
                var tCount = data.TryGetProperty("total_tracks", out var tc) ? tc.GetInt32() : 0;
                var procCount = data.TryGetProperty("processed", out var prc) ? prc.GetInt32() : 0;
                WatchdogCountsText = $"PLAYLISTS: {pCount}  |  TOTAL TRACKS: {tCount}  |  PROCESSED: {procCount}";
                break;

            case "watchdog_playlist_added":
                if (data.TryGetProperty("entry", out var ae))
                {
                    var entry = RpcProtocol.DeserializeData<WatchdogEntryDto>(ae);
                    if (entry is not null)
                        WatchdogEntries.Add(new WatchdogPlaylistViewModel(entry));
                }
                break;

            case "watchdog_playlist_updated":
                if (data.TryGetProperty("index", out var wi) && data.TryGetProperty("entry", out var ue))
                {
                    var entry = RpcProtocol.DeserializeData<WatchdogEntryDto>(ue);
                    var existing = WatchdogEntries.FirstOrDefault(e => e.Index == wi.GetInt32());
                    if (entry is not null && existing is not null)
                        existing.UpdateFrom(entry);
                }
                break;

            case "watchdog_playlist_removed":
                if (data.TryGetProperty("index", out var ri))
                {
                    var rem = WatchdogEntries.FirstOrDefault(e => e.Index == ri.GetInt32());
                    if (rem is not null) WatchdogEntries.Remove(rem);
                }
                break;

            case "watchdog_cleared":
                WatchdogEntries.Clear();
                break;
        }
    }

    private void ApplySystemInfo(SystemInfoDto info)
    {
        _ffmpegOk = info.FfmpegOk;
        _playwrightOk = info.PlaywrightOk;
        _cudaAvailable = info.CudaAvailable;
        FfmpegStatus = _ffmpegOk ? "FFmpeg: OK" : "FFmpeg: Missing";
        PlaywrightStatus = _playwrightOk ? "Chromium: OK" : "Chromium: Missing";
        CudaStatus = _cudaAvailable ? "CUDA: Ready" : "CUDA: N/A";
    }

    private static PointCollection BuildSparklinePoints(List<int> buckets, double width, double height)
    {
        var pts = new PointCollection();
        if (buckets.Count == 0)
        {
            pts.Add(new Point(0, height - 2));
            pts.Add(new Point(width, height - 2));
            return pts;
        }
        var max = Math.Max(1, buckets.Max());
        var step = buckets.Count > 1 ? width / (buckets.Count - 1) : width;
        for (int i = 0; i < buckets.Count; i++)
        {
            double x = i * step;
            double y = height - 2 - (buckets[i] / (double)max) * (height - 4);
            pts.Add(new Point(x, y));
        }
        return pts;
    }

    private void AppendOpsLog(string line)
    {
        var ts = DateTime.Now.ToString("HH:mm:ss");
        _opsLogBuilder.AppendLine($"[{ts}] {line}");
        if (_opsLogBuilder.Length > 100_000)
            _opsLogBuilder.Remove(0, _opsLogBuilder.Length - 80_000);
        OpsLogText = _opsLogBuilder.ToString();
        if (AutoScrollLog)
            OpsLogAppended?.Invoke();
    }

    private void AppendWdLog(string line)
    {
        var ts = DateTime.Now.ToString("HH:mm:ss");
        _wdLogBuilder.AppendLine($"[{ts}] {line}");
        if (_wdLogBuilder.Length > 80_000)
            _wdLogBuilder.Remove(0, _wdLogBuilder.Length - 60_000);
        WdLogText = _wdLogBuilder.ToString();
        WdLogAppended?.Invoke();
    }

    private static void RunOnUi(Action action)
    {
        var dispatcher = Application.Current?.Dispatcher;
        if (dispatcher is null || dispatcher.CheckAccess())
            action();
        else
            dispatcher.BeginInvoke(action);
    }

    public async ValueTask DisposeAsync()
    {
        await _host.DisposeAsync();
    }
}
