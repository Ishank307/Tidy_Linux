# Security

Only install applications from publishers you trust. TidyLinux runs programs with normal user privileges and provides no sandbox. A valid archive or GitHub URL does not establish authenticity or compatibility. Never run the manager as root.

Archive inspection/extraction rejects traversal, symlinks, hard links, special files, sparse files, and excessive sizes/expansion. Managed manifests and desktop files are validated before mutation. Private manager directories, ownership checks, and a nonblocking lock protect cooperating operations. These checks are not isolation from malicious code already running as your user.

Online checks happen only after explicit action. HTTPS uses certificate verification; configured GitHub API endpoints and approved asset CDN redirects are constrained. No tokens, cookies, environment proxy credentials, or downloaded scripts are used. Downloads enforce size budgets, verify available API SHA-256 digests, and pass through archive validation. No independent signature verification is provided. Signed CDN query strings are not persisted in application metadata or included in application error messages.

Transaction journals support recovery and retain a complete previous installation. Verification failures do not authorize deleting the active bundle. Ambiguous state remains for investigation. External application settings are not managed or removed.

Cleanup requires explicit scan and selection/confirmation; manually reviewed folders need another confirmation. Changed candidates and missing retained duplicates are skipped. Native Trash may fail, and trashed data can still consume space. There is no permanent deletion fallback. Gio Trash is path-based: concurrent hostile rename/substitution races cannot be eliminated by preflight checks. Close other tools modifying the same files. Root or malicious same-user processes are outside the trust boundary.

RPM upgrades/removal own only system payload and do not run TidyLinux operations in scriptlets. Checksums verify bytes relative to the checksum file, not publisher identity. Development RPMs are unsigned; maintainers must decide release signing and distribution policy before publication.

## Existing application imports

Imports are copy-only and user initiated. Owned regular files/directories are traversed with descriptor-relative no-follow opens, filesystem/depth/count/byte limits, identity/content snapshots, streaming copying and independent copy verification. All symbolic/hard links, privileged modes and special files are rejected. Protected system paths and managed storage cannot be imported. No original-source deletion or automatic discovery occurs. Programs/desktop entries are never executed for inspection. Static architecture/interpreter diagnostics cannot establish runtime compatibility.

Import provenance is recorded in manifests without granting ownership of the original; it persists through updates. Legacy manifests remain readable. New-install journal mode rolls back uncommitted managed copies and retains committed imports. Ambiguous or corrupt recovery state is preserved. V1.5 manifests are not supported by older manager versions. See [import policy](IMPORTING.md) for remaining races, bounds and restrictions.

## Catalog and native providers

Catalog JSON has bounded typed metadata, exact package/ref/repository identifiers, public HTTPS sources and no executable commands. Search never fetches metadata. Native provider work requires explicit review, uses the existing worker, and never runs a shell or embeds passwords. PackageKit's signed-only simulations expose install/dependency-update plans from Fedora/updates; removals, downgrades and third-party dependency origins are refused, and the plan is rechecked before native Polkit authorization. No repository configuration or GPG policy is modified.

User Flatpak transactions require an enabled exact Flathub URL with GPG verification. App/runtime commits and operation sizes are reviewed and must remain unchanged at install. New remotes, authenticators and web/basic-auth flows are not supported. Flatpak's own signature verification and TLS policy remain active. Native RPM/Flatpak files are never treated as portable-manager-owned bundles. Known user Flatpak storage roots are excluded from manual import and Cleanup too.

Catalog AppImages use approved GitHub API/CDN destinations, bounded private downloads, digest/size/format checks and static ELF architecture verification. No asset is silently substituted. Catalog source linkage does not authenticate a publisher; source trust for future checks remains a separate confirmation. Provider state is rechecked to reduce duplicates; external package managers can still race with it. Hostile same-user mutation remains outside the isolation guarantees. Cancelling a native transaction may not stop an already committing package manager; refresh before retrying. No host driver or service setup is performed.

## Reporting vulnerabilities

No private security reporting address has been established. Use GitHub's private vulnerability reporting feature **if the repository offers it**, otherwise open an issue requesting a private channel without exploit details or sensitive files. Do not assume ordinary issues are confidential. Remove credentials, personal paths, and private archives from reports.
