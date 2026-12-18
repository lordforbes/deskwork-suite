#!/usr/bin/env bash
# Phase 2: the macOS installer package (.pkg) for one processor.
#
#   scripts/2-build-macos.sh arm64     # Apple silicon
#   scripts/2-build-macos.sh x64       # Intel
#
# Reads build/resolved.json (phase 1). For each app it downloads the macOS
# file of the release, checks its SHA-256, takes the .app out of the .dmg or
# .zip, and makes a component package that installs it in /Applications.
# Then productbuild joins them in one package. Each app is a choice: in
# Installer, "Customise" shows a check box for each app, all on by default.
#
# Writes build/DeskworkSuite-<version>-macos-<arch>.pkg. Runs only on macOS
# (hdiutil, pkgbuild, productbuild). The package has no Developer ID
# signature: macOS asks the user to allow it once (System Settings >
# Privacy & Security > Open Anyway). The apps inside keep the signatures
# of their projects.
set -euo pipefail

arch=${1:?"Give the processor: arm64 or x64."}
case "$arch" in
  arm64) host_arch=arm64 ;;
  x64) host_arch=x86_64 ;;
  *) echo "The processor must be arm64 or x64." >&2; exit 1 ;;
esac

root=$(cd "$(dirname "$0")/.." && pwd)
resolved="$root/build/resolved.json"
[ -f "$resolved" ] || { echo "Run scripts/1-resolve.py first." >&2; exit 1; }
suite_version=${SUITE_VERSION:-$(date -u +%Y.%m.%d)}

work="$root/build/macos-$arch"
rm -rf "$work"
mkdir -p "$work/downloads" "$work/payload" "$work/packages" "$work/resources"

# One line per app: id, name, version, bundle, file, url, sha256, description.
python3 - "$resolved" "$arch" > "$work/apps.tsv" <<'EOF'
import json, sys
data = json.load(open(sys.argv[1]))
arch = sys.argv[2]
for app in data["apps"]:
    mac = app["macos"]
    asset = mac.get("universal") or mac.get(arch)
    if not asset:
        sys.exit(f"{app['name']} has no macOS download for {arch}.")
    print("\t".join([app["id"], app["name"], app["version"], app["app_bundle"],
                     asset["file"], asset["url"], asset["sha256"], app["description"]]))
EOF

choices=""
outline=""
welcome_rows=""
while IFS=$'\t' read -r id name version bundle file url sha description; do
  echo "== $name $version ($file)"
  curl -fsSL --retry 3 -o "$work/downloads/$file" "$url"
  echo "$sha  $work/downloads/$file" | shasum -a 256 -c - >/dev/null \
    || { echo "SHA-256 of $file does not match the release." >&2; exit 1; }

  # Take the .app out of the download.
  extract="$work/extract-$id"
  mkdir -p "$extract"
  case "$file" in
    *.dmg)
      mnt="$work/mnt-$id"
      mkdir -p "$mnt"
      hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$mnt" \
        "$work/downloads/$file" >/dev/null
      app_path=$(find "$mnt" -maxdepth 2 -name "$bundle" -type d | head -n 1)
      [ -n "$app_path" ] || { hdiutil detach "$mnt" >/dev/null; echo "$bundle is not in $file." >&2; exit 1; }
      ditto "$app_path" "$extract/$bundle"
      hdiutil detach "$mnt" >/dev/null
      ;;
    *.zip)
      ditto -x -k "$work/downloads/$file" "$extract"
      app_path=$(find "$extract" -maxdepth 3 -name "$bundle" -type d | head -n 1)
      [ -n "$app_path" ] || { echo "$bundle is not in $file." >&2; exit 1; }
      [ "$app_path" = "$extract/$bundle" ] || mv "$app_path" "$extract/$bundle"
      ;;
    *) echo "Unknown file type: $file" >&2; exit 1 ;;
  esac
  # Extended attributes from the disk image (for example a quarantine flag)
  # must not go into the package: codesign refuses them as "detritus".
  xattr -cr "$extract/$bundle"
  codesign --verify --deep --strict "$extract/$bundle" \
    || { echo "The signature of $bundle is not valid." >&2; exit 1; }
  team=$(codesign -dv "$extract/$bundle" 2>&1 | sed -n 's/^TeamIdentifier=//p')
  if [ "$team" = "not set" ] || [ -z "$team" ]; then
    echo "   $bundle: ad-hoc signature (no Developer ID)"
  else
    echo "   $bundle: Developer ID signature, team $team"
  fi

  # A component package that installs the app in /Applications. Not
  # relocatable: Installer must not "update" a copy of the app elsewhere.
  payload="$work/payload/$id"
  mkdir -p "$payload"
  ditto "$extract/$bundle" "$payload/$bundle"
  pkgbuild --analyze --root "$payload" "$work/$id.plist" >/dev/null
  plutil -replace 0.BundleIsRelocatable -bool NO "$work/$id.plist"
  pkgbuild --root "$payload" --component-plist "$work/$id.plist" \
    --install-location /Applications \
    --identifier "io.github.lordforbes.deskworksuite.$id" \
    --version "$version" "$work/packages/$id.pkg" >/dev/null

  choices+="  <choice id=\"$id\" visible=\"true\" start_selected=\"true\" title=\"$name $version\" description=\"$description\">
    <pkg-ref id=\"io.github.lordforbes.deskworksuite.$id\"/>
  </choice>
  <pkg-ref id=\"io.github.lordforbes.deskworksuite.$id\" version=\"$version\" onConclusion=\"none\">$id.pkg</pkg-ref>
"
  outline+="    <line choice=\"$id\"/>
"
  welcome_rows+="<tr><td><b>$name</b></td><td>$version</td><td>$description</td></tr>"
done < "$work/apps.tsv"

cat > "$work/resources/welcome.html" <<EOF
<html><body style="font-family: -apple-system, Helvetica; font-size: 13px">
<h2>Deskwork Suite $suite_version</h2>
<p>This package installs these open source apps in your Applications folder:</p>
<table cellpadding="4">$welcome_rows</table>
<p>To install only some of them, select <b>Customise</b> on the Installation Type page.</p>
<p>MailCraft includes Deskwork sign-in and gets updates from lordforbes/deskwork-suite. DriveCraft comes from lordforbes/drivecraft and includes the Deskwork account. An app that is already installed is replaced by this version.</p>
</body></html>
EOF

cat > "$work/distribution.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>Deskwork Suite</title>
  <welcome file="welcome.html" mime-type="text/html"/>
  <options customize="allow" require-scripts="false" hostArchitectures="$host_arch"/>
  <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
  <os-version min="11.0"/>
  <choices-outline>
$outline  </choices-outline>
$choices</installer-gui-script>
EOF

out="$root/build/DeskworkSuite-$suite_version-macos-$arch.pkg"
productbuild --distribution "$work/distribution.xml" \
  --package-path "$work/packages" --resources "$work/resources" "$out"
echo "wrote $out ($(du -h "$out" | cut -f1))"
