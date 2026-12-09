param(
    [string]$notes = '',
    [string]$repo = 'pien-cat/pienificator',
    [string]$pages = (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) 'pien-cat.github.io')
)
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
function git2 { & git @args; if ($LASTEXITCODE) { throw "git $($args -join ' ') failed" } }
$ver = (Get-Content (Join-Path $root 'VERSION') -Raw -ErrorAction Stop).Trim()
[void][version]$ver
$tag = "v$ver"
if (-not $notes) { $notes = "Pienify! $ver" }
if (git -C $root status --porcelain) { throw 'pienificator has uncommitted changes' }
git2 -C $root fetch -q origin
$head = (git -C $root rev-parse HEAD).Trim()
if ($head -ne (git -C $root rev-parse origin/main).Trim()) { throw 'push main first: HEAD is not origin/main' }
if (git -C $pages status --porcelain) { throw "$pages has uncommitted changes" }
& gh release view $tag --repo $repo 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { throw "release $tag already exists" }
& (Join-Path $PSScriptRoot 'release.ps1') -baseUrl "https://github.com/$repo/releases/download/$tag" -notes $notes
$zip = Join-Path $root "dist\pienify-$ver.zip"
if (-not (Test-Path $zip)) { throw "$zip was not built" }
& gh release create $tag $zip --repo $repo --target $head --title "Pienify! $ver" --notes $notes
if ($LASTEXITCODE) { throw 'gh release create failed' }
$url = "https://github.com/$repo/releases/download/$tag/pienify-$ver.zip"
$ok = $false
for ($i = 0; $i -lt 24 -and -not $ok; $i++) {
    try { Invoke-WebRequest $url -Method Head -UseBasicParsing -ErrorAction Stop | Out-Null; $ok = $true } catch { Start-Sleep 5 }
}
if (-not $ok) { throw "$url is not downloadable yet, version.json left untouched" }
Copy-Item (Join-Path $root 'dist\version.json') (Join-Path $pages 'version.json') -Force -ErrorAction Stop
git2 -C $pages add version.json
git2 -C $pages commit -q -m "Pienify! $ver"
git2 -C $pages push -q origin main
Write-Host "published ${tag}: $url"
