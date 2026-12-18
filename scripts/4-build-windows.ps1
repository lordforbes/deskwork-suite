# Phase 4: compile the Windows installer (build/DeskworkSuite-<version>-windows-setup.exe).
#
#   python scripts/3-gen-windows.py
#   powershell -File scripts/4-build-windows.ps1
#
# Needs Inno Setup 6.1 or later. If ISCC.exe is not found, the script
# installs Inno Setup with Chocolatey (preinstalled on GitHub's Windows runners).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$iss = Join-Path $root 'build\windows\DeskworkSuite.iss'
if (-not (Test-Path $iss)) { throw 'Run scripts/3-gen-windows.py first.' }

$iscc = @(
  (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
  "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $iscc) {
  Write-Host 'Installing Inno Setup with Chocolatey...'
  choco install innosetup -y --no-progress | Out-Host
  $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
}
& $iscc /Qp $iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
Get-ChildItem (Join-Path $root 'build\DeskworkSuite-*-windows-setup.exe') | ForEach-Object {
  Write-Host ("wrote {0} ({1:N0} KB)" -f $_.FullName, ($_.Length / 1KB))
}
