# Architecture

A single Python package uses system PyGObject, GTK4, and Libadwaita. No daemon or scheduler is present.

```mermaid
flowchart TD
  UI[app.py / window.py] --> Worker[Single worker executor]
  UI --> Catalog[catalog: local data/search/Discover]
  Catalog --> Worker
  Worker --> Providers[PackageKit / libflatpak / GitHub portable]
  Worker --> Archive[archive.py / appimage.py]
  Worker --> Importer[importer.py / import_ui.py]
  Importer --> Transactions
  Worker --> Installer[installer.py]
  Installer --> Registry[registry.py: XDG manifests and lock]
  Installer --> Transactions[transactions.py: journal and recovery]
  Installer --> Desktop[desktop.py / launchers.py]
  Worker --> Updates[update_ui.py / updates.py / sources.py]
  Worker --> Cleanup[cleanup_ui.py / cleanup.py]
```

The window submits blocking work to one executor and marshals results/progress to the GTK main thread. User actions authorize checks, downloads, installation, scanning, and Trash independently. Constructing the update provider performs no requests.

Archive inspection enforces path/type/size bounds before extraction; installation rechecks the source snapshot. AppImage inspection does not execute the image. Manifests record identity, source checksum, paths, and desktop ownership. Desktop output escapes command arguments and validates ownership before replacement/removal.

`Paths` keeps managed state beneath `$XDG_DATA_HOME/tidylinux` (default `~/.local/share/tidylinux`); managed shortcuts use `$XDG_DATA_HOME/applications`. Private managed directories reject unsafe ownership/modes and symlink substitutions. A nonblocking filesystem lock serializes operations. Journaled updates retain a complete rollback bundle; recovery preserves ambiguous state.

`importer.py` provides explicit bounded inspection, shallow discovery, descriptor-relative no-follow copying, static ELF/interpreter diagnostics, snapshot checks and duplicate-origin checks. `import_ui.py` uses native pickers and reuses the existing installation review. A schema-2 creation journal (no old bundle) reuses sealing, publication and recovery; replacement journals remain schema 1. Manifests add optional source-kind and persistent import-origin/checksum fields with legacy defaults. Import originals are independent, not cleanup-owned.

Online downloads use constrained HTTPS GitHub endpoints, bounded reads, and checksum/archive validation. Source metadata is separate from bundle snapshots. Cleanup reuses manifests, download markers, and locks; it only proposes candidates and uses native Trash after explicit approval. It does not replace transaction recovery.

The catalog uses bounded local JSON plus typed recipes, with no command fields or automatic metadata refresh. Local provider inventory is separate from explicit preparation/download/install operations. PackageKit resolves/simulates trusted Fedora dependency plans and requests Polkit only after approval. libflatpak resolves pinned app/runtime changes and refuses new remotes. GitHub downloads reuse API/CDN/archive protections and the managed installer. Optional `catalog_id` fields survive updates/rollback and prevent duplicate managed registrations. `cancellation.py` connects active operation cancellation to Gio; operation-deadline timers only cancel already requested work and never initiate requests.

RPM packaging owns system code, `/usr/bin/tidylinux`, desktop/icon/AppStream files, and packaged documentation only. It has no user-data scriptlets. `src/tidylinux/__init__.py` is the authoritative version; setuptools reads it dynamically, and source archive creation verifies the spec and AppStream agree.
