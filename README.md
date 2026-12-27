# Deskwork Suite

One place for the firm's builds of Deskwork's desktop apps. Download them from
[Releases](https://github.com/lordforbes/deskwork-suite/releases).

| App | What it is | Release tags |
|---|---|---|
| **MailCraft (Deskwork)** | [lordforbes/mailcraft](https://github.com/lordforbes/mailcraft) with "Sign in with Deskwork" built in: one firm sign-in for mail, calendars, contacts and matters. It takes its updates from this repository only. | `v0.46.0`, `v0.47.0` … |
| **DriveCraft** | [lordforbes/drivecraft](https://github.com/lordforbes/drivecraft), with the Deskwork account for the firm drive. | its own releases |
| **DeckCraft** | Presentations from storytold/deckcraft. | upstream releases |
| **GridCraft** | Spreadsheets from storytold/gridcraft. | upstream releases |
| **PdfCraft** | PDF reader and editor from storytold/pdfcraft. | upstream releases |
| **NoteCraft** | Notebooks from AlienTechSoftware/notecraft. | upstream releases |
| **WordCraft** | Word processing (.docx) from storytold/wordcraft. | upstream releases |

The builds are not code-signed yet. On first opening, macOS asks to "Open Anyway"
(System Settings › Privacy & Security), and Windows SmartScreen asks to "Run anyway".

## Making a MailCraft release

Actions › **MailCraft** › Run workflow, with the fork's branch, tag or commit (default `main`).
It builds macOS (universal) and Windows (x64, ARM64), signs `SHA256SUMS.txt` with the firm's
update key and publishes `v<version>`. A version can be released once: for a new release, set the
fork's version first (`cargo xtask version set X.Y.Z`).

Settings are this repository's variables (`MAILCRAFT_DESKWORK_*`, `MAILCRAFT_UPDATE_REPO`,
`MAILCRAFT_UPDATE_PUBKEY`) and its secret `MAILCRAFT_UPDATE_KEY`, the secret half of the firm's
minisign key. Lose that key and the copies already installed take no more updates until a new
build is installed by hand, so keep a copy somewhere safe.

## Making the suite installer

After MailCraft and DriveCraft have stable Deskwork releases, run Actions › **Deskwork installer**
on `main`. It resolves all seven apps and the Windows remote-access tools, builds Apple silicon and Intel macOS packages and a Windows
installer, and checks installation before publishing. Select **Customise** on macOS or choose
components on Windows to install a subset. Windows downloads only the selected apps and checks
their SHA-256 hashes.

Suite tags use four numbers (`v2026.12.18.1`); MailCraft app releases use three (`v0.46.0`).
The release resolver ignores suite installers when selecting a MailCraft update and requires
DriveCraft 0.22.0 or newer. Automatic scheduling remains off until the first native suite build
has passed its installation checks.

## Windows: remote access and management

On Windows the suite installer also sets up the firm's remote-access tools. It needs administrator
rights, because they are Windows services.

| Tool | What the installer does |
|---|---|
| **ZeroTier One** | Installs it and joins the firm's network, taking the network's DNS for the firm's own domain. Approve the new PC on the network afterwards. |
| **RustDesk** | Installs it and sets the firm's RustDesk server and key. |
| **MeshCentral agent** | Installs the agent for the firm's device group (the agent file comes in `deskwork-site.zip`). An agent already on the PC, from any group, is removed first. |
| **Wazuh agent** | Installs the agent, reporting to the firm's Wazuh manager. |
| **Element** | Team chat and video calls (Element Call is built in), set to the firm's chat server. Element installs for each person: it is set up for the person installing now, and for everyone else at their next sign-in. It starts with Windows, hidden in the tray, so chat notifications arrive without opening it (Element's own "Start automatically after system login" switch turns that off). Also in the "Office apps only" type. |
| **Casvisor** | Has no client (it runs in the browser): a desktop shortcut to the firm's Casvisor. |
| **Firm certificates** | Trusts the firm's own certificate authorities. |
| **MailCraft's firm profile** | When MailCraft is chosen and the firm's settings have one: the firm's name, logo and colour for MailCraft (its organisation profile, `%ProgramData%\MailCraft\policies.json`, which only administrators may change). Each person may still pick another colour. |
| **Firm wallpaper** | When the firm's settings have one: each person's starting desktop, set at their first sign-in after the install (and at once for whoever installs). They may change it; a later install does not set it again. |

The firm's settings are **not in this repository**. They come in `deskwork-site.zip`, which the firm
makes privately: put it in the same folder as `DeskworkSuite-<version>-windows-setup.exe` (or pass
`/SITE=<zip or folder>`). Without it, the installer unticks these tools and installs only the office
apps. The settings file, `site.ini`, is described at the top of `scripts/3-gen-windows.py`.

Silent install, for example from a deployment tool:

```
DeskworkSuite-<version>-windows-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TYPE=full
```

## Checking a MailCraft download

Download `SHA256SUMS.txt` and `SHA256SUMS.txt.minisig` with the installer. The firm's public
update key is [keys/mailcraft-update.pub](keys/mailcraft-update.pub), also embedded in the builds.
With minisign installed, verify the manifest before checking the download's SHA-256:

```sh
minisign -V -p keys/mailcraft-update.pub -m SHA256SUMS.txt -x SHA256SUMS.txt.minisig
```

The trusted comment must name the release, for example `MailCraft v0.46.0`. The private
signing key remains outside the repository.
