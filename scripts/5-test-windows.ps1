# Phase 5 (Windows, CI): install every app and tool silently with the new
# installer, with a test deskwork-site.zip (made-up values, never the firm's),
# and check the result: each app in Settings > Apps, ZeroTier joined to the
# test network, RustDesk pointing at the test server, the Wazuh agent pointing
# at the test manager, the test certificate trusted, Element set to the test
# chat server, the Casvisor shortcut, Yogurt (optional meeting notes) for this person.
# The MeshCentral agent comes from the firm's own server, so it is not tested
# here (its absence must be reported as "skipped", which is checked).
#
#   powershell -File scripts/5-test-windows.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $root 'build'
$setup = Get-ChildItem (Join-Path $build 'DeskworkSuite-*-windows-setup.exe') | Select-Object -First 1
if (-not $setup) { throw 'Run scripts/4-build-windows.ps1 first.' }
$resolved = Get-Content (Join-Path $build 'resolved.json') -Raw | ConvertFrom-Json
$apps = $resolved.apps
$log = Join-Path $build 'windows-install-test.log'

# --- A test site: made-up network, server, key and a throwaway certificate.
$net = '8056c2e21c000001'
$siteDir = Join-Path $build 'test-site\deskwork-site'
New-Item -ItemType Directory -Force -Path $siteDir | Out-Null
$cert = New-SelfSignedCertificate -Subject 'CN=Deskwork Suite Test CA' -KeyUsage CertSign -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddDays(2)
Export-Certificate -Cert $cert -FilePath (Join-Path $siteDir 'test-ca.crt') | Out-Null
Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)"
$rd = @{ host = '127.0.0.2'; relay = '127.0.0.2'; api = ''; key = 'dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTA=' } | ConvertTo-Json -Compress
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($rd)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$chars = $b64.ToCharArray(); [array]::Reverse($chars); $rdConfig = -join $chars
@"
[site]
name=Deskwork Suite test
[certs]
files=test-ca.crt
[zerotier]
network=$net
[rustdesk]
config=$rdConfig
[meshcentral]
x64=not-in-the-test-site.exe
[wazuh]
manager=127.0.0.2
[element]
config=element-config.json
[mailcraft]
profile=mailcraft-policies.json
logo=test-logo.png
[wallpaper]
file=test-wallpaper.jpg
[casvisor]
url=https://casvisor.example.test
name=Casvisor test
"@ | Set-Content -Encoding ASCII (Join-Path $siteDir 'site.ini')
'{"default_server_config":{"m.homeserver":{"base_url":"https://matrix.example.test","server_name":"example.test"}},"disable_custom_urls":true}' |
  Set-Content -Encoding ASCII (Join-Path $siteDir 'element-config.json')
# MailCraft's organisation profile: %LOGO% becomes the logo's path when installed.
'{"organisation":"Deskwork Suite test","logo":"%LOGO%","settings":{"accent":"#2F2E67"}}' |
  Set-Content -Encoding ASCII (Join-Path $siteDir 'mailcraft-policies.json')
[IO.File]::WriteAllBytes((Join-Path $siteDir 'test-logo.png'), [Convert]::FromBase64String('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='))
# The firm's wallpaper: a plain JPEG made here.
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap 64, 36
$gfx = [System.Drawing.Graphics]::FromImage($bmp); $gfx.Clear([System.Drawing.Color]::FromArgb(47, 46, 103)); $gfx.Dispose()
$bmp.Save((Join-Path $siteDir 'test-wallpaper.jpg'), [System.Drawing.Imaging.ImageFormat]::Jpeg); $bmp.Dispose()
$zip = Join-Path $build 'deskwork-site.zip'
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $siteDir '*') -DestinationPath $zip

# Everything but the MeshCentral agent (its file is missing on purpose: it must be reported).
$ids = (@($apps | ForEach-Object { $_.id }) + @($resolved.tools | ForEach-Object { $_.id })) -join ','
Write-Host "Running $($setup.Name) /VERYSILENT /COMPONENTS=$ids /SITE=$zip"
$p = Start-Process $setup.FullName -Wait -PassThru -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/COMPONENTS=$ids", "/SITE=$zip", "/LOG=$log")
Get-Content $log | Select-String -Pattern 'Running |exit code|Downloaded|Downloading|skipped|Firm settings|Shortcut|Unpacking' | ForEach-Object { Write-Host $_.Line }
if ($p.ExitCode -ne 0) { throw "The installer ended with exit code $($p.ExitCode)" }

$problems = @()
$errors = Select-String -Path $log -Pattern ': error |: cancelled' | ForEach-Object { $_.Line }
if ($errors) { $problems += "errors in the log: $($errors -join ' | ')" }

# --- Office apps and tools in Settings > Apps.
$keys = @(
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*')
$installed = Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object DisplayName
foreach ($name in @($apps | ForEach-Object { $_.name }) + @('ZeroTier One', 'RustDesk', 'Wazuh Agent', 'Element')) {
  $hit = $installed | Where-Object { $_.DisplayName -like "*$name*" } | Select-Object -First 1
  if ($hit) { Write-Host ("OK  {0,-14} {1}" -f $name, $hit.DisplayVersion) }
  else { $problems += "not in Settings > Apps: $name" }
}

# --- ZeroTier: joined to the test network.
$zt = Get-ChildItem "$env:ProgramData\ZeroTier\One\zerotier-one_*.exe" | Select-Object -First 1
$nets = if ($zt) { & $zt.FullName -q listnetworks 2>&1 | Out-String } else { '' }
if ($nets -match $net) { Write-Host "OK  ZeroTier joined $net" } else { $problems += "ZeroTier did not join ${net}: $nets" }

# --- RustDesk: the service runs and its options name the test server.
$svc = Get-Service -Name RustDesk -ErrorAction SilentlyContinue
if ($svc) { Write-Host "OK  RustDesk service $($svc.Status)" } else { $problems += 'no RustDesk service' }
$toml = Get-ChildItem -Recurse -ErrorAction SilentlyContinue -Filter RustDesk2.toml -Path @(
  "$env:WINDIR\ServiceProfiles\LocalService\AppData\Roaming\RustDesk",
  "$env:APPDATA\RustDesk", "$env:WINDIR\System32\config\systemprofile\AppData\Roaming\RustDesk")
$rdText = ($toml | ForEach-Object { Get-Content $_.FullName -Raw }) -join "`n"
if ($rdText -match "custom-rendezvous-server = '127\.0\.0\.2'") { Write-Host 'OK  RustDesk uses the test server' }
else { $problems += "RustDesk options do not name the test server ($($toml.FullName -join ', ')): $rdText" }

# --- Wazuh: the agent's configuration names the test manager.
$ossec = "${env:ProgramFiles(x86)}\ossec-agent\ossec.conf"
if ((Test-Path $ossec) -and (Select-String -Path $ossec -Pattern '<address>127\.0\.0\.2</address>' -Quiet)) { Write-Host 'OK  Wazuh agent reports to the test manager' }
else { $problems += 'Wazuh agent: ossec.conf does not name the test manager' }
if (Get-Service -Name WazuhSvc -ErrorAction SilentlyContinue) { Write-Host 'OK  WazuhSvc exists' } else { $problems += 'no WazuhSvc service' }

# --- The test certificate is trusted machine-wide.
if (Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -eq 'CN=Deskwork Suite Test CA') { Write-Host 'OK  test certificate in Trusted Root' }
else { $problems += 'test certificate not in Local Machine > Trusted Root' }

# --- The Casvisor shortcut on the public desktop.
$url = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Casvisor test.url'
if ((Test-Path $url) -and (Select-String -Path $url -Pattern 'URL=https://casvisor.example.test' -Quiet)) { Write-Host 'OK  Casvisor shortcut' }
else { $problems += "no Casvisor shortcut at $url" }

# --- Yogurt (optional meeting notes): registered for each person at sign-in, and installed now for this one.
$ya = 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\Deskwork-Yogurt'
if ((Test-Path $ya) -and ((Get-ItemProperty $ya).StubPath -match 'yogurt-user\.cmd')) { Write-Host 'OK  Yogurt registered for each person (Active Setup)' }
else { $problems += 'Yogurt: no Active Setup entry' }
$yh = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like '*Yogurt*' } | Select-Object -First 1
if ($yh) { Write-Host "OK  Yogurt installed for this person ($($yh.DisplayVersion))" } else { $problems += 'Yogurt: not installed for this person (HKCU Settings > Apps)' }

# --- Element: registered for each person at sign-in, and set up now for this one.
$as = 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\Deskwork-Element'
if ((Test-Path $as) -and ((Get-ItemProperty $as).StubPath -match 'element-user\.cmd')) { Write-Host 'OK  Element registered for each person (Active Setup)' }
else { $problems += 'Element: no Active Setup entry' }
$ec = Join-Path $env:APPDATA 'Element\config.json'
if ((Test-Path $ec) -and (Select-String -Path $ec -Pattern 'matrix\.example\.test' -Quiet)) { Write-Host 'OK  Element config names the test chat server' }
else { $problems += "Element: no config.json with the test server at $ec" }
# Element starts with Windows for this person, hidden in the tray, so chat notifications come without opening it.
$run = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue).Element
if ($run -and $run -match 'element-desktop\\Element\.exe' -and $run -match '--hidden') { Write-Host "OK  Element starts at sign-in ($run)" }
else { $problems += "Element: not set to start at sign-in (Run: '$run')" }
$exe = if ($run -match '^"([^"]+)"') { [Environment]::ExpandEnvironmentVariables($Matches[1]) } else { '' }
if ($exe -and (Test-Path $exe)) { Write-Host "OK  Element's start-up entry points at $exe" } else { $problems += "Element: the start-up entry's program is not there ('$exe')" }

# --- MailCraft: the firm's profile where it reads one, which only administrators may change.
$mcDir = Join-Path $env:ProgramData 'MailCraft'
$mc = Join-Path $mcDir 'policies.json'
try { $prof = Get-Content -Raw $mc | ConvertFrom-Json } catch { $prof = $null }
if ((Test-Path $mc) -and -not $prof) { Write-Host "MailCraft profile as written: $(Get-Content -Raw $mc)"; try { Get-Content -Raw $mc | ConvertFrom-Json | Out-Null } catch { Write-Host "  not JSON: $_" } }
if ($prof -and $prof.settings.accent -eq '#2F2E67') { Write-Host 'OK  MailCraft profile with the firm colour' }
else { $problems += "MailCraft: no profile with the firm colour at $mc" }
if ($prof -and $prof.logo -and (Test-Path $prof.logo)) { Write-Host "OK  MailCraft profile names its logo ($($prof.logo))" }
else { $problems += 'MailCraft: the profile names no logo that exists' }
foreach ($item in @($mcDir, $mc) | Where-Object { Test-Path $_ }) {
  $acl = Get-Acl $item
  if ($acl.Owner -notmatch 'Administrators|SYSTEM') { $problems += "MailCraft: $item is owned by $($acl.Owner)" }
  $open = $acl.Access | Where-Object { $_.AccessControlType -eq 'Allow' -and $_.IdentityReference -match 'Users|Everyone|Authenticated' -and $_.FileSystemRights -match 'Write|Modify|FullControl|Delete|ChangePermissions|TakeOwnership' }
  if ($open) { $problems += "MailCraft: others may change $item ($($open.IdentityReference -join ', '))" }
}
if (-not ($problems -match 'MailCraft: .* (owned|change)')) { Write-Host 'OK  MailCraft profile only administrators may change' }

# --- The firm's wallpaper: in Program Files, set up for each person at sign-in, and already set for this one.
$wp = Join-Path $env:ProgramFiles 'Deskwork\Wallpaper\wallpaper.jpg'
if (Test-Path $wp) { Write-Host "OK  wallpaper at $wp" } else { $problems += "wallpaper: not at $wp" }
$wpAs = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\Deskwork-Wallpaper' -ErrorAction SilentlyContinue
if ($wpAs -and $wpAs.StubPath -match 'wallpaper') { Write-Host 'OK  wallpaper set up for each person (Active Setup)' } else { $problems += 'wallpaper: no Active Setup entry' }
$mine = (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -ErrorAction SilentlyContinue).Wallpaper
if ($mine -eq $wp) { Write-Host 'OK  wallpaper set for the installing user' } else { $problems += "wallpaper: the installing user's is '$mine'" }

# --- The missing MeshCentral agent is reported, not silently ignored.
if (Select-String -Path $log -Pattern 'not-in-the-test-site.exe is not in deskwork-site.zip' -Quiet) { Write-Host 'OK  missing MeshCentral agent reported' }
else { $problems += 'the missing MeshCentral agent was not reported' }

# --- Again, as an update on a staff PC: DriveCraft and Element are open. ZeroTier has the right version, so it is not
# installed again (that cuts the PC's connection, and its installer hangs where another program opens folders: pilot PC,
# 31 Dec 2026). DriveCraft and Element are closed for the update, so they must be started again: else files stop syncing.
$open = @{ DriveCraft = "$env:LOCALAPPDATA\Programs\DriveCraft\DriveCraft.exe"; Element = "$env:LOCALAPPDATA\element-desktop\Element.exe" }
$hidden = @{ DriveCraft = '--autostart'; Element = '--hidden' }
$before = @{}
foreach ($n in $open.Keys) { if (-not (Get-Process $n -ErrorAction SilentlyContinue)) { Start-Process $open[$n] -ArgumentList $hidden[$n] } }
Start-Sleep 15
foreach ($n in $open.Keys) {
  $before[$n] = @(Get-Process $n -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  if (-not $before[$n]) { $problems += "update test: $n does not stay open on this machine" }
}
$log2 = Join-Path $build 'windows-update-test.log'
$elDir = Get-ChildItem "$env:LOCALAPPDATA\element-desktop\app-*" -Directory | Select-Object -First 1
$elMade = $elDir.CreationTimeUtc
$p = Start-Process $setup.FullName -PassThru -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/COMPONENTS=zerotier,drivecraft,element', "/SITE=$zip", "/LOG=$log2")
if (-not $p.WaitForExit(600000)) { $problems += 'update test: the installer did not end in 10 minutes' }
Start-Sleep 15
Get-Content $log2 | Select-String -Pattern 'Running |exit code|kept|started again' | ForEach-Object { Write-Host "2: $($_.Line)" }
if ((Select-String -Path $log2 -Pattern 'ZeroTier One: .* already installed; kept' -Quiet) -and -not (Select-String -Path $log2 -Pattern 'msiexec.*zerotier\.msi' -Quiet)) { Write-Host 'OK  update keeps ZeroTier' }
else { $problems += 'update test: ZeroTier was installed again' }
$nets = & $zt.FullName -q listnetworks 2>&1 | Out-String
if ($nets -match $net) { Write-Host 'OK  update keeps the ZeroTier network' } else { $problems += 'update test: ZeroTier lost its network' }
foreach ($n in $open.Keys) {
  $now = @(Get-Process $n -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  if ($now) { Write-Host "OK  $n is open after the update (before: $($before[$n] -join ' '), now: $($now -join ' '))" }
  else { $problems += "update test: $n was open before the update and is closed after it" }
}
# Element has the right version, so it stays: its installer first deletes the old copy, and fails half-way when Element is
# open, with a message that nobody sees (pilot PC, 31 Dec 2026).
if ((Test-Path $elDir.FullName) -and (Get-Item $elDir.FullName).CreationTimeUtc -eq $elMade) { Write-Host 'OK  update keeps Element' }
else { $problems += 'update test: Element was installed again' }

# --- And a half removed Element, still open: it is closed, and installed again.
$upd = "$env:LOCALAPPDATA\element-desktop\Update.exe"
if (Test-Path $upd) { Remove-Item $upd -Force } else { $problems += 'repair test: Element has no Update.exe to remove' }
$log3 = Join-Path $build 'windows-repair-test.log'
$p = Start-Process $setup.FullName -PassThru -ArgumentList @(
  '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/COMPONENTS=element', "/SITE=$zip", "/LOG=$log3")
if (-not $p.WaitForExit(300000)) { $problems += 'repair test: the installer did not end in 5 minutes' }
Start-Sleep 15
Get-Content $log3 | Select-String -Pattern 'Running |exit code|kept|started again' | ForEach-Object { Write-Host "3: $($_.Line)" }
if ((Test-Path $upd) -and (Test-Path (Join-Path $elDir.FullName 'resources\app.asar')) -and (Get-Process Element -ErrorAction SilentlyContinue)) { Write-Host 'OK  a broken Element is installed again, and open' }
else { $problems += 'repair test: Element is not complete and open' }

if ($problems) { $problems | ForEach-Object { Write-Host "PROBLEM $_" }; throw "$($problems.Count) problem(s)" }
Write-Host 'Everything installed and set up.'
