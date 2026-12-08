param(
    [string]$out = (Join-Path (Split-Path $PSScriptRoot -Parent) 'dist'),
    [string]$baseUrl = 'https://pien-cat.github.io',
    [string]$notes = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$ver = (Get-Content (Join-Path $root 'VERSION') -Raw).Trim()
[void][version]$ver
$stage = Join-Path ([IO.Path]::GetTempPath()) "pienify-rel-$PID"
New-Item -ItemType Directory -Force $stage, $out | Out-Null
try {
    foreach ($f in 'pien.cmd', 'bootstrap.ps1', 'pien.py', 'VERSION', 'assets', 'translations', 'catalog') {
        Copy-Item (Join-Path $root $f) $stage -Recurse -Force
    }
    New-Item -ItemType Directory -Force (Join-Path $stage 'pienify') | Out-Null
    Copy-Item (Join-Path $root 'pienify\*.py') (Join-Path $stage 'pienify')
    $zipName = "pienify-$ver.zip"
    $zip = Join-Path $out $zipName
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    $za = [IO.Compression.ZipFile]::Open($zip, 'Create')
    try {
        foreach ($file in Get-ChildItem $stage -Recurse -File) {
            $rel = $file.FullName.Substring($stage.Length).TrimStart('\').Replace('\', '/')
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($za, $file.FullName, $rel, 'Optimal')
        }
    } finally { $za.Dispose() }
    $sha = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
    $m = [ordered]@{ version = $ver; zip = "$($baseUrl.TrimEnd('/'))/$zipName"; sha256 = $sha; notes = $notes }
    $m | ConvertTo-Json | Set-Content (Join-Path $out 'version.json') -Encoding ascii
    Write-Host "Pienify! $ver -> $zip"
    Write-Host "sha256 $sha"
} finally {
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
}
