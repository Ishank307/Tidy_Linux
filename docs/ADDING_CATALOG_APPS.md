# Adding catalog applications

The catalog is local JSON at `src/tidylinux/catalog/apps.json`. It contains no commands, scripts, installers or credentials. `catalog/__init__.py` validates bounded metadata and implements offline case-insensitive name/category/keyword search. `catalog/providers.py` holds typed native adapters; `catalog/service.py` enforces state and approval gates; `catalog/ui.py` uses native review dialogs. Adding an entry to an existing provider does not require changing the UI.

Each entry needs a stable lowercase ID, name, description, one existing category, keywords/aliases, publisher, HTTPS official website, supported architecture list, `icon` (local SVG basename or empty), `desktop_id` (empty for CLI tools), note, and zero or more recipes. An empty recipes list means **setup instructions only**, never an Install button. Do not put shell fragments, executables, command flags or arbitrary URLs in recipe targets.

## Supported recipe types

- `dnf`: an exact package name, with source `https://packages.fedoraproject.org/`. Resolve and simulate through PackageKit. Requested packages and all proposed dependencies must be from `fedora` or `updates`, for the host/noarch architecture, and only install/update operations are accepted. Signed-only flags remain enabled. Review the full dependency plan; re-simulate before native Polkit authorization. Never add repos or loosen trust to support an app.
- `flatpak`: an exact reverse-DNS app ID, with source `https://dl.flathub.org/repo/`. Only an existing enabled user `flathub` remote with that URL and GPG verification is accepted. Resolve exact app/runtime commits into a review plan without deployment, then require the same plan at installation. New remotes, authenticators and interactive web/basic authentication are refused. Do not confuse community packaging with publisher endorsement.
- `github`: a fixed `OWNER/REPOSITORY` and matching `https://github.com/OWNER/REPOSITORY`. Currently only architecture-indicated Linux AppImages from stable GitHub releases are offered. Publisher linkage must be independently verified. Reuse bounded HTTPS/API/CDN download protections, digests, archive inspection and managed installation. No silent asset choice, source trust linking, or provider fallback.

Vendor tarballs, arbitrary RPM downloads, system pip, Conda, GPU drivers, services and repository setup are not catalog providers in V1.6. Preserve existing archive/internal-link restrictions. A website-only entry is preferable to a recipe that usually fails or has unclear trust.

## Verification before enabling Install

1. Read the publisher's current official installation guidance. Record the URL and date in [catalog verification](CATALOG_VERIFICATION.md). Confirm that the distribution really supports the stated architectures.
2. For Fedora packages, query actual supported Fedora repository metadata, including the source package name for the website link. Do not infer an RPM name from an executable. A typical read-only verification command is `dnf repoquery --available --repo=fedora --repo=updates PACKAGE_NAME`; the final argument is an explicit placeholder.
3. For Flatpak, verify the exact ID through the publisher/Flathub, the remote URL/signature policy, and actual architecture/ref availability. For GitHub, verify the official project-to-repository link and current API asset metadata, then check the binary architecture and format after downloading.
4. Exercise one real installation in a disposable authorized environment, without executing untrusted vendor binaries in CI. Test shared-provider failure, trust, source change, duplicate, cancellation and timeout boundaries using mocks in unit tests.
5. Run `python3 scripts/check_catalog.py`, the full test suite, native GUI smoke, RPM build/verification, and documentation/workflow checks. Verify that `apps.json` is present in the installed RPM and loads outside a source checkout.
6. In the PR, distinguish repository/metadata verification, mocked behavior, actual install/deploy, actual launch, hardware/Polkit checks, and untested architectures. A successful shared-provider test does not mean every app was individually installed.

Do not add new user-supplied catalog loading or arbitrary command execution to make a recipe work. Catalog updates remain code-reviewed repository changes, not background downloads.

## Icons

Use the `icon` field for a bundled SVG basename, or an empty string for a native symbolic fallback. Follow [icon attribution and validation](CATALOG_ICONS.md); preserve original license texts and record exact source checksums. Never put a remote image URL in this field. Check legibility in both themes and add a native GUI assertion that the expected logo loads from installed resources.
