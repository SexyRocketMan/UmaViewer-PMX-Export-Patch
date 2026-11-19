<#
.SYNOPSIS
    Capture the game's own view of a character for the engine-vs-Blender outline comparison.

.DESCRIPTION
    Reads `Tools/outline_views.json` - the camera spec the Blender side reads too - and renders each view twice,
    from the viewer, at the game's own shading:

      * `<name>_game.png`            - as the game draws it, outline included;
      * `<name>_game_nooutline.png`  - the same draw with `_OutlineWidth` set to 0 on every material that has it.

    The pair is how this side isolates its outline: the difference between the two images is the Outline pass and
    nothing else, which is the same estimator `Tools/render_outline_views.py` uses on the Blender side (`none` versus
    a shell), so neither renderer defines "the outline" in a way the other cannot match. `_OutlineWidth` is the
    per-material half of the width - the pmx's edge weight - and `--shot-float` reaches it without touching a shader.

    Every run is a full editor batch run, so this is slow (a minute a view) and it needs the project to itself: a
    Unity editor holding the project makes the batch run die on the lock, which is reported rather than waited on.

.EXAMPLE
    ./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out C:\tmp\outline_compare\game
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][int]$Char,
    [string]$Costume = "00",
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Specs = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
if (-not $Specs) { $Specs = Join-Path $PSScriptRoot "outline_views.json" }
$spec = Get-Content -Path $Specs -Raw | ConvertFrom-Json
$headless = Join-Path $PSScriptRoot "headless_export.ps1"
New-Item -ItemType Directory -Force -Path $Out | Out-Null

if (Get-CimInstance Win32_Process -Filter "Name = 'Unity.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$PSScriptRoot*" }) {
    throw "A Unity editor has this project open. Close it - a batch run dies on the project lock."
}

$resolution = if ($spec.resolution) { [int]$spec.resolution } else { 1080 }
$results = @()
foreach ($view in $spec.views) {
    $resolution = if ($view.resolution) { [int]$view.resolution } else { $resolution }
    foreach ($pass in @(@{ suffix = "game"; outline = $true }, @{ suffix = "game_nooutline"; outline = $false })) {
        $path = Join-Path $Out ("{0}_{1}.png" -f $view.name, $pass.suffix)
        if ((Test-Path $path) -and -not $Force) {
            Write-Host "  skip $($view.name) $($pass.suffix) (already there)" -ForegroundColor DarkGray
            $results += [pscustomobject]@{ View = $view.name; Pass = $pass.suffix; Path = $path; Skipped = $true }
            continue
        }
        $arguments = @{
            Char = $Char; Costume = $Costume; Screenshot = $path
            ShotView = $view.view; ShotWidth = $resolution; ShotHeight = $resolution
            ShotYaw = [double]$view.yaw; ShotDistance = [double]$view.distance
            ShotElevation = [double]$view.elevation; ShotTransparent = $true; ShotOnly = $true
        }
        # the game's own global width is what the Outline pass multiplies everything else by, so zeroing it is the
        # whole pass switched off - where `_OutlineWidth` is per material and only reaches the slots that have it
        # (measured: 6 of them), which would isolate part of the outline and call it the outline
        if (-not $pass.outline) { $arguments.ShotGlobal = "_GlobalOutlineWidth=0" }
        Write-Host "== $($view.name) / $($pass.suffix): yaw $($view.yaw), elevation $($view.elevation), distance $($view.distance) x height" -ForegroundColor Cyan
        & $headless @arguments 2>&1 |
            Select-String -Pattern 'camera:|screenshot view|wrote|FAILED|ShotFloat|ShotGlobal|ignoring|Exception' |
            ForEach-Object { "   " + $_.Line.Trim() }
        $results += [pscustomobject]@{
            View = $view.name; Pass = $pass.suffix; Path = $path; Skipped = $false
            Written = (Test-Path $path)
        }
    }
}

Write-Host ""
$results | ForEach-Object {
    "{0,-14} {1,-16} {2}" -f $_.View, $_.Pass, $(if ($_.Written) { "ok   $($_.Path)" } elseif ($_.Skipped) { "kept $($_.Path)" } else { "MISSING" })
}
$missing = @($results | Where-Object { -not $_.Written -and -not $_.Skipped })
if ($missing.Count) { Write-Output "RESULT FAIL"; exit 1 }
Write-Output "RESULT PASS"
