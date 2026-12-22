[CmdletBinding()]
param(
    [string] $InputRoot,
    [ValidateRange(1024, 65535)] [int] $Port = 8796,
    [switch] $PrepareThumbnails,
    [switch] $CheckOnly
)
$ErrorActionPreference = 'Stop'
if ($Port -eq 8786) { throw 'Port 8786 is reserved for the original workspace.' }
$oldInput = $env:FLOODEVIDENCE_INPUT_ROOT
if ($InputRoot) {
    $env:FLOODEVIDENCE_INPUT_ROOT = (Resolve-Path -LiteralPath $InputRoot).Path
}
Push-Location -LiteralPath $PSScriptRoot
try {
    python -B code/release_preflight.py
    if ($LASTEXITCODE -ne 0) { throw 'Preflight failed.' }
    if ($PrepareThumbnails) {
        python -B code/prepare_thumbnails.py
        if ($LASTEXITCODE -ne 0) { throw 'Thumbnail verification failed.' }
    }
    if ($CheckOnly) { return }
    if (-not (Test-Path -LiteralPath 'thumbnail_cache/INDEX.json' -PathType Leaf)) {
        throw 'Build the verified thumbnail cache with -PrepareThumbnails.'
    }
    python -B code/recovery_server.py --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'Local server failed.' }
} finally {
    Pop-Location
    $env:FLOODEVIDENCE_INPUT_ROOT = $oldInput
}

