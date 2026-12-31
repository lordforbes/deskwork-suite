#!/usr/bin/env python3
"""Phase 3: the Inno Setup script of the Windows installer.

Reads build/resolved.json (phase 1) and writes build/windows/DeskworkSuite.iss.
Compile it with Inno Setup 6.1 or later (phase 4):

    scripts/3-gen-windows.py
    iscc build/windows/DeskworkSuite.iss

The installer is small: it holds no app. "Select Components" has a check box
for each office app and each remote-access tool. After "Install", it downloads
what was selected from its release, checks the SHA-256 of each file (Inno
Setup stops on a mismatch), and installs it: .msi files with msiexec, the
setup.exe of DriveCraft with /SILENT. Windows on Arm gets the arm64 build when
the project has one, else the x64 build (Windows runs it emulated).

The remote-access tools are set up from the firm's own settings, which are
never in this repository: deskwork-site.zip (made by the firm) next to the
installer, or /SITE=<zip or folder>. It holds site.ini and the files that it
names (the MeshCentral agent, certificates). Without it, the tools that need
it are unticked and, in a silent install, skipped (logged as "skipped").

site.ini (every section optional):

    [site]        name=<firm name, shown in the installer>
    [certs]       files=<a.crt,b.crt>   (into Local Machine > Trusted Root)
    [zerotier]    network=<16 hex digits>
    [rustdesk]    config=<RustDesk's server config string: reversed URL-safe
                  base64 of {"host","relay","api","key"}>
    [meshcentral] x64=<agent exe>  arm64=<agent exe, optional>
    [wazuh]       manager=<address>  group=<agent group, optional>
    [casvisor]    url=<https://...>  name=<shortcut name, optional>
    [element]     config=<Element's config.json (the firm's Element web config)>
    [mailcraft]   profile=<MailCraft's organisation profile, policies.json; %LOGO%
                  becomes the logo's path>  logo=<the firm's logo, optional>
    [wallpaper]   file=<the firm's wallpaper, a JPEG: each person's starting desktop>

The installer itself installs nothing else and has no uninstaller: each app
and tool has its own entry in Settings > Apps.
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# What each tool needs from site.ini to be set up: (section, key).
NEEDS = {
    "zerotier": ("zerotier", "network"),
    "rustdesk": ("rustdesk", "config"),
    "meshcentral": ("meshcentral", "x64"),
    "wazuh": ("wazuh", "manager"),
    "casvisor": ("casvisor", "url"),
    "element": ("element", "config"),
    "certs": ("certs", "files"),
    # Needs nothing from the firm's settings (29 Dec).
    "yogurt": None,
}
# The order in which the tools are set up: certificates before anything that
# connects, ZeroTier before the tools that reach the office over it.
FIRST = ["certs", "zerotier"]
AFTER_APPS = ["rustdesk", "meshcentral", "wazuh", "element", "yogurt", "casvisor"]


def pas(s):
    """A Pascal string literal."""
    return "'" + s.replace("'", "''") + "'"


def iss(s):
    """A value in an Inno Setup [Section]: double the quotes."""
    return s.replace('"', '""')


def get_lines(item, local):
    """Pascal lines adding the download of item (an app or a tool) to the page."""
    win = item["windows"]
    x64, arm = win["x64"], win.get("arm64")
    if arm:
        return f"""    if IsArm64 then
      Get(UsePage, {pas(arm['url'])}, {pas(local)}, {pas(arm['sha256'])})
    else
      Get(UsePage, {pas(x64['url'])}, {pas(local)}, {pas(x64['sha256'])});"""
    return f"    Get(UsePage, {pas(x64['url'])}, {pas(local)}, {pas(x64['sha256'])});"


def local_name(item):
    ext = ".msi" if item["windows"]["x64"]["file"].lower().endswith(".msi") else ".exe"
    return f"{item['id']}{ext}"


def main():
    data = json.loads((ROOT / "build" / "resolved.json").read_text())
    apps = data["apps"]
    tools = {t["id"]: t for t in data.get("tools", [])}
    unknown = set(tools) - set(NEEDS)
    if unknown:
        sys.exit(f"No set-up code for tools: {sorted(unknown)}")
    version = os.environ.get("SUITE_VERSION")
    if not version:
        from datetime import datetime, timezone

        version = datetime.now(timezone.utc).strftime("%Y.%m.%d")

    components = []
    adds = []
    installs = []
    for app in apps:
        win = app["windows"]
        if "x64" not in win:
            sys.exit(f"{app['name']} has no Windows x64 download.")
        components.append(
            f'Name: "{app["id"]}"; Description: "{iss(app["name"])} {app["version"]}: '
            f'{iss(app["description"])}"; Types: full office custom; '
            f'ExtraDiskSpaceRequired: {win["x64"]["size"] * 3}'
        )
        adds.append(f"  if WizardIsComponentSelected({pas(app['id'])}) then\n  begin\n"
                    f"{get_lines(app, local_name(app))}\n  end;")
        installs.append(
            f"""  if WizardIsComponentSelected({pas(app['id'])}) then
    InstallApp({pas(app['name'])}, {pas(local_name(app))});"""
        )

    tool_setups = {}
    for tid, tool in tools.items():
        size = tool["windows"]["x64"]["size"] * 3 if tool["kind"] == "download" else 0
        label = f"{tool['name']} {tool['version']}".strip()
        components.append(
            f'Name: "{tid}"; Description: "{iss(label)}: {iss(tool["description"])}"; '
            f'Types: {"custom" if tool.get("optional") else "full office custom" if tool.get("office") else "full custom"}; ExtraDiskSpaceRequired: {size}'
        )
        if tool["kind"] == "download":
            adds.append(f"  if WizardIsComponentSelected({pas(tid)}) and ToolReady({pas(tid)}) then\n  begin\n"
                        f"{get_lines(tool, local_name(tool))}\n  end;")
        arg = pas(local_name(tool)) if tool["kind"] == "download" else "''"
        tool_setups[tid] = f"""  if WizardIsComponentSelected({pas(tid)}) then
    SetUpTool({pas(tid)}, {pas(tool['name'])}, {arg});"""

    first = [tool_setups[t] for t in FIRST if t in tool_setups]
    after = [tool_setups[t] for t in AFTER_APPS if t in tool_setups]
    needs = "\n".join(
        f"  if Id = {pas(t)} then Result := True;" if need is None else
        f"  if Id = {pas(t)} then Result := SiteValue({pas(need[0])}, {pas(need[1])}) <> '';"
        for t, need in NEEDS.items() if t in tools
    )
    site_tools = ",".join(f"!{t}" for t in tools if NEEDS.get(t) is not None)

    # ",1" after the version (27 Dec, start at sign-in): Active Setup runs element-user.cmd again for people set up before.
    element_version = pas(tools.get("element", {}).get("version", "").replace(".", ",") + ",1")
    element_app = pas(tools.get("element", {}).get("version", ""))
    zerotier_version = pas(tools.get("zerotier", {}).get("version", ""))
    yogurt_version = pas(",".join(re.findall(r"\d+", tools.get("yogurt", {}).get("version", "0")))[:40] or "0")
    rows = "%n".join(f"{a['name']} {a['version']}" for a in apps)
    trows = "%n".join(f"{t['name']} {t['version']}".strip() for t in tools.values())
    script = f"""; Generated by scripts/3-gen-windows.py from build/resolved.json. Do not edit.
#define SuiteVersion "{version}"

[Setup]
AppId=io.github.lordforbes.deskworksuite
AppName=Deskwork Suite
AppVersion={{#SuiteVersion}}
AppPublisher=lordforbes
AppPublisherURL=https://github.com/lordforbes/deskwork-suite
VersionInfoVersion=0.0.0.0
VersionInfoDescription=Deskwork Suite installer
CreateAppDir=no
Uninstallable=no
; The remote-access tools install Windows services.
PrivilegesRequired=admin
DisableWelcomePage=no
DisableReadyPage=no
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=DeskworkSuite-{{#SuiteVersion}}-windows-setup
Compression=lzma2
SolidCompression=yes
SetupLogging=yes

[Messages]
WelcomeLabel2=Choose what to install.%n%nOffice apps:%n{rows}%n%nRemote access and management:%n{trows}%n%nDownloads are checked against SHA-256 hashes. MailCraft includes Deskwork sign-in and gets updates from lordforbes/deskwork-suite. DriveCraft comes from lordforbes/drivecraft and includes the Deskwork account. The remote-access tools are set up from the firm's deskwork-site.zip, next to this installer. An app that is already installed is updated.

[Types]
Name: "full"; Description: "Office apps and remote access"
Name: "office"; Description: "Office apps only"
Name: "custom"; Description: "Only what I select"; Flags: iscustom

[Components]
{chr(10).join(components)}

[Code]
var
  DownloadPage: TDownloadWizardPage;
  Failed, Skipped: String;
  Downloaded, SiteLooked: Boolean;
  SiteDir: String;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  if Progress = ProgressMax then
    Log(Format('Downloaded %s', [FileName]));
  Result := True;
end;

{{ The folder of the firm's settings (site.ini and its files), or '' when
  there are none: /SITE=<zip or folder>, else deskwork-site.zip or a
  deskwork-site folder next to the installer. A zip is unpacked into the
  temporary folder. }}
function Site: String;
var
  P, Dest: String;
  Code: Integer;
begin
  if not SiteLooked then
  begin
    SiteLooked := True;
    P := ExpandConstant('{{param:SITE|}}');
    if P = '' then
    begin
      if FileExists(ExpandConstant('{{src}}\\deskwork-site.zip')) then
        P := ExpandConstant('{{src}}\\deskwork-site.zip')
      else if DirExists(ExpandConstant('{{src}}\\deskwork-site')) then
        P := ExpandConstant('{{src}}\\deskwork-site');
    end;
    if (P <> '') and (CompareText(ExtractFileExt(P), '.zip') = 0) then
    begin
      Dest := ExpandConstant('{{tmp}}\\deskwork-site');
      Log(Format('Unpacking %s', [P]));
      if not Exec(ExpandConstant('{{sys}}\\WindowsPowerShell\\v1.0\\powershell.exe'),
        Format('-NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''%s'' -DestinationPath ''%s'' -Force"', [P, Dest]),
        '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
        Log(Format('Could not unpack %s (code %d)', [P, Code]));
      P := Dest;
      {{ A zip made of the folder itself holds deskwork-site\\site.ini. }}
      if not FileExists(P + '\\site.ini') and FileExists(P + '\\deskwork-site\\site.ini') then
        P := P + '\\deskwork-site';
    end;
    if (P <> '') and FileExists(P + '\\site.ini') then
    begin
      SiteDir := P;
      Log(Format('Firm settings: %s', [SiteDir]));
    end
    else
      Log('No firm settings (deskwork-site.zip): the remote-access tools will be skipped.');
  end;
  Result := SiteDir;
end;

function SiteValue(const Section, Key: String): String;
begin
  Result := '';
  if Site <> '' then
    Result := Trim(GetIniString(Section, Key, '', Site + '\\site.ini'));
end;

{{ Whether the firm's settings have what the tool needs. }}
function ToolReady(const Id: String): Boolean;
begin
  Result := False;
{needs}
end;

procedure InitializeWizard;
var
  Name: String;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), 'Downloading what you selected...', @OnDownloadProgress);
  if Site = '' then
  begin
    WizardSelectComponents({pas(site_tools)});
    WizardForm.SelectComponentsLabel.Caption := WizardForm.SelectComponentsLabel.Caption +
      ' No deskwork-site.zip was found next to this installer, so the remote-access tools cannot be set up and are unticked.';
  end
  else
  begin
    Name := SiteValue('site', 'name');
    if Name <> '' then
      WizardForm.SelectComponentsLabel.Caption := WizardForm.SelectComponentsLabel.Caption +
        ' The remote-access tools are set up for ' + Name + '.';
  end;
end;

{{ Adds a file to the download page, or (silent install) downloads it now.
  Both check the SHA-256: a different file stops the install. }}
procedure Get(UsePage: Boolean; const Url, FileName, Sha256: String);
begin
  if UsePage then
    DownloadPage.Add(Url, FileName, Sha256)
  else
  begin
    Log(Format('Downloading %s', [Url]));
    DownloadTemporaryFile(Url, FileName, Sha256, nil);
  end;
end;

procedure GetSelected(UsePage: Boolean);
begin
{chr(10).join(adds)}
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID <> wpReady then
    exit;
  if WizardSelectedComponents(False) = '' then
  begin
    MsgBox('Select at least one app.', mbInformation, MB_OK);
    Result := False;
    exit;
  end;
  DownloadPage.Clear;
  GetSelected(True);
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
      Downloaded := True;
    except
      if DownloadPage.AbortedByUser then
        Log('Download stopped by the user.')
      else
        SuppressibleMsgBox(AddPeriod(GetExceptionMessage), mbCriticalError, MB_OK, IDOK);
      Result := False;
    end;
  finally
    DownloadPage.Hide;
  end;
end;

{{ Runs a program and waits; logs and returns its exit code (-1 if it did not start). }}
function Run(const Exe, Params: String): Integer;
begin
  Log(Format('Running %s %s', [Exe, Params]));
  if not Exec(Exe, Params, '', SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
  Log(Format('exit code %d', [Result]));
end;

{{ 0: done. 3010: done, Windows restarts later. 1602: the user cancelled. }}
procedure Check(const Name: String; Code: Integer);
begin
  Log(Format('%s: exit code %d', [Name, Code]));
  if (Code <> 0) and (Code <> 3010) then
  begin
    if Code = 1602 then
      Failed := Failed + #13#10 + Name + ': cancelled'
    else
      Failed := Failed + #13#10 + Format('%s: error %d', [Name, Code]);
  end;
end;

function Msi(const FileName, Props: String): Integer;
begin
  Result := Run(ExpandConstant('{{sys}}\\msiexec.exe'),
    Format('/i "%s" /qn /norestart %s', [ExpandConstant('{{tmp}}\\') + FileName, Props]));
end;

{{ A program with this file name runs. }}
function IsOpen(const Exe: String): Boolean;
begin
  Result := Run(ExpandConstant('{{sys}}\\cmd.exe'), Format('/c tasklist /NH /FI "IMAGENAME eq %s" | find /I "%s"', [Exe, Exe])) = 0;
end;

{{ DriveCraft and Element are closed for their update. If the person had one open, it starts
  again, hidden: else their files stop syncing, or chat messages stop, until the next sign-in. }}
procedure StartAgain(const Name, Exe, Path, Params: String);
var
  Code: Integer;
begin
  if (CompareText(GetUserNameString, 'SYSTEM') = 0) or IsOpen(Exe) then
    exit;
  if ExecAsOriginalUser(ExpandConstant('{{sys}}\\cmd.exe'),
    Format('/c if exist "%%LOCALAPPDATA%%\\%s" start "" "%%LOCALAPPDATA%%\\%s" %s', [Path, Path, Params]),
    '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log(Name + ': started again')
  else
    Log(Name + ': could not start it again');
end;

procedure InstallApp(const Name, FileName: String);
var
  Path: String;
begin
  WizardForm.StatusLabel.Caption := Format('Installing %s...', [Name]);
  Path := ExpandConstant('{{tmp}}\\') + FileName;
  if CompareText(ExtractFileExt(FileName), '.msi') = 0 then
    Check(Name, Run(ExpandConstant('{{sys}}\\msiexec.exe'), Format('/i "%s" /passive /norestart', [Path])))
  else
    Check(Name, Run(Path, '/SILENT /SUPPRESSMSGBOXES /NORESTART'));
end;

{{ The ZeroTier service's own program (its name has the architecture). }}
function ZeroTierExe: String;
var
  Dir: String;
begin
  Dir := ExpandConstant('{{commonappdata}}\\ZeroTier\\One\\');
  Result := Dir + 'zerotier-one_x64.exe';
  if IsArm64 and FileExists(Dir + 'zerotier-one_arm64.exe') then
    Result := Dir + 'zerotier-one_arm64.exe'
  else if not FileExists(Result) and FileExists(Dir + 'zerotier-one_x86.exe') then
    Result := Dir + 'zerotier-one_x86.exe';
end;

{{ The version of ZeroTier in this installer is on the PC already, and its service answers. }}
function ZeroTierCurrent: Boolean;
var
  Names: TArrayOfString;
  Name, Version: String;
  I, K, Root: Integer;
begin
  Result := False;
  for K := 0 to 1 do
  begin
    if K = 0 then Root := HKLM32 else Root := HKLM64;
    if RegGetSubkeyNames(Root, 'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall', Names) then
      for I := 0 to GetArrayLength(Names) - 1 do
        if RegQueryStringValue(Root, 'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\' + Names[I], 'DisplayName', Name)
          and RegQueryStringValue(Root, 'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\' + Names[I], 'DisplayVersion', Version)
          and (Name = 'ZeroTier One') and (Version = {zerotier_version}) then
          Result := True;
  end;
  if Result then
    Result := Run(ZeroTierExe, '-q info') = 0;
end;

procedure SetUpZeroTier(const FileName: String);
var
  Net: String;
  I, Code: Integer;
begin
  Net := SiteValue('zerotier', 'network');
  {{ Not again when it is there: that cuts the connection of a PC outside the office, and
    ZeroTier's installer opens a folder and waits for its window, which hangs where another
    program than Explorer opens folders (seen on the pilot PC, 31 Dec 2026). }}
  if ZeroTierCurrent then
    Log('ZeroTier One: ' + {zerotier_version} + ' already installed; kept')
  else
  begin
    Code := Msi(FileName, '');
    Check('ZeroTier One', Code);
    if (Code <> 0) and (Code <> 3010) then
      exit;
  end;
  {{ The service takes a few seconds to answer after the install. }}
  Code := -1;
  for I := 1 to 20 do
  begin
    Code := Run(ZeroTierExe, '-q join ' + Net);
    if Code = 0 then
      break;
    Sleep(3000);
  end;
  Check('ZeroTier One: join ' + Net, Code);
  {{ The network sends DNS for the firm's own domain (the office DNS may not know it); a
    client takes it only with allowDNS. Its other names stay with the PC's own DNS. }}
  if Code = 0 then
    Check('ZeroTier One: firm DNS', Run(ZeroTierExe, '-q set ' + Net + ' allowDNS=1'));
end;

procedure SetUpRustDesk(const FileName: String);
var
  Exe: String;
  I, Code: Integer;
begin
  Code := Msi(FileName, '');
  Check('RustDesk', Code);
  if (Code <> 0) and (Code <> 3010) then
    exit;
  Exe := ExpandConstant('{{commonpf}}\\RustDesk\\rustdesk.exe');
  {{ --config sets the firm's server and key through the installed service. }}
  for I := 1 to 10 do
  begin
    if FileExists(Exe) then
      break;
    Sleep(2000);
  end;
  Sleep(5000);
  Check('RustDesk: firm server', Run(Exe, '--config "' + SiteValue('rustdesk', 'config') + '"'));
end;

procedure SetUpWazuh(const FileName: String);
var
  Props, Group: String;
  Code: Integer;
begin
  Props := Format('WAZUH_MANAGER="%s" WAZUH_REGISTRATION_SERVER="%s"', [SiteValue('wazuh', 'manager'), SiteValue('wazuh', 'manager')]);
  Group := SiteValue('wazuh', 'group');
  if Group <> '' then
    Props := Props + Format(' WAZUH_AGENT_GROUP="%s"', [Group]);
  Code := Msi(FileName, Props);
  Check('Wazuh agent', Code);
  if (Code = 0) or (Code = 3010) then
    Run(ExpandConstant('{{sys}}\\sc.exe'), 'start WazuhSvc');
end;

procedure SetUpMesh;
var
  F, Dir, Msh: String;
  Have, Want: AnsiString;
  Code: Integer;
begin
  F := SiteValue('meshcentral', 'x64');
  if IsArm64 and (SiteValue('meshcentral', 'arm64') <> '') then
    F := SiteValue('meshcentral', 'arm64');
  if not FileExists(Site + '\\' + F) then
  begin
    Log('MeshCentral agent: ' + F + ' is not in deskwork-site.zip');
    Failed := Failed + #13#10 + 'MeshCentral agent: ' + F + ' is not in deskwork-site.zip';
    exit;
  end;
  {{ An agent already on the PC keeps its group and server in the registry, and a new
    -fullinstall takes those over the company's .msh: remove both first, so the PC joins
    the company's group (seen on the pilot PC, 26 Dec 2026). }}
  Dir := ExpandConstant('{{commonpf64}}\\Mesh Agent\\');
  Msh := ChangeFileExt(Site + '\\' + F, '.msh');
  {{ Already the company's agent (its .msh is the one this installer put there): keep it.
    A reinstall would give the PC a new identity and leave the old one in MeshCentral. }}
  if FileExists(Dir + 'MeshAgent.exe') and LoadStringFromFile(Dir + 'MeshAgent.msh', Have)
    and LoadStringFromFile(Msh, Want) and (Have = Want) then
  begin
    Log('MeshCentral agent: already set up for this company; kept');
    Run(ExpandConstant('{{sys}}\\net.exe'), 'start "Mesh Agent"');
    exit;
  end;
  if FileExists(Dir + 'MeshAgent.exe') then
  begin
    Log('MeshCentral agent: an agent is already installed; removing it and its settings');
    Run(Dir + 'MeshAgent.exe', '-fulluninstall');
  end;
  if RegKeyExists(HKLM64, 'SOFTWARE\\Open Source\\Mesh Agent') then
    RegDeleteKeyIncludingSubkeys(HKLM64, 'SOFTWARE\\Open Source\\Mesh Agent');
  Code := Run(Site + '\\' + F, '-fullinstall');
  Check('MeshCentral agent', Code);
  if Code <> 0 then
    exit;
  {{ -fullinstall leaves no .msh beside the installed agent, and without one the service
    has no group or server and never connects: put the company's there, then restart. }}
  if not FileCopy(Msh, Dir + 'MeshAgent.msh', False) then
  begin
    Failed := Failed + #13#10 + 'MeshCentral agent: could not copy its settings (.msh)';
    exit;
  end;
  {{ net.exe waits for the service to stop and start (sc.exe does not: a start sent while
    it was still stopping failed with 1056 and left the agent stopped). }}
  Run(ExpandConstant('{{sys}}\\net.exe'), 'stop "Mesh Agent"');
  Check('MeshCentral agent: company settings', Run(ExpandConstant('{{sys}}\\net.exe'), 'start "Mesh Agent"'));
end;

procedure SetUpCerts;
var
  Files, F: String;
  P: Integer;
begin
  Files := SiteValue('certs', 'files') + ',';
  while Files <> '' do
  begin
    P := Pos(',', Files);
    F := Trim(Copy(Files, 1, P - 1));
    Delete(Files, 1, P);
    if F = '' then
      continue;
    if not FileExists(Site + '\\' + F) then
    begin
      Log('Certificate ' + F + ' is not in deskwork-site.zip');
      Failed := Failed + #13#10 + 'Certificate ' + F + ' is not in deskwork-site.zip';
    end
    else
      Check('Certificate ' + F, Run(ExpandConstant('{{sys}}\\certutil.exe'), Format('-addstore -f Root "%s"', [Site + '\\' + F])));
  end;
end;

{{ MailCraft's organisation profile: the firm's name, logo and colour, from [mailcraft]
  profile= (and logo=) in site.ini. MailCraft reads %ProgramData%\\MailCraft\\policies.json only
  when Administrators, SYSTEM or TrustedInstaller alone may change it and its folder, so the
  folder's access list is set to those (Users may read) and its owner to Administrators. %LOGO%
  in the profile becomes the logo's path there, with the backslashes JSON needs. }}
procedure SetUpMailCraftProfile;
var
  Dir, Logo, Path, Icacls: String;
  Json: AnsiString;
  P: Integer;
begin
  if SiteValue('mailcraft', 'profile') = '' then
  begin
    Log('MailCraft profile: skipped (not in the firm settings)');
    exit;
  end;
  WizardForm.StatusLabel.Caption := 'Setting up MailCraft for the firm...';
  if not LoadStringFromFile(Site + '\\' + SiteValue('mailcraft', 'profile'), Json) then
  begin
    Failed := Failed + #13#10 + 'MailCraft profile: ' + SiteValue('mailcraft', 'profile') + ' is not in deskwork-site.zip';
    exit;
  end;
  Dir := ExpandConstant('{{commonappdata}}\\MailCraft');
  if not ForceDirectories(Dir) then
  begin
    Failed := Failed + #13#10 + 'MailCraft profile: could not make ' + Dir;
    exit;
  end;
  {{ The folder's own list first, so what goes in takes it: Administrators and SYSTEM may
    change it, Users may read. (Granted to the files too, the folder's (OI)(CI) flags left
    them unreadable, even to administrators.) }}
  Icacls := ExpandConstant('{{sys}}\\icacls.exe');
  Check('MailCraft profile: access list', Run(Icacls, '"' + Dir + '" /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F *S-1-5-32-545:(OI)(CI)RX /Q'));
  Logo := SiteValue('mailcraft', 'logo');
  if Logo <> '' then
  begin
    if not FileCopy(Site + '\\' + Logo, Dir + '\\firm-logo.png', False) then
      Failed := Failed + #13#10 + 'MailCraft profile: ' + Logo + ' is not in deskwork-site.zip'
    else
    begin
      Path := Dir + '\\firm-logo.png';
      StringChangeEx(Path, '\\', '\\\\', True);
      P := Pos('%LOGO%', Json);
      if P > 0 then
        Json := Copy(Json, 1, P - 1) + AnsiString(Path) + Copy(Json, P + 6, Length(Json));
    end;
  end;
  if not SaveStringToFile(Dir + '\\policies.json', Json, False) then
  begin
    Failed := Failed + #13#10 + 'MailCraft profile: could not write ' + Dir + '\\policies.json';
    exit;
  end;
  {{ A file left from an earlier install keeps its own list: take the folder's. }}
  Check('MailCraft profile: files', Run(Icacls, '"' + Dir + '\\*" /reset /C /Q'));
  Check('MailCraft profile: owner', Run(Icacls, '"' + Dir + '" /setowner *S-1-5-32-544 /T /C /Q'));
  Log('MailCraft profile: ' + Dir + '\\policies.json');
end;

{{ The firm's wallpaper, from [wallpaper] file= in site.ini: each person's starting desktop, set
  once at their first sign-in after the install (Active Setup, as Element) and at once for the
  person installing. They may change it; a later install does not set it again. }}
procedure SetUpWallpaper;
var
  Dir, Pic, Ps, Key, Args: String;
  Code: Integer;
begin
  if SiteValue('wallpaper', 'file') = '' then
  begin
    Log('Wallpaper: skipped (not in the firm settings)');
    exit;
  end;
  Dir := ExpandConstant('{{commonpf64}}\\Deskwork\\Wallpaper\\');
  Pic := Dir + 'wallpaper.jpg';
  Ps := Dir + 'set-wallpaper.ps1';
  if not ForceDirectories(Dir) or not FileCopy(Site + '\\' + SiteValue('wallpaper', 'file'), Pic, False) then
  begin
    Failed := Failed + #13#10 + 'Wallpaper: ' + SiteValue('wallpaper', 'file') + ' is not in deskwork-site.zip, or could not go to ' + Dir;
    exit;
  end;
  if not SaveStringToFile(Ps,
    '# Deskwork Suite: the firm''s wallpaper for this person (fill the screen).' + #13#10 +
    '$k = ''HKCU:\\Control Panel\\Desktop''' + #13#10 +
    'Set-ItemProperty $k -Name Wallpaper -Value ''' + Pic + '''' + #13#10 +
    'Set-ItemProperty $k -Name WallpaperStyle -Value 10' + #13#10 +
    'Set-ItemProperty $k -Name TileWallpaper -Value 0' + #13#10 +
    'Add-Type -TypeDefinition ''using System.Runtime.InteropServices; public class DeskworkWallpaper {{ [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int SystemParametersInfo(int a, int b, string c, int d); }}''' + #13#10 +
    '[DeskworkWallpaper]::SystemParametersInfo(20, 0, ''' + Pic + ''', 3) | Out-Null' + #13#10, False) then
  begin
    Failed := Failed + #13#10 + 'Wallpaper: could not write ' + Ps;
    exit;
  end;
  Args := '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + Ps + '"';
  Key := 'SOFTWARE\\Microsoft\\Active Setup\\Installed Components\\Deskwork-Wallpaper';
  if not (RegWriteStringValue(HKLM64, Key, '', 'Deskwork wallpaper')
    and RegWriteStringValue(HKLM64, Key, 'StubPath', ExpandConstant('{{sys}}\\WindowsPowerShell\\v1.0\\powershell.exe') + ' ' + Args)
    and RegWriteStringValue(HKLM64, Key, 'Version', '1')
    and RegWriteDWordValue(HKLM64, Key, 'IsInstalled', 1)) then
    Failed := Failed + #13#10 + 'Wallpaper: could not register it for each person (Active Setup)'
  else
    Log('Wallpaper: set up for each person at sign-in (Active Setup ' + Key + ')');
  if CompareText(GetUserNameString, 'SYSTEM') = 0 then
    exit;
  if ExecAsOriginalUser(ExpandConstant('{{sys}}\\WindowsPowerShell\\v1.0\\powershell.exe'), Args, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Check('Wallpaper: for ' + GetUserNameString, Code)
  else
    Failed := Failed + #13#10 + 'Wallpaper: could not set it for ' + GetUserNameString;
end;

procedure SetUpCasvisor;
var
  Name, Path: String;
begin
  Name := SiteValue('casvisor', 'name');
  if Name = '' then
    Name := 'Casvisor';
  Path := ExpandConstant('{{commondesktop}}\\') + Name + '.url';
  if SaveStringToFile(Path, '[InternetShortcut]' + #13#10 + 'URL=' + SiteValue('casvisor', 'url') + #13#10, False) then
    Log(Format('Shortcut %s', [Path]))
  else
    Failed := Failed + #13#10 + 'Casvisor shortcut: could not write ' + Path;
end;

{{ Element is installed per user (its Windows installer has no all-users mode). Its
  installer and the firm's config.json go to Program Files; an Active Setup entry runs
  element-user.cmd once for each person at their next sign-in (again when Version rises),
  which puts config.json in their profile and installs Element for them. It also runs now
  for the person installing, unless that is the SYSTEM account (a remote deployment). }}
procedure SetUpElement(const FileName: String);
var
  Cfg, Dir, Key, Stub: String;
  Code: Integer;
begin
  Cfg := Site + '\\' + SiteValue('element', 'config');
  if not FileExists(Cfg) then
  begin
    Failed := Failed + #13#10 + 'Element: ' + SiteValue('element', 'config') + ' is not in deskwork-site.zip';
    exit;
  end;
  Dir := ExpandConstant('{{commonpf64}}\\Deskwork\\Element\\');
  if not ForceDirectories(Dir) or not FileCopy(ExpandConstant('{{tmp}}\\') + FileName, Dir + 'ElementSetup.exe', False)
    or not FileCopy(Cfg, Dir + 'config.json', False) then
  begin
    Failed := Failed + #13#10 + 'Element: could not copy its files to ' + Dir;
    exit;
  end;
  if not SaveStringToFile(Dir + 'element-user.cmd',
    '@echo off' + #13#10 +
    'rem Deskwork Suite: Element for this person, with the firm''s chat server (config.json).' + #13#10 +
    'if not exist "%APPDATA%\\Element" mkdir "%APPDATA%\\Element"' + #13#10 +
    'copy /y "' + Dir + 'config.json" "%APPDATA%\\Element\\config.json" >nul' + #13#10 +
    'rem This version is here and complete: keep it. Its installer deletes the old copy first.' + #13#10 +
    'set "E=%LOCALAPPDATA%\\element-desktop"' + #13#10 +
    'if exist "%E%\\Update.exe" if exist "%E%\\app-' + {element_app} + '\\resources\\app.asar" if exist "%E%\\app-' + {element_app} + '\\Element.exe" goto set' + #13#10 +
    '"' + Dir + 'ElementSetup.exe" --silent' + #13#10 +
    ':set' + #13#10 +
    'rem Starts with Windows, hidden in the tray, so chat notifications come without opening it (Element''s own' + #13#10 +
    'rem "Start automatically after system login" switch is this same entry, so the person can turn it off).' + #13#10 +
    'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /v Element /t REG_SZ /d "\\"%LOCALAPPDATA%\\element-desktop\\Element.exe\\" --hidden" /f >nul' + #13#10 +
    'if not exist "%E%\\Update.exe" exit /b 1' + #13#10, False) then
  begin
    Failed := Failed + #13#10 + 'Element: could not write element-user.cmd';
    exit;
  end;
  Stub := ExpandConstant('{{sys}}\\cmd.exe') + ' /c ""' + Dir + 'element-user.cmd""';
  Key := 'SOFTWARE\\Microsoft\\Active Setup\\Installed Components\\Deskwork-Element';
  if not (RegWriteStringValue(HKLM64, Key, '', 'Deskwork chat (Element)')
    and RegWriteStringValue(HKLM64, Key, 'StubPath', Stub)
    and RegWriteStringValue(HKLM64, Key, 'Version', {element_version})
    and RegWriteDWordValue(HKLM64, Key, 'IsInstalled', 1)) then
    Failed := Failed + #13#10 + 'Element: could not register it for each person (Active Setup)'
  else
    Log('Element: set up for each person at sign-in (Active Setup ' + Key + ')');
  if CompareText(GetUserNameString, 'SYSTEM') = 0 then
    exit;
  {{ An open Element locks its files, and its installer then fails half-way and waits for ever behind a
    hidden message (seen on the pilot PC, 31 Dec 2026). It starts again at the end (StartAgain). }}
  if IsOpen('Element.exe') then
  begin
    Run(ExpandConstant('{{sys}}\\taskkill.exe'), '/F /T /IM Element.exe');
    Sleep(3000);
  end;
  if ExecAsOriginalUser(ExpandConstant('{{sys}}\\cmd.exe'), '/c ""' + Dir + 'element-user.cmd""', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Check('Element: for ' + GetUserNameString, Code)
  else
    Failed := Failed + #13#10 + 'Element: could not start its installer for ' + GetUserNameString;
end;

{{ Yogurt (29 Dec, optional): meeting notes made on the computer itself (local speech models, no account, nothing
  uploaded). Its installer (electron-builder) installs per user, so as Element: the installer goes to Program Files
  and an Active Setup entry runs yogurt-user.cmd once for each person at their next sign-in (again when the version
  rises), and now for the person installing (not SYSTEM). Its connection for other AI apps (MCP) stays off, as Yogurt
  ships it: other AI apps would send what they read to their own online models. }}
procedure SetUpYogurt(const FileName: String);
var
  Dir, Key, Stub: String;
  Code: Integer;
begin
  Dir := ExpandConstant('{{commonpf64}}\\Deskwork\\Yogurt\\');
  if not ForceDirectories(Dir) or not FileCopy(ExpandConstant('{{tmp}}\\') + FileName, Dir + 'YogurtSetup.exe', False) then
  begin
    Failed := Failed + #13#10 + 'Yogurt: could not copy its installer to ' + Dir;
    exit;
  end;
  if not SaveStringToFile(Dir + 'yogurt-user.cmd',
    '@echo off' + #13#10 +
    'rem Deskwork Suite: Yogurt meeting notes for this person (installs into their own profile).' + #13#10 +
    '"' + Dir + 'YogurtSetup.exe" /S' + #13#10, False) then
  begin
    Failed := Failed + #13#10 + 'Yogurt: could not write yogurt-user.cmd';
    exit;
  end;
  Stub := ExpandConstant('{{sys}}\\cmd.exe') + ' /c ""' + Dir + 'yogurt-user.cmd""';
  Key := 'SOFTWARE\\Microsoft\\Active Setup\\Installed Components\\Deskwork-Yogurt';
  if not (RegWriteStringValue(HKLM64, Key, '', 'Deskwork meeting notes (Yogurt)')
    and RegWriteStringValue(HKLM64, Key, 'StubPath', Stub)
    and RegWriteStringValue(HKLM64, Key, 'Version', {yogurt_version})
    and RegWriteDWordValue(HKLM64, Key, 'IsInstalled', 1)) then
    Failed := Failed + #13#10 + 'Yogurt: could not register it for each person (Active Setup)'
  else
    Log('Yogurt: set up for each person at sign-in (Active Setup ' + Key + ')');
  if CompareText(GetUserNameString, 'SYSTEM') = 0 then
    exit;
  if ExecAsOriginalUser(ExpandConstant('{{sys}}\\cmd.exe'), '/c ""' + Dir + 'yogurt-user.cmd""', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Check('Yogurt: for ' + GetUserNameString, Code)
  else
    Failed := Failed + #13#10 + 'Yogurt: could not start its installer for ' + GetUserNameString;
end;

procedure SetUpTool(const Id, Name, FileName: String);
begin
  if not ToolReady(Id) then
  begin
    Log(Format('%s: skipped (not in the firm settings)', [Name]));
    Skipped := Skipped + #13#10 + Name;
    exit;
  end;
  WizardForm.StatusLabel.Caption := Format('Setting up %s...', [Name]);
  if Id = 'zerotier' then SetUpZeroTier(FileName)
  else if Id = 'rustdesk' then SetUpRustDesk(FileName)
  else if Id = 'wazuh' then SetUpWazuh(FileName)
  else if Id = 'meshcentral' then SetUpMesh
  else if Id = 'certs' then SetUpCerts
  else if Id = 'element' then SetUpElement(FileName)
  else if Id = 'yogurt' then SetUpYogurt(FileName)
  else if Id = 'casvisor' then SetUpCasvisor;
end;

{{ A silent install (/SILENT, /VERYSILENT) shows no Ready page, so the
  downloads happen here. A failed download stops the install. }}
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if Downloaded then
    exit;
  try
    GetSelected(False);
    Downloaded := True;
  except
    Result := GetExceptionMessage;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Msg: String;
  DriveOpen, ElementOpen: Boolean;
begin
  if CurStep <> ssInstall then
    exit;
  WizardForm.ProgressGauge.Style := npbstMarquee;
  DriveOpen := WizardIsComponentSelected('drivecraft') and IsOpen('DriveCraft.exe');
  ElementOpen := WizardIsComponentSelected('element') and IsOpen('Element.exe');
{chr(10).join(first)}
{chr(10).join(installs)}
{chr(10).join(after)}
  if WizardIsComponentSelected('mailcraft') then
    SetUpMailCraftProfile;
  SetUpWallpaper;
  if DriveOpen then
    StartAgain('DriveCraft', 'DriveCraft.exe', 'Programs\\DriveCraft\\DriveCraft.exe', '--autostart');
  if ElementOpen then
    StartAgain('Element', 'Element.exe', 'element-desktop\\Element.exe', '--hidden');
  WizardForm.ProgressGauge.Style := npbstNormal;
  Msg := '';
  if Failed <> '' then
    Msg := 'Some parts were not installed:' + Failed + #13#10#13#10;
  if Skipped <> '' then
    Msg := Msg + 'Skipped, because deskwork-site.zip does not set them up:' + Skipped + #13#10#13#10;
  if Msg <> '' then
    SuppressibleMsgBox(Msg + 'The log of the installer has the details.', mbError, MB_OK, IDOK);
end;
"""
    out = ROOT / "build" / "windows" / "DeskworkSuite.iss"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(script.replace("\n", "\r\n"), encoding="utf-8-sig")
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
