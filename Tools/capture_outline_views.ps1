<#
.SYNOPSIS
    Capture the game's own view of a character for the engine-vs-Blender outline comparison.

.DESCRIPTION
    Reads `Tools/outline_views.json` - the camera spec the Blender side reads too - and renders each view twice,
    from the viewer, at the game's own shading:

      * `<name>_game.png`            - as the game draws it, outline included;
      * `<name>_game_nooutline.png`  - the same draw with the whole Outline pass switched off.

    The pair is how this side isolates its outline: the difference between the two images is the Outline pass and
    nothing else, which is the same estimator `Tools/render_outline_views.py` uses on the Blender side (`none` versus
    a shell), so neither renderer defines "the outline" in a way the other cannot match. The pass is switched off by
    zeroing the game's own **`_GlobalOutlineWidth`** through `--shot-global`, because that is the number the Outline
    pass multiplies everything else by. (The first attempt used `--shot-float _OutlineWidth=0`, which is *per
    material* and reached 6 slots - it would have isolated part of the outline and called it the outline.)

    A view may carry a `camera` block instead of yaw/distance/elevation: nine numbers that state the camera in the
    character's own frame, which is what `Tools/probe_outline_cameras.py` writes out of an inspection `.blend` and
    what the Blender side reads from the same spec. That is the form both renderers can be held to exactly.

    Every run is a full editor batch run, so this is slow (a minute a view) and it needs the project to itself: a
    Unity editor holding the project makes the batch run die on the lock, which is reported rather than waited on.

.EXAMPLE
    ./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out C:\tmp\outline_compare\game

.EXAMPLE
    # the four cameras out of the user's inspection file, stated in character space
    ./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out C:\tmp\outline_compare\game `
        -Specs Tools\outline_views_cameras.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][int]$Char,
    [string]$Costume = "00",
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Specs = "",
    # Freeze the model at this normalised time before every shot. A comparison shot wants this: the unit a stated
    # camera is scaled by is the character's *skeleton*, so an unpinned idle pose moves the skeleton box, the camera
    # and the picture together - measured, two runs of the same build put the same stated camera at 0.637 and 0.380 of
    # the frame. -1 leaves the run unpinned, which is what the formula-framing views have always done.
    [double]$PinPose = -1,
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
    # the two passes the Blender side renders through its compositor, produced here as the same two pictures: the
    # beauty pass (the character as the game draws it, on white) and the line pass (the Outline pass alone, black on
    # white). The line pass is composed from `_beauty` and `_noline`, because the viewer has no AOV to read it from.
    $beautyPath = Join-Path $Out ("{0}_beauty.png" -f $view.name)
    $nolinePath = Join-Path $Out ("{0}_noline.png" -f $view.name)
    $outlinePath = Join-Path $Out ("{0}_outline.png" -f $view.name)
    foreach ($pass in @(
            @{ suffix = "beauty"; outline = $true; path = $beautyPath },
            @{ suffix = "noline"; outline = $false; path = $nolinePath })) {
        if ((Test-Path $pass.path) -and -not $Force) {
            Write-Host "  skip $($view.name) $($pass.suffix) (already there)" -ForegroundColor DarkGray
            $results += [pscustomobject]@{ View = $view.name; Pass = $pass.suffix; Path = $pass.path; Skipped = $true }
            continue
        }
        $arguments = @{
            Char = $Char; Costume = $Costume; Screenshot = $pass.path
            ShotWidth = $resolution; ShotHeight = $resolution
            ShotOnly = $true
            # opaque on white, because the Blender side's composited passes are opaque on white: an alpha render and
            # an opacity render are not the same picture to compare
            ShotBackground = "white"
        }
        # a camera-stated spec carries no `view` (the preset it frames is not what is being asked for), so the
        # parameter keeps its own default rather than being handed a null
        if ($view.view) { $arguments.ShotView = $view.view }
        if ($PinPose -ge 0) { $arguments.PinPose = $PinPose }
        if ($view.camera) {
            # the camera is stated in character space, so yaw/distance/elevation do not apply: formatting the numbers
            # under the invariant culture matters, because a comma decimal separator would make the viewer's parser
            # read "0,42" as two components and quietly frame something else
            $numbers = @($view.camera.position) + @($view.camera.forward) + @($view.camera.up)
            $statement = (($numbers | Where-Object { $null -ne $_ } | ForEach-Object {
                ([double]$_).ToString("0.#########", [System.Globalization.CultureInfo]::InvariantCulture)
            }) -join ",")
            $arguments.ShotCamera = $statement
        }
        else {
            $arguments.ShotYaw = [double]$view.yaw
            $arguments.ShotDistance = [double]$view.distance
            $arguments.ShotElevation = [double]$view.elevation
        }
        # the game's own global width is what the Outline pass multiplies everything else by, so zeroing it is the
        # whole pass switched off - where `_OutlineWidth` is per material and only reaches the slots that have it
        # (measured: 6 of them), which would isolate part of the outline and call it the outline
        if (-not $pass.outline) { $arguments.ShotGlobal = "_GlobalOutlineWidth=0" }
        $framing = if ($view.camera) { "stated camera $statement" }
                   else { "yaw $($view.yaw), elevation $($view.elevation), distance $($view.distance) x height" }
        Write-Host "== $($view.name) / $($pass.suffix): $framing" -ForegroundColor Cyan
        & $headless @arguments 2>&1 |
            Select-String -Pattern 'camera:|stated in character space|cannot read|screenshot view|wrote|FAILED|ShotFloat|ShotGlobal|ignoring|Exception' |
            ForEach-Object { "   " + $_.Line.Trim() }
        $results += [pscustomobject]@{
            View = $view.name; Pass = $pass.suffix; Path = $pass.path; Skipped = $false
            Written = (Test-Path $pass.path)
        }
    }
    # the line pass, from the two draws above: black where the Outline pass changed the frame, white elsewhere. The
    # Blender side reads this image straight out of its compositor's `outline` AOV, so the comparison is two pictures
    # of the same pass rather than two different estimators of it.
    if ((Test-Path $beautyPath) -and (Test-Path $nolinePath)) {
        & python (Join-Path $PSScriptRoot "compose_outline_pass.py") --beauty $beautyPath --noline $nolinePath --out $outlinePath 2>&1 |
            Select-String -Pattern 'OUTLINE|STOP' | ForEach-Object { "   " + $_.Line.Trim() }
        $results += [pscustomobject]@{
            View = $view.name; Pass = "outline"; Path = $outlinePath; Skipped = $false
            Written = (Test-Path $outlinePath)
        }
    }
    else {
        $results += [pscustomobject]@{ View = $view.name; Pass = "outline"; Path = $outlinePath; Skipped = $false; Written = $false }
    }
}

Write-Host ""
$results | ForEach-Object {
    "{0,-14} {1,-16} {2}" -f $_.View, $_.Pass, $(if ($_.Written) { "ok   $($_.Path)" } elseif ($_.Skipped) { "kept $($_.Path)" } else { "MISSING" })
}
$missing = @($results | Where-Object { -not $_.Written -and -not $_.Skipped })
if ($missing.Count) { Write-Output "RESULT FAIL"; exit 1 }
Write-Output "RESULT PASS"
