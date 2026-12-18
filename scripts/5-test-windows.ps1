# Phase 5 (Windows, CI): install every app silently with the new installer,
# and check that Windows lists each one in Settings > Apps.
#
#   powershell -File scripts/5-test-windows.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$setup = Get-ChildItem (Join-Path $root 'build\DeskworkSuite-*-windows-setup.exe') | Select-Object -First 1
if (-not $setup) { throw 'Run scripts/4-build-windows.ps1 first.' }
$apps = (Get-Content (Join-Path $root 'build\resolved.json') -Raw | ConvertFrom-Json).apps
$ids = ($apps | ForEach-Object { $_.id }) -join ','
$log = Join-Path $root 'build\windows-install-test.log'

Write-Host "Running $($setup.Name) /VERYSILENT /COMPONENTS=$ids"
$p = Start-Process $setup.FullName -Wait -PassThru -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/COMPONENTS=$ids", "/LOG=$log")
Get-Content $log | Select-String -Pattern 'Running |exit code|Downloaded|Downloading' | ForEach-Object { Write-Host $_.Line }
if ($p.ExitCode -ne 0) { throw "The installer ended with exit code $($p.ExitCode)" }
if (Select-String -Path $log -Pattern ': error |: cancelled' -Quiet) { throw 'An app did not install: see the log.' }

$keys = @(
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*')
$installed = Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object DisplayName
$missing = @()
foreach ($app in $apps) {
  $hit = $installed | Where-Object { $_.DisplayName -like "*$($app.name)*" } | Select-Object -First 1
  if ($hit) {
    Write-Host ("OK  {0,-11} {1} {2}" -f $app.name, $hit.DisplayVersion, $hit.InstallLocation)
  } else {
    Write-Host "MISSING $($app.name)"
    $missing += $app.name
  }
}
if ($missing) { throw "Not installed: $($missing -join ', ')" }
Write-Host 'All apps installed.'
