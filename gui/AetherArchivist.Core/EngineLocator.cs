using System.Reflection;
using System.Security.Cryptography;
using System.Text;

namespace AetherArchivist.Core;

public sealed record EngineCommand(string FileName, IReadOnlyList<string> PrefixArgs, string? WorkingDirectory, bool IsEmbedded);

public static class EngineLocator
{
    public const string EmbeddedEngineResourceName = "AetherArchivist.Embedded.AetherEngine.exe";
    public const string EmbeddedHashResourceName = "AetherArchivist.Embedded.engine.sha256";

    public static string GetDefaultCacheRoot()
    {
        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrWhiteSpace(localAppData))
            localAppData = Path.GetTempPath();
        return Path.Combine(localAppData, "AetherArchivist", "engine");
    }

    public static EngineCommand Locate(
        Assembly? hostAssembly = null,
        string? baseDirectory = null,
        string? cacheRoot = null)
    {
        var assembly = hostAssembly ?? Assembly.GetEntryAssembly() ?? typeof(EngineLocator).Assembly;
        var startDir = baseDirectory ?? AppContext.BaseDirectory;

        // 1. Embedded AetherEngine.exe inside the single-file host executable
        var engineStream = assembly.GetManifestResourceStream(EmbeddedEngineResourceName);
        if (engineStream is not null)
        {
            using (engineStream)
            {
                string? expectedHash = null;
                using (var hashStream = assembly.GetManifestResourceStream(EmbeddedHashResourceName))
                {
                    if (hashStream is not null)
                    {
                        using var reader = new StreamReader(hashStream, Encoding.UTF8);
                        expectedHash = reader.ReadToEnd().Trim().ToLowerInvariant();
                    }
                }

                var extracted = ExtractEmbeddedEngine(
                    engineStream,
                    expectedHash,
                    cacheRoot ?? GetDefaultCacheRoot());
                return new EngineCommand(extracted, Array.Empty<string>(), null, IsEmbedded: true);
            }
        }

        // 2. Adjacent AetherEngine.exe (unbundled local build)
        var adjacentExe = Path.Combine(startDir, "AetherEngine.exe");
        if (File.Exists(adjacentExe))
            return new EngineCommand(adjacentExe, Array.Empty<string>(), startDir, IsEmbedded: false);

        // 3. Dev mode: walk upward looking for Aether_Audio_Archivist_Pro.py
        var dir = new DirectoryInfo(startDir);
        while (dir is not null)
        {
            var script = Path.Combine(dir.FullName, "Aether_Audio_Archivist_Pro.py");
            if (File.Exists(script))
            {
                var python = ResolvePythonExecutable(dir.FullName);
                return new EngineCommand(python, new[] { script }, dir.FullName, IsEmbedded: false);
            }
            dir = dir.Parent;
        }

        throw new FileNotFoundException(
            "Unable to locate embedded AetherEngine.exe or Aether_Audio_Archivist_Pro.py.");
    }

    public static string ExtractEmbeddedEngine(
        Stream resourceStream,
        string? expectedSha256,
        string cacheRoot)
    {
        Directory.CreateDirectory(cacheRoot);

        // Determine hash folder; if expectedHash not provided, hash into a temp file first
        if (!string.IsNullOrWhiteSpace(expectedSha256) && IsValidHexHash(expectedSha256))
        {
            var shortHash = expectedSha256[..Math.Min(16, expectedSha256.Length)];
            var versionDir = Path.Combine(cacheRoot, shortHash);
            var targetPath = Path.Combine(versionDir, "AetherEngine.exe");

            if (File.Exists(targetPath) && VerifyFileHash(targetPath, expectedSha256))
                return targetPath;

            Directory.CreateDirectory(versionDir);
            var tempPath = Path.Combine(versionDir, $"AetherEngine.{Guid.NewGuid():N}.tmp");
            try
            {
                using (var fs = new FileStream(tempPath, FileMode.Create, FileAccess.Write, FileShare.None))
                {
                    resourceStream.CopyTo(fs);
                }

                if (!VerifyFileHash(tempPath, expectedSha256))
                    throw new InvalidDataException("Embedded AetherEngine.exe failed SHA-256 verification.");

                File.Move(tempPath, targetPath, overwrite: true);
                return targetPath;
            }
            catch
            {
                TryDelete(tempPath);
                throw;
            }
        }
        else
        {
            var tempPath = Path.Combine(cacheRoot, $"AetherEngine.{Guid.NewGuid():N}.tmp");
            try
            {
                string computedHash;
                using (var fs = new FileStream(tempPath, FileMode.Create, FileAccess.Write, FileShare.None))
                using (var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA256))
                {
                    var buffer = new byte[81920];
                    int read;
                    while ((read = resourceStream.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        fs.Write(buffer, 0, read);
                        sha.AppendData(buffer, 0, read);
                    }
                    computedHash = Convert.ToHexString(sha.GetHashAndReset()).ToLowerInvariant();
                }

                var versionDir = Path.Combine(cacheRoot, computedHash[..16]);
                Directory.CreateDirectory(versionDir);
                var targetPath = Path.Combine(versionDir, "AetherEngine.exe");
                if (File.Exists(targetPath) && VerifyFileHash(targetPath, computedHash))
                {
                    TryDelete(tempPath);
                    return targetPath;
                }
                File.Move(tempPath, targetPath, overwrite: true);
                return targetPath;
            }
            catch
            {
                TryDelete(tempPath);
                throw;
            }
        }
    }

    public static bool VerifyFileHash(string filePath, string expectedSha256)
    {
        using var fs = File.OpenRead(filePath);
        var actual = Convert.ToHexString(SHA256.HashData(fs)).ToLowerInvariant();
        return string.Equals(actual, expectedSha256.Trim().ToLowerInvariant(), StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsValidHexHash(string value) =>
        value.Length == 64 && value.All(Uri.IsHexDigit);

    private static void TryDelete(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); } catch { }
    }

    private static string ResolvePythonExecutable(string repoRoot)
    {
        var winVenv = Path.Combine(repoRoot, ".venv", "Scripts", "python.exe");
        if (File.Exists(winVenv)) return winVenv;
        var nixVenv = Path.Combine(repoRoot, ".venv", "bin", "python");
        if (File.Exists(nixVenv)) return nixVenv;
        return OperatingSystem.IsWindows() ? "python" : "python3";
    }
}
