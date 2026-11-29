# Catalog sources and verification

Research date: 2026-11-24. Validation target: Fedora 45 x86_64. Catalog entries are recipes, not a claim that every program was launched or installed on every listed architecture. No package was installed on the developer host.

## Fedora package recipes

All 20 exact names below were returned by a real Fedora 45 `dnf repoquery` restricted to `fedora`/`updates`. Source-RPM metadata was also queried to construct the correct Fedora package website links. All use the same mocked/tested native PackageKit adapter; the live disposable-container installation was `jq`, not all 20 packages. CLI apps do not become fake desktop launchers.

| Application | Exact RPM name | Recipe architecture | Installation/test status |
| --- | --- | --- | --- |
| Neovim | `neovim` | x86_64 | Repo metadata + shared adapter mocks |
| Python | `python3` | x86_64 | Repo metadata + shared adapter mocks |
| Node.js | `nodejs` | x86_64 | Repo metadata + shared adapter mocks |
| Go | `golang` | x86_64 | Repo metadata + shared adapter mocks |
| Rust | `rust` | x86_64 | Repo metadata + shared adapter mocks |
| GCC | `gcc` | x86_64 | Repo metadata + shared adapter mocks |
| G++ | `gcc-c++` | x86_64 | Repo metadata + shared adapter mocks |
| CMake | `cmake` | x86_64 | Repo metadata + shared adapter mocks |
| Git | `git` | x86_64 | Repo metadata + shared adapter mocks |
| Git LFS | `git-lfs` | x86_64 | Repo metadata + shared adapter mocks |
| GitHub CLI | `gh` | x86_64 | Repo metadata + shared adapter mocks |
| curl | `curl` | x86_64 | Repo metadata + shared adapter mocks |
| ripgrep | `ripgrep` | x86_64 | Repo metadata + shared adapter mocks |
| jq | `jq` | x86_64 | Real signed PackageKit install, simulated/revalidated dependencies, RPM confirmation in disposable Fedora 45 |
| tmux | `tmux` | x86_64 | Repo metadata + shared adapter mocks |
| Podman | `podman` | x86_64 | Repo metadata + shared adapter mocks; no service enabled |
| SQLite utilities | `sqlite` | x86_64 | Repo metadata + shared adapter mocks |
| PostgreSQL client | `postgresql` | x86_64 | Repo metadata + shared adapter mocks; not server setup |
| Meld | `meld` | x86_64 | Repo metadata + shared adapter mocks |
| GIMP | `gimp` | x86_64 | Repo metadata + shared adapter mocks |

The [Fedora package index](https://packages.fedoraproject.org/) is the authoritative package catalog; per-entry source-package links live in the JSON. [PackageKit's transaction interface](https://packagekit.freedesktop.org/gtk-doc/Transaction.html) defines the native transaction/trust boundary. Root in the disposable test container exercised the real install adapter; non-root preparation/simulation also passed without an authentication agent. A physical GNOME Polkit authentication prompt is not claimed tested.

## Bruno providers

The [official Bruno downloads page](https://www.usebruno.com/downloads) publishes AppImage options and `com.usebruno.Bruno` as its Flatpak ID. The [official project repository/releases](https://github.com/usebruno/bruno/releases) supplies the GitHub API source. These establish source linkage, not independent publisher authentication.

| Provider | Recipe | Architecture metadata | Verification |
| --- | --- | --- | --- |
| GitHub AppImage | `usebruno/bruno` | x86_64, aarch64 | Real x86_64 stable AppImage download, size/SHA-256/ELF checks, managed install/shortcut, cache cleanup and uninstall passed in disposable Fedora 45; vendor binary not executed |
| User Flatpak | `flathub / com.usebruno.Bruno` | x86_64, aarch64; exact ref rechecked live | Live x86_64 plan resolution and mocked install/trust/commit-change checks passed. Real deployment was attempted but blocked by bubblewrap inside the container: `/proc/sys/user/max_user_namespaces` was read-only; apply_extra could not start. No sandbox restriction was bypassed. Full deployment needs normal GNOME/VM acceptance |

The first Flatpak plan included native runtime/graphics compatibility extensions and about 1.53 GB maximum download, illustrating why the complete plan and size are shown. V1.6 does not install host GPU drivers. Follow [libflatpak transaction documentation](https://docs.flatpak.org/en/latest/libflatpak-api-reference.html); never disable GPG verification or silently add remotes.

## Setup-only entries

| Application | Official guidance | Why Install is disabled |
| --- | --- | --- |
| Visual Studio Code | [Microsoft Linux installation](https://code.visualstudio.com/docs/setup/linux) | Official RPM repository/signing-key trust needs a separate supported flow; no unverified Flatpak substitute |
| JetBrains Toolbox | [Vendor installation guide](https://www.jetbrains.com/help/toolbox-app/installation.html) | Self-managed vendor setup/IDE lifecycle and bundle compatibility are not automated |
| Antigravity IDE | [Official downloads](https://antigravity.google/download) | Current vendor setup needs review; no legacy unsigned repository or unverified tarball recipe |
| JupyterLab / Notebook | [Project Jupyter installation](https://jupyter.org/install) | Isolated environments and notebook service management are not implemented; no system pip changes |
| Ollama | [Official Linux guidance](https://docs.ollama.com/linux) | Services, models and GPU configuration need separate review; no installer-script execution |
| Miniforge | [conda-forge project](https://github.com/conda-forge/miniforge) | Environment manager/installer-script lifecycle is not implemented |

Other requested tools are omitted rather than offered with invented recipes. Search is local and never scrapes these websites. Public release, hosted CI, other Fedora versions, native hardware compatibility and real vendor application launch remain separate acceptance checks.

## Automated and GUI evidence

The complete suite passed 204 pytest tests with 276 subtests; unittest and final package checks are reported in the completion report. X11 native smoke passed all existing workflows plus Discover search/category/provider selection, mocked package installation/progress/installed states, and fixture AppImage download/approval/managed install/uninstall. Python and VS Code logos load from bundled files; real light/dark captures are in `docs/images`. The native GUI package-manager operations are mocked; they are not evidence of a physical Polkit prompt or a vendor application's GUI launch.

The Fedora 45 RPM also passed isolated install, 1.4→1.6 upgrade, non-root installed GUI activation, catalog/resource/logo loading, removal and byte-for-byte fixture data preservation. Independent native `jq` remained installed after removing TidyLinux. No GNOME Shell search or interactive authentication result is inferred from that virtual-display check.
