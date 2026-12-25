using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using AetherArchivist.Core;

namespace AetherArchivist.Wpf.Services;

public sealed class EngineHost : IAsyncDisposable
{
    private Process? _process;
    private readonly SemaphoreSlim _writeLock = new(1, 1);
    private readonly ConcurrentDictionary<string, TaskCompletionSource<RpcEnvelope>> _pending = new();
    private Task? _stdoutLoop;
    private Task? _stderrLoop;
    private int _nextId;
    private bool _disposed;

    public event Action<string, JsonElement>? EventReceived;
    public event Action<string>? EngineError;
    public event Action<int>? EngineExited;

    public bool IsRunning => _process is { HasExited: false };

    public Task StartAsync(CancellationToken ct = default)
    {
        if (IsRunning)
            return Task.CompletedTask;

        var cmd = EngineLocator.Locate(typeof(EngineHost).Assembly);
        var psi = new ProcessStartInfo
        {
            FileName = cmd.FileName,
            WorkingDirectory = cmd.WorkingDirectory ?? string.Empty,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false),
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };

        foreach (var arg in cmd.PrefixArgs)
            psi.ArgumentList.Add(arg);
        psi.ArgumentList.Add("--rpc");

        _process = Process.Start(psi)
            ?? throw new InvalidOperationException("Failed to start Aether engine process.");

        _process.EnableRaisingEvents = true;
        _process.Exited += (_, _) =>
        {
            var code = 0;
            try { code = _process?.ExitCode ?? -1; } catch { }
            foreach (var kv in _pending)
            {
                if (_pending.TryRemove(kv.Key, out var tcs))
                    tcs.TrySetCanceled();
            }
            EngineExited?.Invoke(code);
        };

        _stdoutLoop = Task.Run(() => ReadStdoutLoopAsync(_process.StandardOutput, ct), ct);
        _stderrLoop = Task.Run(() => ReadStderrLoopAsync(_process.StandardError, ct), ct);
        return Task.CompletedTask;
    }

    public async Task<RpcEnvelope> SendAsync(string command, object? parameters = null, CancellationToken ct = default)
    {
        if (!IsRunning || _process is null)
            throw new InvalidOperationException("Engine process is not running.");

        var id = Interlocked.Increment(ref _nextId).ToString();
        var tcs = new TaskCompletionSource<RpcEnvelope>(TaskCreationOptions.RunContinuationsAsynchronously);
        _pending[id] = tcs;

        var json = RpcProtocol.SerializeCommand(id, command, parameters);
        await _writeLock.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            await _process.StandardInput.WriteLineAsync(json).ConfigureAwait(false);
            await _process.StandardInput.FlushAsync(ct).ConfigureAwait(false);
        }
        catch
        {
            _pending.TryRemove(id, out _);
            throw;
        }
        finally
        {
            _writeLock.Release();
        }

        using var reg = ct.Register(() => tcs.TrySetCanceled(ct));
        return await tcs.Task.ConfigureAwait(false);
    }

    private async Task ReadStdoutLoopAsync(StreamReader reader, CancellationToken ct)
    {
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var line = await reader.ReadLineAsync(ct).ConfigureAwait(false);
                if (line is null)
                    break;

                var env = RpcProtocol.ParseEnvelope(line);
                if (env is null)
                    continue;

                if (env.Type == "response" && env.Id is not null)
                {
                    if (_pending.TryRemove(env.Id, out var tcs))
                        tcs.TrySetResult(env);
                }
                else if (env.Type == "event" && env.Event is not null)
                {
                    EventReceived?.Invoke(env.Event, env.Data.Clone());
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
        catch (Exception ex)
        {
            EngineError?.Invoke($"Engine stdout reader error: {ex.Message}");
        }
    }

    private async Task ReadStderrLoopAsync(StreamReader reader, CancellationToken ct)
    {
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var line = await reader.ReadLineAsync(ct).ConfigureAwait(false);
                if (line is null)
                    break;
                if (!string.IsNullOrWhiteSpace(line))
                    EngineError?.Invoke(line);
            }
        }
        catch (OperationCanceledException)
        {
        }
        catch
        {
        }
    }

    public static void LaunchTuiProcess(CliOptions options)
    {
        var cmd = EngineLocator.Locate(typeof(EngineHost).Assembly);
        var psi = new ProcessStartInfo
        {
            FileName = cmd.FileName,
            WorkingDirectory = cmd.WorkingDirectory ?? string.Empty,
            UseShellExecute = true,
            CreateNoWindow = false,
        };

        var args = new List<string>(cmd.PrefixArgs);
        args.AddRange(options.BuildEngineArguments(tuiMode: true));
        foreach (var arg in args)
            psi.ArgumentList.Add(arg);

        Process.Start(psi);
    }

    public async ValueTask DisposeAsync()
    {
        if (_disposed) return;
        _disposed = true;

        if (IsRunning && _process is not null)
        {
            try
            {
                using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(2));
                await SendAsync("shutdown", null, cts.Token).ConfigureAwait(false);
            }
            catch
            {
            }

            try
            {
                if (!_process.HasExited)
                {
                    if (!_process.WaitForExit(1500))
                        _process.Kill(entireProcessTree: true);
                }
            }
            catch
            {
            }
        }

        if (_stdoutLoop is not null)
        {
            try { await Task.WhenAny(_stdoutLoop, Task.Delay(500)).ConfigureAwait(false); } catch { }
        }
        if (_stderrLoop is not null)
        {
            try { await Task.WhenAny(_stderrLoop, Task.Delay(500)).ConfigureAwait(false); } catch { }
        }

        _process?.Dispose();
        _writeLock.Dispose();
    }
}
