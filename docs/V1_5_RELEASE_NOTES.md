# TidyLinux 1.5 development candidate

V1.5 adds explicit, copy-based import of existing portable application folders and AppImages. It is not a published GitHub Release. Ordinary users will be able to download an RPM from Releases only after the maintainer publishes the reviewed draft/assets.

## New behavior

Main menu → Import Existing App → Choose Folder/AppImage → read-only inspection → Review → Import. Review includes the original path, type, name, optional user-entered version, launcher, static architecture/interpreter diagnostics, estimated size and managed destination. Imports are independently copied and verified, receive a stable managed ID and shortcut, and use the existing inventory, launch, local/manual online update, rollback and uninstall features.

Explicit shallow discovery reviews up to 100 direct children of a selected folder. It labels uncertainty and never scans home automatically. Import inspection/copy is bounded to 12 levels, 10,000 entries and existing byte limits, with worker progress/cancellation. No version commands, install scripts, arbitrary desktop entries or source executables run during inspection.

## Safety and data preservation

Original files, permissions and shortcuts are preserved; filesystem reads can update access times. All symbolic links (including internal links), hard links, privileged modes, foreign-owned files, filesystem crossings and special files remain unsupported. Protected system paths and managed storage are excluded. Some real portable bundles will therefore be rejected. ELF architecture matches are not runtime compatibility guarantees; shared libraries are not automatically checked or installed.

Imports use the existing transaction machinery with a new-install journal mode: uncommitted candidates are rolled back, committed imports retained, corrupt state preserved. Persistent import origin/checksum prevent duplicate registration across later updates. Legacy manifests remain readable. Downgrading the manager to a version that cannot read V1.5 provenance fields is unsupported. The original-source Trash action is disabled for imports; Cleanup does not claim ownership of originals.

## Fedora distribution and releases

RPM packaging remains noarch, uses system Python/GTK/Libadwaita/PyGObject, and has no application lifecycle scriptlets or home-directory payload. Fedora 45 is the only current validation target. No other Fedora release, Atomic desktop setup, or architecture is claimed tested. RPM upgrades/removal preserve user-managed storage.

CI retains pytest/unittest, compilation, static metadata checks, X11 GUI smoke and downloadable RPM/checksum workflow artifacts. A separate manually dispatched release workflow validates an existing tag and exact reviewed commit on main, reruns checks, builds assets and creates a draft prerelease after the configured environment approval. It never publishes from pushes/PRs or automatically makes the draft public. See [publication steps](RELEASING.md).

## Installation

After actual publication, download the Fedora 45 RPM, `SHA256SUMS` and accompanying notes from the [project Releases page](https://github.com/Ishank307/Tidy_Linux/releases). Run `sha256sum -c SHA256SUMS` with all listed files present, install the local RPM through DNF, and launch TidyLinux from GNOME Applications or `tidylinux`. Current development RPMs are unsigned; checksums alone do not prove authenticity. See [installation](INSTALLATION.md).

## Verification and remaining acceptance

Executed test results and actual artifact paths are reported in the implementation completion report. New offline fixtures cover import, launch, original preservation, duplicate prevention, provenance persistence, update/rollback/uninstall, permissions, bounded discovery, cancellation, modified sources, links/special files, copy failures, desktop failures, and interruption at transaction sync boundaries. Release-preparation tests verify tag/version/architecture/distribution gates and checksums of final prepared files.

Native smoke includes import menu opening with no scan, worker inspection, launcher review, light/dark layouts, approval, copy, success feedback, inventory, fixture launch and uninstall preserving the original. Physical pointer interactions, real GNOME Shell search, accessibility, real vendor compatibility, live GitHub updates, actual hosted Actions runs, signing decisions and public release publication still require maintainer acceptance.

Use a disposable Fedora account/VM to import a trusted test folder and AppImage, cancel inspection/import, confirm originals are unchanged, launch the managed copy, update and roll back, then uninstall it. Verify no startup scan/network requests. Test long names and small windows with both themes and keyboard/screen-reader navigation. Follow [import restrictions](IMPORTING.md) and [security notes](SECURITY.md).
