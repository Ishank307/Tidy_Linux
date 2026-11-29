"""Strict manifests and an XDG-scoped inventory. Unknown files are never removed."""
from contextlib import contextmanager
from dataclasses import dataclass, fields
from pathlib import Path
import fcntl
import json
import os
import re
import stat

from .archive import safe_relative
from .models import AppRecord, TidyError

ID_PATTERN = re.compile(r"tidylinux-[0-9a-f]{32}\Z")


@dataclass(frozen=True)
class Paths:
    data: Path

    @classmethod
    def default(cls):
        base = os.environ.get("XDG_DATA_HOME", "")
        return cls(Path(base) if base and Path(base).is_absolute() else Path.home() / ".local/share")

    @property
    def root(self):
        return self.data / "tidylinux"

    @property
    def apps(self):
        return self.root / "apps"

    @property
    def staging(self):
        return self.root / "staging"

    @property
    def desktops(self):
        return self.data / "applications"

    @property
    def rollback(self):
        return self.root / "rollback"

    @property
    def transactions(self):
        return self.root / "transactions"

    @property
    def sources(self):
        return self.root / "sources"

    @property
    def downloads(self):
        return self.root / "downloads"

    def prepare(self):
        if not self.data.is_absolute():
            raise TidyError("XDG data directory must be absolute.")
        for path in (self.root, self.apps, self.staging, self.desktops, self.rollback, self.transactions,
                     self.sources, self.downloads):
            if path.is_symlink():
                raise TidyError(f"Managed directory is a symbolic link: {path}")
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not path.is_dir() or path.stat().st_uid != os.getuid():
                raise TidyError(f"Managed directory is not owned by this user: {path}")
        for path in (self.root, self.apps, self.staging, self.rollback, self.transactions, self.sources, self.downloads):
            if stat.S_IMODE(path.stat().st_mode) & 0o077:
                raise TidyError(f"Managed directory must be private (mode 0700): {path}")

    @contextmanager
    def locked(self, *, wait=False):
        self.prepare()
        descriptor = os.open(self.root / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise TidyError("Another TidyLinux operation is in progress. Try again shortly.") from exc
            yield
        finally:
            os.close(descriptor)


class Registry:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.rollback_ids: set[str] = set()
        self.rollback_versions: dict[str, AppRecord] = {}
        self.update_sources: dict[str, str] = {}

    def load(self, directory: Path, *, app_id: str | None = None) -> AppRecord:
        try:
            identity = app_id or directory.name
            canonical = self.paths.apps / identity
            stored = (directory == self.paths.rollback / identity or
                      (directory.parent.parent == self.paths.transactions and
                       re.fullmatch(r"change-[0-9a-f]{32}", directory.parent.name) and
                       directory.name in {"new", "old", "retained"}))
            if (not ID_PATTERN.fullmatch(identity) or directory.is_symlink()
                    or (directory != canonical and not (app_id and stored))):
                raise ValueError("invalid managed directory")
            manifest = directory / "manifest.json"
            metadata = manifest.lstat()
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                    or metadata.st_size > 65536 or directory.stat().st_uid != os.getuid()):
                raise ValueError("invalid manifest file")
            raw = json.loads(manifest.read_text(encoding="utf-8"))
            allowed = {f.name for f in fields(AppRecord)}
            required = allowed - {"source_kind", "import_origin", "import_checksum", "catalog_id"}
            if not isinstance(raw, dict) or not required <= set(raw) <= allowed:
                raise ValueError("invalid manifest fields")
            record = AppRecord(**raw)
            if (not isinstance(record.import_origin, str) or not isinstance(record.import_checksum, str)
                    or (bool(record.import_origin) != bool(record.import_checksum))
                    or (record.import_origin and (not Path(record.import_origin).is_absolute()
                        or not re.fullmatch(r"[0-9a-f]{64}", record.import_checksum)))):
                raise ValueError("invalid import origin")
            if not isinstance(record.catalog_id, str) or (record.catalog_id and not re.fullmatch(r"[a-z][a-z0-9-]{1,60}", record.catalog_id)):
                raise ValueError("invalid catalog identity")
            if record.source_kind not in {"archive", "import-directory", "import-appimage"}:
                raise ValueError("invalid source provenance")
            strings = ("app_id", "name", "version", "install_dir", "executable", "source", "checksum", "installed_at", "desktop_path", "desktop_checksum")
            if any(not isinstance(getattr(record, key), str) for key in strings):
                raise ValueError("invalid manifest value types")
            if type(record.schema) is not int or record.schema != 1 or record.app_id != identity:
                raise ValueError("unsupported manifest version or ID")
            if (not record.name.strip() or len(record.name) > 200 or len(record.version) > 100
                    or any(ord(c) < 32 for c in record.name + record.version)):
                raise ValueError("invalid application name or version")
            if any(type(v) is not int or v < 0 for v in (record.source_size, record.installed_size)):
                raise ValueError("invalid size")
            if not re.fullmatch(r"[a-f0-9]{64}", record.checksum) or not re.fullmatch(r"[a-f0-9]{64}", record.desktop_checksum):
                raise ValueError("invalid checksum")
            payload = canonical / "payload"
            if record.install_dir != str(payload) or (directory / "payload").is_symlink():
                raise ValueError("invalid installation path")
            relative = safe_relative(record.executable)
            if relative != record.executable:
                raise ValueError("noncanonical executable path")
            if record.desktop_path != str(self.paths.desktops / f"{record.app_id}.desktop"):
                raise ValueError("invalid desktop path")
            if record.icon is not None:
                if not isinstance(record.icon, str) or not Path(record.icon).is_relative_to(payload):
                    raise ValueError("invalid icon path")
                icon_relative = str(Path(record.icon).relative_to(payload))
                if safe_relative(icon_relative) != icon_relative:
                    raise ValueError("invalid icon path")
            return record
        except (OSError, ValueError, TypeError, KeyError, TidyError) as exc:
            raise TidyError(f"Cannot load {directory.name}: {exc}") from exc

    def inventory(self) -> tuple[list[AppRecord], list[str]]:
        with self.paths.locked():
            return self._inventory()

    def _inventory(self) -> tuple[list[AppRecord], list[str]]:
        from .transactions import recover_transactions
        records, warnings = [], recover_transactions(self.paths)
        self.rollback_ids = set()
        self.rollback_versions = {}
        self.update_sources = {}
        if any(self.paths.downloads.iterdir()):
            warnings.append(f"Temporary update downloads remain in {self.paths.downloads}. "
                            "They were preserved; no network request or installation was started.")
        # Inspect under the mutation lock so an active operation is not reported
        # as crash debris. Never delete interrupted-operation data automatically.
        if any(self.paths.staging.iterdir()):
            warnings.append(f"Interrupted-operation files remain in {self.paths.staging}. "
                            "Close all TidyLinux instances before inspecting them; no files were removed.")
        for directory in sorted(self.paths.apps.iterdir()):
            if not ID_PATTERN.fullmatch(directory.name):
                warnings.append(f"Unrecognized item left untouched: {directory.name}")
                continue
            try:
                record = self.load(directory)
                records.append(record)
                from .sources import SourceStore
                try:
                    pending = self.paths.sources / f"{record.app_id}.json.pending"
                    if pending.exists() or pending.is_symlink():
                        warnings.append(f"{record.name}: interrupted source metadata remains at {pending}; it was preserved.")
                    source = SourceStore(self.paths).read(record)
                    if source:
                        self.update_sources[record.app_id] = source
                except (OSError, ValueError, TidyError) as exc:
                    warnings.append(f"{record.name}: update source unavailable: {exc}")
                if any((directory / name).exists() or (directory / name).is_symlink()
                       for name in ("desktop.backup.pending", "rollback.json.pending")):
                    warnings.append(f"{record.name}: interrupted backup metadata remains in {directory}; "
                                    "close all instances before inspecting it. The active installation was preserved.")
                if not Path(record.install_dir).is_dir():
                    warnings.append(f"{record.name}: installation directory is missing.")
                backup = self.paths.rollback / record.app_id
                if backup.exists() or backup.is_symlink():
                    from .transactions import validate_version
                    try:
                        previous = validate_version(self.paths, backup, record.app_id)
                        self.rollback_ids.add(record.app_id)
                        self.rollback_versions[record.app_id] = previous
                    except (OSError, ValueError, TidyError) as exc:
                        warnings.append(f"{record.name}: rollback is unavailable; retained files were preserved: {exc}")
            except TidyError as exc:
                warnings.append(str(exc))
        return sorted(records, key=lambda r: r.name.casefold()), warnings


def external_app_storage(paths: Paths):
    """Known user Flatpak stores are external ownership, never portable debris."""
    return { (paths.data / "flatpak").resolve(), (Path.home() / ".local/share/flatpak").resolve() }
