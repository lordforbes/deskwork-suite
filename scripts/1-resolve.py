#!/usr/bin/env python3
"""Phase 1: find the latest release of each app in apps.json.

Writes build/resolved.json: for each app, its version and, for each
platform and architecture, the download URL, file name, size, and SHA-256.
The SHA-256 comes from GitHub (the `digest` of the release asset); when
GitHub has none, the script downloads the file and computes it.

Needs the GitHub CLI (`gh`), signed in or with GH_TOKEN set.

    scripts/1-resolve.py
"""
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def gh_json(path):
    out = subprocess.run(
        ["gh", "api", path], check=True, capture_output=True, text=True
    ).stdout
    return json.loads(out)


def sha256_of(url):
    h = hashlib.sha256()
    with urllib.request.urlopen(url) as r:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def latest(app):
    repo = app['repo']
    if app['id'] not in ('mailcraft', 'drivecraft'):
        return gh_json(f"repos/{repo}/releases/latest")
    # Ignore suite installers, prereleases and older builds without Deskwork.
    floor = (0, 46, 0) if app['id'] == 'mailcraft' else (0, 22, 0)
    page = 1
    candidates = {}
    while True:
        batch = gh_json(f"repos/{repo}/releases?per_page=100&page={page}")
        for release in batch:
            tag = release['tag_name']
            if release['draft'] or release['prerelease'] or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
                continue
            version = tuple(map(int, tag[1:].split('.')))
            if version >= floor:
                candidates[version] = release
        if len(batch) < 100:
            break
        page += 1
    if not candidates:
        sys.exit(f"No stable Deskwork build available for {repo}")
    return candidates[max(candidates)]


def main():
    apps = json.loads((ROOT / "apps.json").read_text())["apps"]
    resolved = []
    failed = False
    for app in apps:
        release = latest(app)
        tag = release["tag_name"]
        entry = {
            "id": app["id"],
            "name": app["name"],
            "description": app["description"],
            "repo": app["repo"],
            "app_bundle": app["app_bundle"],
            "version": tag.lstrip("v"),
            "release_url": release["html_url"],
            "macos": {},
            "windows": {},
        }
        for platform in ("macos", "windows"):
            for arch, pattern in app[platform].items():
                matches = [a for a in release["assets"] if re.match(pattern, a["name"])]
                if len(matches) != 1:
                    names = [a["name"] for a in release["assets"]]
                    print(
                        f"ERROR {app['name']} {tag}: {len(matches)} files match "
                        f"{platform}/{arch} ({pattern}). Files: {names}",
                        file=sys.stderr,
                    )
                    failed = True
                    continue
                a = matches[0]
                digest = a.get("digest") or ""
                if digest.startswith("sha256:"):
                    sha = digest.split(":", 1)[1]
                else:
                    print(f"  computing SHA-256 of {a['name']}", file=sys.stderr)
                    sha = sha256_of(a["browser_download_url"])
                entry[platform][arch] = {
                    "url": a["browser_download_url"],
                    "file": a["name"],
                    "size": a["size"],
                    "sha256": sha,
                }
        resolved.append(entry)
        print(f"{app['name']:<11} {tag:<10} {app['repo']}")
    if failed:
        sys.exit("Some downloads were not found: see the errors above.")
    out = ROOT / "build" / "resolved.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"apps": resolved}, indent=2) + "\n")
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
