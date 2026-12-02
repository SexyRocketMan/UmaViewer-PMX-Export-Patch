<#
.SYNOPSIS
    The editor's own switch for `Config.PmxOutlineNormals` writes the flag the exporter reads.

.DESCRIPTION
    `Assets/Editor/UmaPmxExportMenu.cs` adds "Tools > Uma PMX Export > Outline normals in a fourth UV", so the
    opt-in that used to be reachable only from the command line is reachable from a normal editor session. The
    cheap way for that to be useless is for the menu item to write a different flag, or for nothing to write the
    file at all - both look like nothing happening, which is this repository's most expensive kind of defect.

    Four checks, each able to fail:

    1. **the menu item exists and is a toggle** - one `[MenuItem]` that flips, one validate that reports the state
       through `Menu.SetChecked`, both under a `Tools/` path;
    2. **the exporter still reads the flag** - `ExtraUvNumber` derives from `Config.PmxOutlineNormals`, which is
       what makes the switch mean anything;
    3. **on, and the file says so** - a real batch-mode `-executeMethod` runs the setter, and `Config.json` has to
       come back with `"PmxOutlineNormals": true`;
    4. **off, and the file says so again** - the same the other way, which is also the proof that the flag is
       reversible: the config the *next* run reads is the one this gate just wrote.

    `-SelfTest` runs checks 1 and 2 against doctored copies of the two sources and requires every check to go red,
    which is what keeps them from being comments. It needs no Unity, so it is safe to run while an editor is open.

.EXAMPLE
    ./Tools/verify_outline_normals_menu.ps1
    ./Tools/verify_outline_normals_menu.ps1 -SelfTest
#>
[CmdletBinding()]
param(
    [string]$Project = (Split-Path -Parent $PSScriptRoot),
    [string]$Out = "",
    [switch]$SelfTest,
    [switch]$SkipUnity
)

$ErrorActionPreference = "Stop"

$MenuSource = Join-Path $Project "Assets/Editor/UmaPmxExportMenu.cs"
$ExporterSource = Join-Path $Project "Assets/Scripts/Exporters/ModelExporter.cs"
$ConfigJson = Join-Path $Project "Config.json"

$checks = New-Object System.Collections.Generic.List[object]

function Add-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail)
    $checks.Add([pscustomobject]@{ Name = $Name; Ok = $Ok; Detail = $Detail })
    $mark = if ($Ok) { "PASS" } else { "FAIL" }
    $colour = if ($Ok) { "Green" } else { "Red" }
    Write-Host ("  [{0}] {1}" -f $mark, $Name) -ForegroundColor $colour
    Write-Host ("         {0}" -f $Detail) -ForegroundColor DarkGray
}

function Find-UnityExe {
    param([string]$ProjectPath)
    $versionFile = Join-Path $ProjectPath "ProjectSettings/ProjectVersion.txt"
    $version = $null
    if (Test-Path $versionFile) {
        $match = Select-String -Path $versionFile -Pattern 'm_EditorVersion:\s*(\S+)' | Select-Object -First 1
        if ($match) { $version = $match.Matches[0].Groups[1].Value }
    }
    $candidates = @()
    if ($version) { $candidates += "C:\Program Files\Unity\Hub\Editor\$version\Editor\Unity.exe" }
    $candidates += (Get-ChildItem "C:\Program Files\Unity\Hub\Editor" -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "Editor\Unity.exe" })
    foreach ($candidate in $candidates) { if (Test-Path $candidate) { return $candidate } }
    return $null
}

function Get-ProjectUnityProcesses {
    param([string]$ProjectPath)
    Get-CimInstance Win32_Process -Filter "Name = 'Unity.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$ProjectPath*" }
}

# --- checks 1 and 2: the wiring, as text ---------------------------------------------------------------
#
# Written as functions over strings so `-SelfTest` can hand them the pre-fix source and watch them fail.

function Test-MenuSource {
    param([string]$Text)
    $problems = New-Object System.Collections.Generic.List[string]
    # the path is a `const string`, so the check is that the constant says Tools/ and that the attribute uses it -
    # the same shape the editor's other menu items have (`UmaTearWatch`'s `MenuPath`)
    $path = [regex]::Match($Text, 'const\s+string\s+MenuPath\s*=\s*"(?<path>[^"]+)"')
    if (-not $path.Success) { $problems.Add("no const string MenuPath") }
    elseif (-not $path.Groups['path'].Value.StartsWith("Tools/")) {
        $problems.Add("MenuPath is '$($path.Groups['path'].Value)', not under Tools/")
    }
    if ($Text -notmatch '\[MenuItem\(MenuPath\)\]') { $problems.Add("no [MenuItem(MenuPath)]") }
    if ($Text -notmatch '\[MenuItem\(MenuPath,\s*true\)\]') { $problems.Add("no validate function, so the state cannot be shown") }
    if ($Text -notmatch 'Menu\.SetChecked\(') { $problems.Add("the validate function never calls Menu.SetChecked") }
    if ($Text -notmatch 'PmxOutlineNormals\s*=\s*on') { $problems.Add("the setter never assigns PmxOutlineNormals") }
    if ($Text -notmatch 'UpdateConfig\(') { $problems.Add("the setter never persists the config") }
    if ($Text -notmatch 'Config\.configPath') { $problems.Add("nothing reports where the flag was stored") }
    return $problems
}

function Test-ExporterSource {
    param([string]$Text)
    $problems = New-Object System.Collections.Generic.List[string]
    if ($Text -notmatch 'ExtraUvNumber\s*=\s*\(Config\.Instance[^;]*PmxOutlineNormals[^;]*\)\s*\?\s*4\s*:\s*3') {
        $problems.Add("ExtraUvNumber no longer derives from Config.PmxOutlineNormals")
    }
    if ($Text -notmatch 'outline_normals=') { $problems.Add("the export no longer records the flag in its comment") }
    return $problems
}

# The second item in the same menu, for `Config.PmxDropDuplicateSubmeshes`: the same three things have to hold, or
# the switch is a menu entry that writes a flag nothing reads.
function Test-DropMenuSource {
    param([string]$Text)
    $problems = New-Object System.Collections.Generic.List[string]
    $path = [regex]::Match($Text, 'const\s+string\s+DropPath\s*=\s*"(?<path>[^"]+)"')
    if (-not $path.Success) { $problems.Add("no const string DropPath") }
    elseif (-not $path.Groups['path'].Value.StartsWith("Tools/")) {
        $problems.Add("DropPath is '$($path.Groups['path'].Value)', not under Tools/")
    }
    if ($Text -notmatch '\[MenuItem\(DropPath\)\]') { $problems.Add("no [MenuItem(DropPath)]") }
    if ($Text -notmatch '\[MenuItem\(DropPath,\s*true\)\]') { $problems.Add("no validate function, so the state cannot be shown") }
    if ($Text -notmatch 'Menu\.SetChecked\(DropPath,') { $problems.Add("the validate function never calls Menu.SetChecked") }
    if ($Text -notmatch 'PmxDropDuplicateSubmeshes\s*=\s*on') { $problems.Add("the setter never assigns PmxDropDuplicateSubmeshes") }
    if ($Text -notmatch 'UpdateConfig\(') { $problems.Add("the setter never persists the config") }
    return $problems
}

# The trim itself: the exporter has to ask the config, and one predicate has to answer for both passes.
function Test-DropExporterSource {
    param([string]$Text)
    $problems = New-Object System.Collections.Generic.List[string]
    if ($Text -notmatch 'Config\.Instance\.PmxDropDuplicateSubmeshes') {
        $problems.Add("nothing reads Config.PmxDropDuplicateSubmeshes at export time")
    }
    if ($Text -notmatch 'PlanSubmeshes\(') { $problems.Add("no PlanSubmeshes: the submeshes are not planned anywhere") }
    # the declaration takes `Mesh mesh`; a call site passes a variable, so the capitalisation separates them
    $calls = ([regex]::Matches($Text, 'PlanSubmeshes\(mesh,')).Count
    if ($calls -lt 3) { $problems.Add("PlanSubmeshes is called $calls time(s); the part list and both triangle paths each need it") }
    return $problems
}

Write-Host "Unity outline-normals switch" -ForegroundColor Cyan
Write-Host "  menu   : $MenuSource"
Write-Host "  export : $ExporterSource"
Write-Host ""

if (-not (Test-Path $MenuSource)) { throw "missing $MenuSource" }
if (-not (Test-Path $ExporterSource)) { throw "missing $ExporterSource" }

$menuText = Get-Content $MenuSource -Raw
$exporterText = Get-Content $ExporterSource -Raw

$problems = Test-MenuSource -Text $menuText
Add-Check "the menu item exists and is a working toggle" ($problems.Count -eq 0) `
    ($(if ($problems.Count) { $problems -join "; " } else { "MenuPath is '$([regex]::Match($menuText, 'const\s+string\s+MenuPath\s*=\s*"(?<path>[^"]+)"').Groups['path'].Value)', with a validate that calls Menu.SetChecked and a setter that assigns the flag and persists the config" }))

$problems = Test-ExporterSource -Text $exporterText
Add-Check "the exporter still derives the fourth UV from the flag" ($problems.Count -eq 0) `
    ($(if ($problems.Count) { $problems -join "; " } else { "ExtraUvNumber = Config.PmxOutlineNormals ? 4 : 3, and the comment records outline_normals=" }))

$problems = Test-DropMenuSource -Text $menuText
Add-Check "the duplicate-trim menu item exists and is a working toggle" ($problems.Count -eq 0) `
    ($(if ($problems.Count) { $problems -join "; " } else { "DropPath is '$([regex]::Match($menuText, 'const\s+string\s+DropPath\s*=\s*"(?<path>[^"]+)"').Groups['path'].Value)', with a validate that calls Menu.SetChecked and a setter that assigns the flag and persists the config" }))

$problems = Test-DropExporterSource -Text $exporterText
Add-Check "the exporter asks one predicate about the trim, in all three places" ($problems.Count -eq 0) `
    ($(if ($problems.Count) { $problems -join "; " } else { ("PlanSubmeshes is called {0} times: the part list and both triangle paths, off Config.PmxDropDuplicateSubmeshes" -f ([regex]::Matches($exporterText, 'PlanSubmeshes\(mesh,')).Count) }))

if ($SelfTest) {
    # The checks above must go red on the sources they were written to catch: the menu as it did not exist
    # before (a bare comment), an exporter that hard-codes three spare UVs, and a trim that is planned in one
    # place only - the shape of the defect the trim is, since a part list and a triangle list that disagree
    # write every part after the divergence onto the wrong triangles.
    Write-Host ""
    Write-Host "Self test: feeding the checks sources that must fail" -ForegroundColor Cyan
    $brokenMenu = "// nothing here yet`npublic static class UmaPmxExportMenu { }`n"
    $brokenExporter = $exporterText -replace 'ExtraUvNumber\s*=\s*\(Config\.Instance[^;]*PmxOutlineNormals[^;]*\)\s*\?\s*4\s*:\s*3', 'ExtraUvNumber = 3'
    $noDropItem = $menuText -replace '\[MenuItem\(DropPath\)\]', ''
    $onePass = $exporterText -replace 'WriteSubmeshIndices\(triangleList, PlanSubmeshes\(mesh, renderer\.sharedMaterials\), vertexOffset\);', 'triangleList.Add(0);'
    $redMenu = Test-MenuSource -Text $brokenMenu
    $redExporter = Test-ExporterSource -Text $brokenExporter
    Add-Check "the menu check fails without a menu item" ($redMenu.Count -gt 0) ("a class with no [MenuItem] gives " + ($redMenu -join "; "))
    Add-Check "the exporter check fails when the flag is ignored" ($redExporter.Count -gt 0) ("ExtraUvNumber = 3 gives " + ($redExporter -join "; "))
    $redDropMenu = Test-DropMenuSource -Text $noDropItem
    Add-Check "the trim's menu check fails without its [MenuItem]" ($redDropMenu.Count -gt 0) ("the item removed gives " + ($redDropMenu -join "; "))
    $redDropExporter = Test-DropExporterSource -Text $onePass
    Add-Check "the trim's exporter check fails when one pass stops planning" ($redDropExporter.Count -gt 0) ("a triangle path without PlanSubmeshes gives " + ($redDropExporter -join "; "))
    Write-Host ""
    $failed = @($checks | Where-Object { -not $_.Ok })
    Write-Host ("Self test: {0} of {1} checks pass" -f ($checks.Count - $failed.Count), $checks.Count) `
        -ForegroundColor $(if ($failed.Count) { "Red" } else { "Green" })
    if ($failed.Count) { Write-Output "RESULT FAIL"; exit 1 }
    Write-Output "RESULT PASS"
    exit 0
}

# --- checks 3 and 4: the flag, through a real editor ----------------------------------------------------

if ($SkipUnity) {
    Add-Check "skipped the editor round trip" $true "-SkipUnity was passed, so checks 3 and 4 did not run"
} else {
    $unity = Find-UnityExe -ProjectPath $Project
    if (-not $unity) { throw "Could not find Unity.exe; pass -SkipUnity to run the text checks only" }
    if (Get-ProjectUnityProcesses -ProjectPath $Project) {
        throw "The editor already has this project open, and a second instance dies on the project lock. Close it or pass -SkipUnity."
    }
    $log = if ($Out) { $Out } else { Join-Path $env:TEMP ("uma_outline_menu_{0}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss')) }
    $original = if (Test-Path $ConfigJson) { Get-Content $ConfigJson -Raw } else { $null }

    function Invoke-Method {
        param([string]$Method)
        Remove-Item $log -Force -ErrorAction SilentlyContinue
        & $unity -batchmode -nographics -quit -projectPath $Project -executeMethod $Method -logFile $log |
            Out-Null
        $deadline = (Get-Date).AddSeconds(180)
        while ((Get-Date) -lt $deadline) {
            if ((Test-Path $log) -and (Select-String -Path $log -Pattern '\[pmxexport\]' -Quiet)) { break }
            Start-Sleep -Milliseconds 500
        }
        $line = Select-String -Path $log -Pattern '\[pmxexport\].*' -ErrorAction SilentlyContinue | Select-Object -Last 1
        return $(if ($line) { $line.Line.Trim() } else { $null })
    }

    function Get-StoredFlag {
        param([string]$Name = "PmxOutlineNormals")
        if (-not (Test-Path $ConfigJson)) { return $null }
        $match = Select-String -Path $ConfigJson -Pattern ('"{0}":\s*(true|false)' -f $Name) | Select-Object -First 1
        if (-not $match) { return $null }
        return $match.Matches[0].Groups[1].Value -eq 'true'
    }

    try {
        $said = Invoke-Method -Method "UmaPmxExportMenu.SetOutlineNormalsOn"
        $stored = Get-StoredFlag
        Add-Check "turning it on writes the flag the exporter reads" ($stored -eq $true) `
            ("Config.json PmxOutlineNormals = {0}; the editor said: {1}" -f $stored, $said)

        $said = Invoke-Method -Method "UmaPmxExportMenu.SetOutlineNormalsOff"
        $stored = Get-StoredFlag
        Add-Check "turning it off puts it back" ($stored -eq $false) `
            ("Config.json PmxOutlineNormals = {0}; the editor said: {1}" -f $stored, $said)

        # the trim defaults to on, so the direction that matters is that the menu can turn it *off* and have the
        # exporter see it - a switch that writes a flag the trim never reads is the failure this whole file is about
        $said = Invoke-Method -Method "UmaPmxExportMenu.SetDropDuplicatesOff"
        $stored = Get-StoredFlag -Name "PmxDropDuplicateSubmeshes"
        Add-Check "turning the duplicate trim off writes the flag the exporter reads" ($stored -eq $false) `
            ("Config.json PmxDropDuplicateSubmeshes = {0}; the editor said: {1}" -f $stored, $said)

        $said = Invoke-Method -Method "UmaPmxExportMenu.SetDropDuplicatesOn"
        $stored = Get-StoredFlag -Name "PmxDropDuplicateSubmeshes"
        Add-Check "and turning it back on writes it too" ($stored -eq $true) `
            ("Config.json PmxDropDuplicateSubmeshes = {0}; the editor said: {1}" -f $stored, $said)
    }
    finally {
        # the gate must not leave the user's own config on a value it chose
        if ($null -ne $original) { Set-Content -Path $ConfigJson -Value $original -NoNewline -Encoding utf8 }
        Write-Host ""
        Write-Host "Restored Config.json to the value it had before the run." -ForegroundColor DarkGray
        Write-Host "Log: $log" -ForegroundColor DarkGray
    }
}

Write-Host ""
$failed = @($checks | Where-Object { -not $_.Ok })
$passed = $checks.Count - $failed.Count
Write-Host ("{0} of {1} checks pass" -f $passed, $checks.Count) -ForegroundColor $(if ($failed.Count) { "Red" } else { "Green" })
if ($failed.Count) {
    $failed | ForEach-Object { Write-Host ("  FAILED: {0} - {1}" -f $_.Name, $_.Detail) -ForegroundColor Red }
    Write-Output "RESULT FAIL"
    exit 1
}
Write-Output "RESULT PASS"
exit 0
