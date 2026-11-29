# User guide

## Discover developer tools

Open **Discover**, search by name/category/keyword, and choose a category filter if useful. Searching is offline. Use the refresh icon to read local RPM, Flatpak, and TidyLinux status, or check an individual app from its details. Switching tabs keeps your search and current results. Check for Updates is in the main menu. **Installed** shows TidyLinux-managed portable apps; Discover also shows externally managed RPM/Flatpak ownership.

For an enabled recipe, select Install, explicitly choose the provider, and choose Review Source. This may fetch provider metadata. Review the publisher, method, version/architecture, available size, authorization requirements, package dependencies or Flatpak refs, and update ownership. Approve Install only after review. No alternate provider is silently selected. Unknown installed state blocks installation; refresh after errors or external changes.

GitHub AppImages require exact asset selection, Download for review, and a separate final installation confirmation. Close reviews to cancel before proceeding. Downloads use private manager storage and are removed after successful managed installation. Configure Update Source separately if you want future manual release checks.

PackageKit may request native Polkit authorization; the whole GUI never runs as root. Flatpak requires an already configured trusted user Flathub remote. TidyLinux does not add repositories/remotes. CLI tools are used from a terminal; recognized desktop entries/managed apps offer Open, otherwise use GNOME Applications. Provider cancellation is a request, not a promise of rollback; recheck local installed state if work is interrupted. See [catalog verification](CATALOG_VERIFICATION.md).

## Portable applications

Choose **Install App** or drop a supported portable archive/AppImage onto the window. Inspection runs without executing the archive. Review the detected executables, choose the actual application rather than a helper, enter a name and optional version, and confirm. An executable label is not proof of safety. Obtain bundles from publishers you trust.

For an existing portable installation, open **Import Existing App…** from the menu. Select the folder or AppImage, review its launcher/name/warnings, and confirm Import. A verified managed copy is created; originals remain independent. **Discover in Folder…** is an explicit shallow candidate scan, not automatic home scanning. See [importing](IMPORTING.md) for limits and compatibility.

Application rows offer Launch and a menu with Details, Update, Update Source, Roll Back when available, and Uninstall. Details includes paths and update status. Installed bundles and GNOME shortcuts keep a stable managed identity across updates. Close an application before replacement, rollback, or uninstall; TidyLinux does not terminate its processes.

For a managed VS Code bundle, open **Installed → VS Code → Terminal Command…**, enter `code`, and select **Enable Command**. Close any windows from the older VS Code installation. Open a new terminal and run `command -v code` to check that it resolves to `~/.local/bin/code`. Then run `code .` from a project folder. The command uses the active managed version after updates and rollback. In Bash, `hash -r` also clears a cached path.

If the shell finds another version first, put `~/.local/bin` earlier in your shell's `PATH` and check for an alias or function with `type -a code`. TidyLinux preserves existing files and links in `~/.local/bin`; choose a different name if the desired name is already in use there. **Remove Command** removes the TidyLinux link. Uninstalling the managed app removes its link as well.

**Update…** accepts a local replacement archive. It presents review and explicit replacement confirmation. **Roll Back** restores the retained version and swaps the current version into the rollback slot. Only one previous version is retained. See [updates](UPDATES.md) for online sources and recovery.

Uninstall removes the owned bundle, retained rollback version, and verified shortcut. External settings and your original archives remain. The separate source-archive Trash action checks the historical checksum before moving an original archive. No source file is automatically deleted after installation.

Manager-owned online downloads are private temporary files. Successful online installation cleans them when safe; interrupted operations may retain them for recovery. **Cleanup** offers conservative review of eligible leftovers and downloads. See [cleanup](CLEANUP.md). It does not promise that any file is unnecessary.

Keyboard shortcuts: Ctrl+O opens an archive, Ctrl+R checks updates, Ctrl+Shift+C opens Cleanup, Ctrl+W or Ctrl+Q closes the window. Work is cancellable where supported; a blocking system call can delay cancellation.
