using System.Security.Cryptography;
using System.Text;
using AetherArchivist.Core;
using Xunit;

namespace AetherArchivist.Core.Tests;

public class CliOptionsTests
{
    [Fact]
    public void DefaultsToGuiMode()
    {
        var opts = CliOptions.Parse(Array.Empty<string>());
        Assert.Equal(LaunchMode.Gui, opts.Mode);
        Assert.Null(opts.Url);
    }

    [Fact]
    public void ParsesTuiModeAndAllArguments()
    {
        var opts = CliOptions.Parse(new[]
        {
            "--tui",
            "--url", "https://open.spotify.com/playlist/abc123",
            "--library", "MyMix",
            "--threads", "24",
            "--engine", "gpu",
            "--theme", "cyberpunk",
            "--format", "flac",
            "--quality", "0",
            "--output-dir", @"C:\Music",
            "--include-recommended",
        });

        Assert.Equal(LaunchMode.Tui, opts.Mode);
        Assert.Equal("https://open.spotify.com/playlist/abc123", opts.Url);
        Assert.Equal("MyMix", opts.Library);
        Assert.Equal(24, opts.Threads);
        Assert.Equal("gpu", opts.Engine);
        Assert.Equal("cyberpunk", opts.Theme);
        Assert.Equal("flac", opts.Format);
        Assert.Equal("0", opts.Quality);
        Assert.Equal(@"C:\Music", opts.OutputDir);
        Assert.True(opts.IncludeRecommended);

        var tuiArgs = opts.BuildEngineArguments(tuiMode: true);
        Assert.Contains("--tui", tuiArgs);
        Assert.Contains("--url", tuiArgs);
        Assert.Contains("flac", tuiArgs);
        Assert.Contains("--include-recommended", tuiArgs);

        var rpcArgs = opts.BuildEngineArguments(tuiMode: false);
        Assert.Single(rpcArgs);
        Assert.Equal("--rpc", rpcArgs[0]);
    }

    [Fact]
    public void ClampsThreadsAndHandlesHelpVersion()
    {
        Assert.Equal(64, CliOptions.Parse(new[] { "--threads", "999" }).Threads);
        Assert.Equal(1, CliOptions.Parse(new[] { "--threads", "0" }).Threads);
        Assert.Equal(LaunchMode.Help, CliOptions.Parse(new[] { "--help" }).Mode);
        Assert.Equal(LaunchMode.Version, CliOptions.Parse(new[] { "--version" }).Mode);
    }
}

public class RpcProtocolTests
{
    [Fact]
    public void RoundTripsCommandAndResponseEnvelope()
    {
        var json = RpcProtocol.SerializeCommand("req-1", "start_harvest", new { url = "https://open.spotify.com/playlist/xyz" });
        Assert.Contains("\"cmd\":\"start_harvest\"", json);
        Assert.Contains("\"id\":\"req-1\"", json);

        var env = RpcProtocol.ParseEnvelope("""{"type":"response","id":"req-1","ok":true,"data":{"started":true},"error":null}""");
        Assert.NotNull(env);
        Assert.Equal("response", env.Type);
        Assert.Equal("req-1", env.Id);
        Assert.True(env.Ok);
        Assert.True(env.Data.GetProperty("started").GetBoolean());
    }

    [Fact]
    public void DeserializesTelemetryEventAndRejectsGarbage()
    {
        Assert.Null(RpcProtocol.ParseEnvelope("not json"));
        Assert.Null(RpcProtocol.ParseEnvelope(""));

        var line = """{"type":"event","event":"telemetry","data":{"harvest_seconds":1.5,"ingest_seconds":4.2,"total_size_bytes":2097152,"rate_per_min":12.3,"complete":3,"no_match":1,"failed":0,"total":5,"progress":4,"sparkline":[0,1,2],"is_scraping":false,"is_ingesting":true}}""";
        var env = RpcProtocol.ParseEnvelope(line);
        Assert.NotNull(env);
        var tel = RpcProtocol.DeserializeData<TelemetryDto>(env.Data);
        Assert.NotNull(tel);
        Assert.Equal(3, tel.Complete);
        Assert.Equal(2097152, tel.TotalSizeBytes);
        Assert.True(tel.IsIngesting);
        Assert.Equal(3, tel.Sparkline.Count);
    }
}

public class ThemeAndStatsTests
{
    [Theory]
    [InlineData("win2k", "#0A246A")]
    [InlineData("matrix", "#00E676")]
    [InlineData("cyberpunk", "#00F5D4")]
    [InlineData("molten", "#FF5C5C")]
    [InlineData("unknown", "#0A246A")]
    public void ResolvesThemePalette(string name, string expectedAccent)
    {
        var palette = ThemePalette.Get(name);
        Assert.Equal(expectedAccent, palette.Accent);
        Assert.Equal("win2k", ThemePalette.Names[0]);
    }

    [Fact]
    public void FormatsDurationsSizesSpeedsAndRatios()
    {
        Assert.Equal("12.3s", StatsFormatter.FormatDuration(12.34));
        Assert.Equal("2m 5s", StatsFormatter.FormatDuration(125));
        Assert.Equal("1h 1m 5s", StatsFormatter.FormatDuration(3665));
        Assert.Equal("3:07", StatsFormatter.FormatTrackDuration(187));
        Assert.Equal("5.00 MB", StatsFormatter.FormatSize(5 * 1024 * 1024));
        Assert.Equal("2.00 GB", StatsFormatter.FormatSize(2L * 1024 * 1024 * 1024));
        Assert.Equal("512 KB/s", StatsFormatter.FormatSpeed(512 * 1024));
        Assert.Equal("2.00 MB/s", StatsFormatter.FormatSpeed(2 * 1024 * 1024));
        Assert.Equal("1.5M", StatsFormatter.FormatViews(1_500_000));

        var (c, n, f) = StatsFormatter.ComputeRatio(3, 1, 1, 5);
        Assert.Equal(0.6, c, 3);
        Assert.Equal(0.2, n, 3);
        Assert.Equal(0.2, f, 3);
    }
}

public class EngineLocatorTests
{
    [Fact]
    public void ExtractsEmbeddedStreamAndVerifiesSha256()
    {
        var tempDir = Path.Combine(Path.GetTempPath(), $"aether_test_{Guid.NewGuid():N}");
        try
        {
            var payload = Encoding.UTF8.GetBytes("fake-engine-binary-content");
            var hash = Convert.ToHexString(SHA256.HashData(payload)).ToLowerInvariant();

            using var stream1 = new MemoryStream(payload);
            var extracted = EngineLocator.ExtractEmbeddedEngine(stream1, hash, tempDir);
            Assert.True(File.Exists(extracted));
            Assert.True(EngineLocator.VerifyFileHash(extracted, hash));

            // Second call hits cache cleanly
            using var stream2 = new MemoryStream(payload);
            var cached = EngineLocator.ExtractEmbeddedEngine(stream2, hash, tempDir);
            Assert.Equal(extracted, cached);

            // Bad hash fails cleanly
            using var badStream = new MemoryStream(Encoding.UTF8.GetBytes("corrupted"));
            var badHash = new string('a', 64);
            Assert.Throws<InvalidDataException>(() => EngineLocator.ExtractEmbeddedEngine(badStream, badHash, tempDir));
        }
        finally
        {
            if (Directory.Exists(tempDir))
                Directory.Delete(tempDir, recursive: true);
        }
    }

    [Fact]
    public void LocatesDevPythonScriptByWalkingUpward()
    {
        var tempDir = Path.Combine(Path.GetTempPath(), $"aether_dev_{Guid.NewGuid():N}");
        try
        {
            var nested = Path.Combine(tempDir, "gui", "bin", "Release");
            Directory.CreateDirectory(nested);
            File.WriteAllText(Path.Combine(tempDir, "Aether_Audio_Archivist_Pro.py"), "# stub");

            var cmd = EngineLocator.Locate(hostAssembly: typeof(EngineLocatorTests).Assembly, baseDirectory: nested);
            Assert.False(cmd.IsEmbedded);
            Assert.Equal(tempDir, cmd.WorkingDirectory);
            Assert.Contains(Path.Combine(tempDir, "Aether_Audio_Archivist_Pro.py"), cmd.PrefixArgs);
        }
        finally
        {
            if (Directory.Exists(tempDir))
                Directory.Delete(tempDir, recursive: true);
        }
    }
}
