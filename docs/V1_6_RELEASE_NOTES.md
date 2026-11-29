# TidyLinux 1.6.1 development candidate

Managed apps now have a **Terminal Command** action in their Installed menu. Enable `code` for an existing managed VS Code bundle to run its bundled CLI from the terminal. The command keeps the shell's working directory and arguments, follows updates and rollback, and is removed when the app is uninstalled. A conflicting entry in `~/.local/bin` is preserved.

V1.6 adds **Search → Review Source → Install → Launch** through a small local developer-tool catalog. This is a development candidate; no public release, tag, commit or push is created by the development task. The prior in-progress import work is retained and verified as part of this candidate.

## What works

Discover and Installed tabs share the existing compact native window. Search filters local names, descriptions, categories and aliases without network requests. Seven category filters and clear source/ownership labels keep the catalog small. Search rows include 23 bundled brand/family logos with licensed attribution and native symbolic fallbacks for the other four entries. Icons remain offline, size-bounded and checked for external/active SVG content. There are 27 entries: 20 Fedora package recipes, Bruno with two provider choices, and six setup-only entries. See [catalog verification](CATALOG_VERIFICATION.md) for exact packages, architectures and test distinctions.

Fedora packages resolve and simulate through PackageKit before approval. The full install/dependency-update plan must be from Fedora/updates, uses signed-only policy, and is rechecked before native authorization; removals/downgrades are refused. The GUI never becomes root and never supplies a password or shell command. System package dependency conflicts need system Software/DNF, not relaxed security.

Bruno can use an existing, GPG-verified user Flathub remote, with app/runtime commits and sizes reviewed before deployment. No remote/authenticator is added. Its official GitHub AppImage route uses explicit asset selection, private bounded downloads, available SHA-256 verification, static binary architecture checks and the existing installer. Download and installation remain separate approvals. A catalog ID prevents duplicate managed registration and persists through local updates/rollback. Future online checks still require explicit source linking; no trust source is silently added.

Installed state comes from RPM, default user/system Flatpak metadata, and TidyLinux manifests. Unknown state blocks installation. Executable presence alone is not ownership proof. Managed apps offer Open; recognized native desktop entries can open through GNOME. CLI tools remain terminal tools. Native RPM/Flatpak apps are not adopted into the portable inventory, and TidyLinux rollback/uninstall does not apply to them.

## Deliberate limitations

VS Code, JetBrains Toolbox, Antigravity, JupyterLab/Notebook, Ollama and Miniforge are setup-only. V1.6 does not promise one-click VS Code, configure vendor repositories/keys, run installer scripts, create Python environments, install GPU drivers, start services, or bypass bundle/link validation. Existing supported providers are not silently substituted. A Flatpak runtime may be large and may include graphics compatibility extensions; these are reviewed native Flatpak runtime refs, not host driver installation.

No startup update checks, automatic catalog downloads, automatic cleanup/discovery, polling, telemetry, or TidyLinux daemon is added. Provider work happens on the existing worker, with operation timeouts and cancellation requests. An external package manager can complete work after cancellation; refresh local state before retrying. Provider-owned updates remain in Software/DNF/Flatpak; the existing Check for Updates action checks linked TidyLinux-managed portable apps only.

## Distribution and verification

The RPM uses Fedora's system runtimes, PackageKit/Polkit and libflatpak, includes the catalog JSON and keeps user data outside RPM ownership. Fedora 45 x86_64 is the validation host; other releases/hardware are unverified. Bruno recipes include x86_64/aarch64 metadata support, but aarch64 hardware is not claimed tested. Development RPMs remain unsigned.

Actual test counts, package paths/sizes and live provider outcomes are recorded in [catalog verification](CATALOG_VERIFICATION.md) and the completion report. Unit/GUI tests use mocked package managers and fixture AppImages. Real provider checks are separate disposable-container tests, never host package installations or CI vendor-binary execution. Hosted GitHub Actions, a real interactive Polkit agent, GNOME Shell search, accessibility and physical pointer behavior require maintainer acceptance.

## Manual acceptance before publication

1. Install the verified candidate RPM in a disposable Fedora 45 GNOME VM. Verify Discover loads from installed resources and opening/searching it makes no update/network requests.
2. Search `code`, `python`, `database`, `AI`, `docker` and `notebook`; change categories; inspect setup-only entries and verify they have no Install action.
3. Choose an uninstalled Fedora tool, inspect all proposed dependency changes, cancel once, then approve and exercise native Polkit authorization. Test denied authentication, offline metadata and an already-installed tool. Do not approve unexpected solver changes.
4. With a separately configured trusted user Flathub remote, review Bruno's ref/runtime changes and install it. Verify no new remote is added. Test a missing/untrusted remote and cancellation; recheck state after any interruption.
5. Choose Bruno's GitHub route in a separate disposable inventory/user. Select the exact architecture-indicated AppImage, cancel each approval once, then download/verify/install. Launch only after independently trusting the vendor binary. Test update/rollback/uninstall without changing original archives or other-provider applications.
6. Run existing import, local archive, AppImage, recovery, Cleanup and uninstall checks. Review both themes, compact windows, long names, keyboard navigation and a screen reader.
7. Run CI and the [maintainer draft-release process](RELEASING.md), review actual assets/checksums and publish only after explicit approval.

## Recorded provider results

- Fedora 45 PackageKit: real signed `jq` installation passed, including dependency simulation/revalidation; non-root preparation/simulation also passed without an authentication agent. Interactive Polkit prompting still needs GNOME acceptance.
- Official Bruno AppImage: real x86_64 download, digest/size/ELF validation, managed install/desktop creation, temporary cleanup and uninstall passed in disposable Fedora storage; the vendor binary was not executed.
- Bruno Flatpak: real signed-remote/ref/runtime plan resolution passed. Deployment failed at native apply_extra because bubblewrap could not open the container's read-only `/proc/sys/user/max_user_namespaces`. This is an explicit remaining platform acceptance check, not a successful install claim. No workaround weakened the sandbox.
- Automated suite at the UI/logo milestone: 204 pytest tests, 276 subtests; final verification details are reported separately.
