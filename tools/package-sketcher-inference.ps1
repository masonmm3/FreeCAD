param(
    [Parameter(Mandatory = $true)] [string] $BuildDirectory,
    [Parameter(Mandatory = $true)] [string] $LibPack,
    [Parameter(Mandatory = $true)] [string] $OutputDirectory,
    [string] $MakeNSIS = 'makensis.exe'
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$BuildDirectory = (Resolve-Path $BuildDirectory).Path
$LibPack = (Resolve-Path $LibPack).Path
$OutputDirectory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$stage = Join-Path $OutputDirectory 'payload'
$python = Join-Path $BuildDirectory 'bin\python.exe'
& $python (Join-Path $PSScriptRoot 'stage-sketcher-inference.py') --build $BuildDirectory --libpack $LibPack --stage $stage
if ($LASTEXITCODE -ne 0) { throw 'Runtime staging failed.' }
$size = [math]::Ceiling((Get-ChildItem -LiteralPath $stage -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
$output = Join-Path $OutputDirectory 'FreeCAD-Inference-1.1.4.4-Windows-x64-Setup.exe'
Push-Location (Join-Path $repoRoot 'package\WindowsInstaller')
try {
    & $MakeNSIS /V2 "/DSTAGE=$stage" "/DUNINSTALL_MANIFEST=$OutputDirectory\payload.uninstall.nsh" "/DOUTPUT=$output" "/DSIZE_KB=$size" Inference.nsi
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
} finally {
    Pop-Location
}
(Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash | Set-Content -LiteralPath "$output.sha256"
Write-Output "Installer: $output"
