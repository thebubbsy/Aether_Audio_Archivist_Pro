using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Media;
using AetherArchivist.Core;
using AetherArchivist.Wpf.Services;
using AetherArchivist.Wpf.ViewModels;

namespace AetherArchivist.Wpf;

public partial class App : Application
{
    private const int AttachParentProcess = -1;

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AttachConsole(int dwProcessId);

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        var options = CliOptions.Parse(e.Args);
        if (options.Mode == LaunchMode.Help)
        {
            ShowConsoleOrDialog(CliOptions.UsageText, "Aether Audio Archivist Pro — Help");
            Shutdown(0);
            return;
        }

        if (options.Mode == LaunchMode.Version)
        {
            ShowConsoleOrDialog("Aether Audio Archivist Pro 2.0.0", "Aether Audio Archivist Pro — Version");
            Shutdown(0);
            return;
        }

        if (options.Mode == LaunchMode.Tui)
        {
            try
            {
                EngineHost.LaunchTuiProcess(options);
                Shutdown(0);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    $"Failed to launch TUI mode:\n{ex.Message}",
                    "Aether Audio Archivist Pro",
                    MessageBoxButton.OK,
                    MessageBoxImage.Error);
                Shutdown(1);
            }
            return;
        }

        ApplyTheme(options.Theme ?? "matrix");

        var host = new EngineHost();
        var vm = new MainViewModel(host, options);
        var window = new MainWindow(vm);
        MainWindow = window;
        window.Show();
    }

    public static void ApplyTheme(string? themeName)
    {
        var palette = ThemePalette.Get(themeName);
        var resources = Current.Resources;
        SetBrush(resources, "BgBrush", palette.Bg);
        SetBrush(resources, "SurfaceBrush", palette.Surface);
        SetBrush(resources, "BorderBrushTheme", palette.Border);
        SetBrush(resources, "AccentBrush", palette.Accent);
        SetBrush(resources, "TextBrush", palette.Text);
        SetBrush(resources, "DimBrush", palette.Dim);
        SetBrush(resources, "SuccessBrush", palette.Success);
        SetBrush(resources, "WarningBrush", palette.Warning);
        SetBrush(resources, "ErrorBrush", palette.Error);
    }

    private static void SetBrush(ResourceDictionary resources, string key, string hex)
    {
        var color = (Color)ColorConverter.ConvertFromString(hex);
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        resources[key] = brush;
    }

    private static void ShowConsoleOrDialog(string text, string title)
    {
        if (Console.IsOutputRedirected || (OperatingSystem.IsWindows() && AttachConsole(AttachParentProcess)))
        {
            try
            {
                Console.WriteLine(text);
                return;
            }
            catch
            {
                // Fall back to dialog below.
            }
        }
        MessageBox.Show(text, title, MessageBoxButton.OK, MessageBoxImage.Information);
    }
}
