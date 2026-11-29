# TidyLinux

**Install clean. Stay organized.**

TidyLinux is a lightweight GNOME-native developer-tool catalog and portable application manager.

**Search apps → Review source → Install → Launch**

Search local catalog metadata, use Fedora/Flatpak installation mechanisms for supported recipes, or install compatible portable bundles into user-owned storage. It keeps reviewed application bundles in user-owned storage, creates desktop shortcuts, and helps you review updates and duplicate downloads.

## Installation

On Fedora 45, open a published version under [GitHub Releases](https://github.com/Ishank307/Tidy_Linux/releases) and download the RPM and its matching `.rpm.sha256` file from **Assets**. For version 1.6.1, run these commands from the download directory:

```bash
sha256sum -c tidylinux-1.6.1-1.fc45.noarch.rpm.sha256
sudo dnf install ./tidylinux-1.6.1-1.fc45.noarch.rpm
tidylinux
```

If a public RPM is unavailable, you can run TidyLinux from source:

```bash
sudo dnf install git python3 python3-gobject gtk4 libadwaita
git clone https://github.com/Ishank307/Tidy_Linux.git
cd Tidy_Linux
python3 scripts/run.py
```

See the [installation guide](docs/INSTALLATION.md) for local builds and source setup.

### Publish the RPM on GitHub

1. Sign in with repository write access and open the existing **TidyLinux 1.6.1** draft under [Releases](https://github.com/Ishank307/Tidy_Linux/releases).
2. Click **Edit** and verify the `v1.6.1` tag, release notes, Fedora 45 RPM, and checksum files.
3. Keep **This is a pre-release** checked for a preview. Clear it for a stable release.
4. Click **Publish release**. Users can now download the RPM from the release's **Assets**.

Drafts are visible to maintainers. GitHub Packages supports its own registry formats, so distribute the RPM through GitHub Releases. See the [maintainer publication guide](docs/RELEASING.md) for preparing future drafts.

## Screenshots

Real captures of the current GTK application with disposable fixture apps:

![Discover with local developer-tool search](docs/images/discover-light.png)
![Reviewed catalog installation source](docs/images/catalog-install-review.png)
![Main application list with manual update results](docs/images/updates-list.png)
![Native installation review](docs/images/review-light.png)
![Import Existing App review](docs/images/import-light.png)
![Explicit release asset download review](docs/images/release-download-light.png)
![Smart Cleanup duplicate review](docs/images/cleanup-review.png)

Screenshots use test data, not third-party endorsements. Compact reviews scroll; [additional dark-mode captures](docs/images) are included.

## Features

- Offline Discover search and categories across 27 curated entries.
- Signed Fedora packages through PackageKit/Polkit, and Bruno through configured user Flatpak or its official GitHub AppImage.
- Exact source/dependency/ref review and installed-state checks before approvals.

- Import existing portable folders or AppImages by verified copy, preserving originals.
- Install portable archives and AppImages with executable review and GNOME shortcuts.
- Launch and uninstall managed applications without removing external settings.
- Update from a local archive and retain one version for rollback.
- Explicitly link GitHub Releases sources, check for updates on demand, select an asset, and separately approve download and installation.
- Review SHA-256 duplicate installers, tracked archives, temporary downloads, and manually selected folders with Smart Cleanup.
- Move selected cleanup candidates to native Trash after confirmation.

No TidyLinux startup update checks, automatic cleanup, polling, telemetry, or daemon. Native PackageKit/Flatpak infrastructure remains responsible for its own transactions.

## Quick start

Open **Discover**, search a tool, choose a provider, review the source and proposed changes, then approve. Desktop apps can open through their recognized launcher; CLI tools stay terminal tools. VS Code, JetBrains, Antigravity and complex AI environments are setup-only—no fake Install buttons. See [catalog capabilities and actual test coverage](docs/CATALOG_VERIFICATION.md).

1. Open **TidyLinux** from GNOME Applications after RPM installation.
2. Choose or drop a portable archive or AppImage.
3. Review the executable, application name, and optional version; confirm installation.
4. Launch from TidyLinux or its GNOME shortcut.
5. Use **Check for Updates** in the main menu to check linked release sources.
6. Open **Cleanup** from the main menu, choose a location, Scan, review, select, and confirm Trash.

## Import Existing App

Main menu → **Import Existing App…** → choose a folder or AppImage → review → **Import**.
The original stays untouched; TidyLinux manages a separate copy. Optional discovery only
runs in a location you explicitly select. Links, system directories and unsafe bundles
are rejected. See the [import guide](docs/IMPORTING.md).

## Manual updates and Cleanup

Link a GitHub repository only after independently verifying its publisher. **Check for Updates**
fetches metadata when clicked; asset download and installation need separate approvals.
**Cleanup** scans only after you choose Scan, leaves results unchecked, and moves explicitly
confirmed selections to Trash. Neither feature runs automatically.

## Supported formats

Installation supports `.tar.gz`, `.tgz`, `.tar.xz`, `.zip`, and supported Linux AppImages. Cleanup also considers `.rpm` and `.deb` files as downloads; it does not install them or modify DNF/Flatpak installations.

Archives containing symlinks, hard links, device nodes, traversal paths, sparse files, or excessive expansion are rejected. Bundles needing unsupported links, system installation, or unavailable libraries may not work. AppImages can require FUSE or other host dependencies. Optional `squashfs-tools` enables embedded AppImage artwork inspection without executing the image.

## Security and limitations

Applications run with your normal user permissions. TidyLinux does **not** sandbox them. Archive validation, a GitHub source, and a checksum do not prove publisher authenticity. Verify sources independently. Internet update requests require explicit actions; downloading and installation require separate approvals. Cleanup never permanently deletes files, and files in Trash may still occupy storage. Some application bundles are incompatible with your system.

## Documentation

- [Catalog verification](docs/CATALOG_VERIFICATION.md) and [adding recipes](docs/ADDING_CATALOG_APPS.md)
- [V1.6 notes](docs/V1_6_RELEASE_NOTES.md)
- [Installation](docs/INSTALLATION.md), [user guide](docs/USER_GUIDE.md), and [importing](docs/IMPORTING.md)
- [Updates and rollback](docs/UPDATES.md)
- [Smart Cleanup](docs/CLEANUP.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md) and [security notes](docs/SECURITY.md)
- [Architecture](docs/ARCHITECTURE.md) and [Fedora packaging](packaging/fedora/README.md)
- [Publication guide](docs/RELEASING.md) and [V1.5 notes](docs/V1_5_RELEASE_NOTES.md)
- [V1.4 release checklist](docs/V1_4_RELEASE_CHECKLIST.md)

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md). TidyLinux code is licensed under [GPL-3.0-or-later](LICENSE). Bundled logos retain their [MIT/CC0 licenses and attribution](docs/CATALOG_ICONS.md).
