<#
.SYNOPSIS
Exports one character with every combination of the options the add-on reads, for testing what it does with each.

.DESCRIPTION
The add-on's behaviour depends on metadata the exporter writes, not on the model: the morph naming scheme, whether the
extra facial morphs are in the file, whether texture variants are on, and whether the outline normal set is in the fourth
spare UV. A build that only ever sees the default combination cannot tell a defect from a file that simply lacks a
feature, so this writes a small factorial - each option on its own, the default, and a worst case with everything off -
and `Tools/probe_old_exports.py --shade` reports what the add-on makes of each one.

Exports run **one at a time**: a second Unity instance on this project dies on the project lock.

.EXAMPLE
./Tools/export_fleet.ps1 -Char 1001 -Out C:\Users\user\Desktop\uma_fleet -Unity "C:\Program Files\Unity\Hub\Editor\2022.3.62f1\Editor\Unity.exe"

.NOTES
Pass `-Char`/`-Costume` for the model, `-DryRun` to print the commands without running them.
#>
param(
    [string]$Char = "1001",
    [string]$Costume = "",
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Unity = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$wrapper = Join-Path $PSScriptRoot "headless_export.ps1"
if (-not (Test-Path $wrapper)) { throw "no headless_export.ps1 beside this script" }
if (-not (Test-Path $Out)) { New-Item -ItemType Directory -Path $Out -Force | Out-Null }

# Each row isolates one option. `morph names` is the exporter's 0 tagged / 1 short english / 2 unified.
$fleet = @(
    @{ Name = "01-baseline";         Mode = 2; Extra = $true;  Variants = $false; Normals = $true;  Note = "the shipped default" }
    @{ Name = "02-names-tagged";     Mode = 0; Extra = $true;  Variants = $false; Normals = $true;  Note = "morph names 0" }
    @{ Name = "03-names-short";      Mode = 1; Extra = $true;  Variants = $false; Normals = $true;  Note = "morph names 1" }
    @{ Name = "04-no-extra-morphs";  Mode = 2; Extra = $false; Variants = $false; Normals = $true;  Note = "no extra facial morphs" }
    @{ Name = "05-texture-variants"; Mode = 2; Extra = $true;  Variants = $true;  Normals = $true;  Note = "wet/dirt variants on" }
    @{ Name = "06-no-normals";       Mode = 2; Extra = $true;  Variants = $false; Normals = $false; Note = "no outline normal set (extraUV=3)" }
    @{ Name = "07-minimal";          Mode = 0; Extra = $false; Variants = $false; Normals = $false; Note = "everything off" }
)

$done = 0
$failed = 0
foreach ($entry in $fleet) {
    # One folder per model: the exporter writes a `Texture2D` folder beside its pmx, so a shared folder makes every
    # model see every other model's textures - which blurs exactly the option (`--texture-variants`) this fleet tests.
    $target = Join-Path (Join-Path $Out $entry.Name) ("{0}.pmx" -f $entry.Name)
    New-Item -ItemType Directory -Path (Split-Path $target -Parent) -Force | Out-Null
    $arguments = @{ Char = $Char; Out = $target; MorphNameMode = $entry.Mode }
    if ($Costume) { $arguments["Costume"] = $Costume }
    if (-not $entry.Extra) { $arguments["NoExtraMorphs"] = $true }
    if ($entry.Variants) { $arguments["TextureVariants"] = $true }
    # pinned off, not merely absent: the saved Config.json decides the default, so "absent" does not mean off
    else { $arguments["NoTextureVariants"] = $true }
    if (-not $entry.Normals) { $arguments["NoOutlineNormals"] = $true }
    $line = ($arguments.GetEnumerator() | Sort-Object Name | ForEach-Object {
        if ($_.Value -is [bool]) { "-$($_.Key)" } else { "-$($_.Key) $($_.Value)" }
    }) -join " "
    Write-Host ("=== {0}: {1}" -f $entry.Name, $entry.Note)
    Write-Host ("    headless_export.ps1 {0}" -f $line)
    if ($DryRun) { continue }
    & $wrapper @arguments
    if ($LASTEXITCODE -ne 0) {
        Write-Warning ("{0} failed with exit {1}" -f $entry.Name, $LASTEXITCODE)
        $failed++
    } else {
        $done++
        $size = if (Test-Path $target) { (Get-Item $target).Length } else { 0 }
        Write-Host ("    wrote {0} ({1:N0} bytes)" -f (Split-Path $target -Leaf), $size)
    }
}

if (-not $DryRun) {
    Write-Host ("FLEET {0} exported, {1} failed, into {2}" -f $done, $failed, $Out)
    Write-Host ("  next: blender --background --factory-startup --python Tools/probe_old_exports.py -- `"{0}`" --shade" -f $Out)
}
exit ([int]($failed -gt 0))
