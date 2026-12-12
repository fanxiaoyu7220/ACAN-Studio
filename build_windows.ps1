#Requires -Version 5.1
$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot
$Version = (Get-Content -Path "VERSION" -Raw).Trim()
$AppName = "LumaBox"
$ToolsDir = Join-Path $PSScriptRoot ".win-build-tools"
New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null

Write-Host "=== Building $AppName v$Version for Windows x64 ===" -ForegroundColor Cyan

# 1. Ensure embedded tools (yt-dlp.exe, ffmpeg.exe, ffprobe.exe, deno.exe)
$YtdlpExe = Join-Path $ToolsDir "yt-dlp.exe"
$FfmpegExe = Join-Path $ToolsDir "ffmpeg.exe"
$FfprobeExe = Join-Path $ToolsDir "ffprobe.exe"
$DenoExe = Join-Path $ToolsDir "deno.exe"

if (-not (Test-Path $YtdlpExe)) {
    Write-Host "Downloading standalone yt-dlp.exe..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile $YtdlpExe
}

if (-not (Test-Path $FfmpegExe) -or -not (Test-Path $FfprobeExe)) {
    Write-Host "Downloading portable FFmpeg (essentials)..." -ForegroundColor Yellow
    $FfmpegZip = Join-Path $ToolsDir "ffmpeg.zip"
    Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $FfmpegZip
    $ExtractDir = Join-Path $ToolsDir "ffmpeg-extract"
    if (Test-Path $ExtractDir) { Remove-Item -Recurse -Force $ExtractDir }
    Expand-Archive -Path $FfmpegZip -DestinationPath $ExtractDir -Force
    $BinDir = (Get-ChildItem -Path $ExtractDir -Directory | Select-Object -First 1).FullName
    Copy-Item (Join-Path $BinDir "bin\ffmpeg.exe") $FfmpegExe -Force
    Copy-Item (Join-Path $BinDir "bin\ffprobe.exe") $FfprobeExe -Force
    Remove-Item -Recurse -Force $ExtractDir, $FfmpegZip
}

if (-not (Test-Path $DenoExe)) {
    Write-Host "Downloading portable Deno runtime..." -ForegroundColor Yellow
    $DenoZip = Join-Path $ToolsDir "deno.zip"
    Invoke-WebRequest -Uri "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip" -OutFile $DenoZip
    Expand-Archive -Path $DenoZip -DestinationPath $ToolsDir -Force
    Remove-Item -Force $DenoZip
}

# 2. Run PyInstaller
Write-Host "Running PyInstaller..." -ForegroundColor Yellow
$PyInstallerArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--onedir",
    "--name", $AppName,
    "--icon", (Join-Path $PSScriptRoot "icon.ico"),
    "--collect-all", "customtkinter",
    "--collect-all", "webview",
    "--collect-all", "faster_whisper",
    "--collect-all", "ctranslate2",
    "--collect-all", "tokenizers",
    "--collect-all", "onnxruntime",
    "--collect-data", "certifi",
    "--exclude-module", "torch",
    "--exclude-module", "torchvision",
    "--exclude-module", "torchaudio",
    "--exclude-module", "whisper",
    "--exclude-module", "numba",
    "--exclude-module", "llvmlite",
    "--add-data", "$PSScriptRoot\acan_studio\desktop_ui;acan_studio\desktop_ui",
    "--add-data", "$PSScriptRoot\THIRD_PARTY_NOTICES.md;.",
    "--add-binary", "$YtdlpExe;tools",
    "--add-binary", "$FfmpegExe;tools",
    "--add-binary", "$FfprobeExe;tools",
    "--add-binary", "$DenoExe;tools",
    "main.py"
)
python @PyInstallerArgs

# 3. Create Portable ZIP
$DistAppDir = Join-Path $PSScriptRoot "dist\$AppName"
$ZipPath = Join-Path $PSScriptRoot "dist\${AppName}-${Version}-win-x64-portable.zip"
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Write-Host "Packaging portable ZIP: $ZipPath" -ForegroundColor Yellow
Compress-Archive -Path $DistAppDir -DestinationPath $ZipPath -Force

# 4. Build Windows Setup Installer if Inno Setup (ISCC.exe) is available
$IsccPath = $null
$IsccCmd = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($IsccCmd) {
    $IsccPath = $IsccCmd.Source
} else {
    $DefaultIscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if (Test-Path $DefaultIscc) { $IsccPath = $DefaultIscc }
}
if ($IsccPath) {
    Write-Host "Building Windows Setup Installer with Inno Setup: $IsccPath" -ForegroundColor Yellow
    & $IsccPath "/DMyAppVersion=$Version" (Join-Path $PSScriptRoot "packaging\lumabox_windows.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup failed with exit code $LASTEXITCODE"
    }
} else {
    Write-Host "Inno Setup not found; skipped Setup.exe (portable ZIP is ready)." -ForegroundColor DarkYellow
}

Write-Host "=== Windows build complete ===" -ForegroundColor Green
Get-ChildItem (Join-Path $PSScriptRoot "dist")
