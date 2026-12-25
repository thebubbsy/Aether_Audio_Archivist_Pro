<#
.SYNOPSIS
    Builds the single standalone Windows executable: dist\release\AetherArchivist.exe
.DESCRIPTION
    1. Compiles the Python core + Textual TUI into dist\AetherEngine.exe via PyInstaller.
    2. Embeds AetherEngine.exe + SHA-256 hash into gui\AetherArchivist.Wpf\Embedded\.
    3. Publishes a self-contained single-file .NET 8 WPF AetherArchivist.exe.
#>
[CmdletBinding()]
param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not $SkipTests) {
    Write-Host "==> Running Python tests..." -ForegroundColor Cyan
    pytest -v

    Write-Host "==> Running .NET Core tests..." -ForegroundColor Cyan
    dotnet test gui/AetherArchivist.Core.Tests/AetherArchivist.Core.Tests.csproj -c Release
}

Write-Host "==> Building AetherEngine.exe via PyInstaller..." -ForegroundColor Cyan
pyinstaller `
    --noconfirm `
    --clean `
    --onefile `
    --console `
    --name "AetherEngine" `
    --collect-all "playwright" `
    --collect-all "textual" `
    --collect-all "rich" `
    --collect-all "yt_dlp" `
    --collect-all "mutagen" `
    --collect-all "PIL" `
    --collect-submodules "aether" `
    "Aether_Audio_Archivist_Pro.py"

if (-not (Test-Path "dist\AetherEngine.exe")) {
    throw "Failed to build dist\AetherEngine.exe"
}

Write-Host "==> Smoke-testing AetherEngine.exe..." -ForegroundColor Cyan
.\dist\AetherEngine.exe --version
.\dist\AetherEngine.exe --help | Out-Null
$rpcOut = '{"id":"1","cmd":"shutdown"}' | .\dist\AetherEngine.exe --rpc
if ($LASTEXITCODE -ne 0 -or ($rpcOut -notmatch '"bye":\s*true')) {
    throw "AetherEngine.exe --rpc smoke test failed: $rpcOut"
}

$EmbedDir = "gui\AetherArchivist.Wpf\Embedded"
New-Item -ItemType Directory -Path $EmbedDir -Force | Out-Null
Copy-Item "dist\AetherEngine.exe" "$EmbedDir\AetherEngine.exe" -Force
$Hash = (Get-FileHash "$EmbedDir\AetherEngine.exe" -Algorithm SHA256).Hash.ToLower()
Set-Content -Path "$EmbedDir\engine.sha256" -Value $Hash -NoNewline
Write-Host "    Embedded SHA-256: $Hash" -ForegroundColor DarkGray

Write-Host "==> Publishing single-file WPF AetherArchivist.exe..." -ForegroundColor Cyan
dotnet publish gui/AetherArchivist.Wpf/AetherArchivist.Wpf.csproj `
    -c Release `
    -r win-x64 `
    --self-contained true `
    -p:PublishSingleFile=true `
    -p:IncludeNativeLibrariesForSelfExtract=true `
    -p:EnableCompressionInSingleFile=true `
    -p:DebugType=none `
    -p:DebugSymbols=false `
    -o dist\release

$Exe = Get-Item "dist\release\AetherArchivist.exe"
$SizeMb = [math]::Round($Exe.Length / 1MB, 1)
Write-Host "==> DONE: $($Exe.FullName) ($SizeMb MB)" -ForegroundColor Green
Write-Host "    Launch GUI: .\dist\release\AetherArchivist.exe"
Write-Host "    Launch TUI: .\dist\release\AetherArchivist.exe --tui"
