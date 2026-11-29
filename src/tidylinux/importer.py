"""Explicit, copy-only import of owned portable bundles; never executes sources.

All links remain unsupported. Descriptor-relative traversal pins source ancestors;
content/identity snapshots are compared before, during and after copying.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import platform
import shutil
import stat
import uuid

from .archive import appimage_type, check_cancel, executable_kind, icon_priority, safe_relative
from .appimage import install_icon
from .desktop import desktop_content, digest, verify_desktop
from .installer import fsync_file
from .launchers import helper_reason
from .models import AppRecord, Candidate, Inspection, TidyError
from .registry import Registry, external_app_storage
from .transactions import Replacement, atomic_write, move, require_recovered, seal, sync

MAX_DEPTH = 12
MAX_ENTRIES = 10000


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def owned(info, device=None):
    if (info.st_uid != os.getuid() or (device is not None and info.st_dev != device)
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)
            or info.st_mode & (stat.S_ISUID | stat.S_ISGID)):
        raise TidyError('Unowned files, links, filesystem crossings, special files and privileged modes are unsupported.')


def architecture(header):
    if len(header) < 20 or header[:4] != b'\x7fELF' or header[5] not in (1, 2):
        return None
    return {62: 'x86_64', 183: 'aarch64', 3: 'i686'}.get(int.from_bytes(header[18:20], 'little' if header[5] == 1 else 'big'))


def diagnostics(header):
    arch = architecture(header)
    host = {'amd64': 'x86_64', 'arm64': 'aarch64', 'i386': 'i686'}.get(platform.machine().lower(), platform.machine().lower())
    messages = [f'ELF architecture: {arch or "unknown"}. Matching architecture does not verify libraries or compatibility.']
    if arch and arch != host:
        messages.append(f'Architecture mismatch: host is {host}; selected file is {arch}.')
    if header.startswith(b'#!'):
        line = header.split(b'\n', 1)[0][2:].decode('utf-8', 'replace').strip()
        parts = line.split()
        if not parts or not parts[0].startswith('/') or not os.access(parts[0], os.X_OK):
            messages.append('Script interpreter is missing or cannot be validated.')
        elif parts[0] == '/usr/bin/env':
            if len(parts) != 2 or parts[1].startswith('-') or not shutil.which(parts[1]):
                messages.append('env interpreter command cannot be validated statically.')
    return ' '.join(messages)


@dataclass(frozen=True)
class Entry:
    relative: str
    metadata: tuple
    checksum: str | None
    header: bytes = b''


@dataclass(frozen=True)
class ImportReview:
    inspection: Inspection
    snapshot: tuple[Entry, ...]
    kind: str
    warnings: str


class Importer:
    def __init__(self, installer):
        self.installer = installer
        self.paths = installer.paths
        self.limits = installer.limits

    def authorize(self, source):
        source = Path(source).expanduser().absolute()
        if source.resolve() != source:
            raise TidyError('Select a canonical path without symlinks.')
        # Imports are user data, never system installations or a whole home.
        protected = [Path(p) for p in ('/usr', '/bin', '/sbin', '/lib', '/lib64', '/etc', '/var', '/proc', '/sys', '/dev', '/boot', '/opt', '/root', '/run')]
        protected += [Path.home(), self.paths.root.resolve(), *external_app_storage(self.paths)]
        for path in protected:
            if source == path or path.is_relative_to(source) or (source.is_relative_to(path) and path != Path.home()):
                raise TidyError('System paths, managed storage and broad ancestor directories cannot be imported.')
        owned(source.lstat())
        return source

    def walk(self, source, cancel=None, destination=None, progress=None):
        root_info = source.lstat()
        owned(root_info)
        entries, total = [], 0
        def visit(parent_fd, name, relative, depth):
            nonlocal total
            check_cancel(cancel)
            if depth > MAX_DEPTH or len(entries) >= min(MAX_ENTRIES, self.limits.entries):
                raise TidyError('Import exceeds the directory depth or entry limit.')
            before = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            owned(before, root_info.st_dev)
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK |
                         (os.O_DIRECTORY if stat.S_ISDIR(before.st_mode) else 0), dir_fd=parent_fd)
            try:
                if identity(os.fstat(fd)) != identity(before):
                    raise TidyError('Source changed during inspection.')
                if stat.S_ISDIR(before.st_mode):
                    entries.append(Entry(relative, identity(before), None))
                    if destination is not None and relative:
                        (destination / relative).mkdir(mode=0o700)
                    # Bound names before materializing an enormous directory.
                    names = []
                    with os.scandir(fd) as children:
                        for child in children:
                            check_cancel(cancel)
                            names.append(child.name)
                            if len(names) + len(entries) > min(MAX_ENTRIES, self.limits.entries):
                                raise TidyError('Import exceeds the entry limit.')
                    for child in sorted(names):
                        child_relative = f'{relative}/{child}' if relative else child
                        safe_relative(child_relative)
                        visit(fd, child, child_relative, depth + 1)
                else:
                    if before.st_size > self.limits.file_bytes:
                        raise TidyError('Import file exceeds the size limit.')
                    checksum, header, copied = hashlib.sha256(), b'', 0
                    output = (destination / relative).open('xb') if destination is not None else None
                    try:
                        while chunk := os.read(fd, 1024 * 1024):
                            check_cancel(cancel)
                            copied += len(chunk)
                            total += len(chunk)
                            if copied > self.limits.file_bytes or total > self.limits.expanded_bytes:
                                raise TidyError('Import exceeds the size limit.')
                            if not header:
                                header = chunk[:256]
                            checksum.update(chunk)
                            if output:
                                output.write(chunk)
                        if output:
                            output.flush()
                            os.fsync(output.fileno())
                            os.fchmod(output.fileno(), 0o700 if before.st_mode & 0o111 else 0o600)
                    finally:
                        if output:
                            output.close()
                    entries.append(Entry(relative, identity(before), checksum.hexdigest(), header))
                    if progress:
                        progress(f'Inspected {relative}: {total} bytes', 0)
                if (identity(os.fstat(fd)) != identity(before)
                        or identity(os.stat(name, dir_fd=parent_fd, follow_symlinks=False)) != identity(before)):
                    raise TidyError('Source changed during inspection or copy.')
            finally:
                os.close(fd)
        # Pin every ancestor with O_NOFOLLOW, including ancestors outside source.
        parent_fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in source.parent.parts[1:]:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
                os.close(parent_fd)
                parent_fd = next_fd
            visit(parent_fd, source.name, '' if stat.S_ISDIR(root_info.st_mode) else 'application.AppImage', 0)
        finally:
            os.close(parent_fd)
        if identity(source.lstat()) != identity(root_info) or source.resolve() != source:
            raise TidyError('Source root changed during inspection.')
        return tuple(entries), total

    def inspect(self, source, *, requested=False, cancel=None, progress=None):
        if not requested:
            raise TidyError('Import inspection requires an explicit action.')
        source = self.authorize(source)
        entries, size = self.walk(source, cancel, progress=progress)
        folder = source.is_dir()
        candidates, icons = [], []
        for entry in entries:
            if entry.checksum is None:
                continue
            if folder:
                kind = executable_kind(entry.relative, entry.header, entry.metadata[2])
                if kind and entry.metadata[2] & 0o111:
                    candidates.append(Candidate(entry.relative, kind))
                if entry.relative.lower().endswith(('.png', '.svg', '.xpm')):
                    icons.append(entry.relative)
            else:
                if appimage_type(entry.header) is None:
                    raise TidyError('Select an application directory or a supported AppImage.')
                candidates.append(Candidate('application.AppImage', 'AppImage'))
        if not candidates or not any(not helper_reason(c.path) for c in candidates):
            raise TidyError('No supported executable application launcher found. Executable permissions are required for folders.')
        checksum = (hashlib.sha256(json.dumps([(e.relative, e.metadata[2] & 0o777, e.checksum)
                                              for e in entries], sort_keys=True).encode()).hexdigest()
                    if folder else entries[0].checksum)
        inspection = Inspection(source, size, checksum, size, len(entries), tuple(candidates), tuple(icons),
                                None, source.stem if not folder else source.name, 'import-directory' if folder else 'appimage')
        warning = 'Original files remain independent and untouched. Version is unknown; shared libraries are not checked. All symbolic/hard links are rejected.'
        return ImportReview(inspection, entries, 'import-directory' if folder else 'import-appimage', warning)

    def import_app(self, review, executable, name, version='', *, approved=False, cancel=None, progress=None):
        if not approved:
            raise TidyError('Import requires explicit review approval.')
        name, version = name.strip(), version.strip()
        if not name or len(name) > 200 or len(version) > 100 or any(ord(c) < 32 for c in name + version):
            raise TidyError('Enter a valid application name and optional version.')
        if executable not in {c.path for c in review.inspection.candidates} or helper_reason(executable):
            raise TidyError('Select a supported application launcher, not a helper.')
        with self.paths.locked():
            require_recovered(self.paths)
            source = self.authorize(review.inspection.source)
            current = self.inspect(source, requested=True, cancel=cancel, progress=progress)
            if current != review:
                raise TidyError('Source changed since review. Inspect it again.')
            for directory in (self.paths.apps, self.paths.rollback):
                for bundle in directory.iterdir():
                    existing = Registry(self.paths).load(bundle, app_id=bundle.name)
                    if (existing.source == str(source) or existing.import_origin == str(source)
                            or existing.import_checksum == review.inspection.checksum
                            or (existing.source_kind == review.kind and existing.checksum == review.inspection.checksum)):
                        raise TidyError('This source is already registered; use Update on the existing application.')
            app_id = 'tidylinux-' + uuid.uuid4().hex
            tx = self.paths.transactions / ('change-' + uuid.uuid4().hex)
            sync(self.paths.root)
            sync(self.paths.data)
            tx.mkdir(mode=0o700)
            journal = {'schema': 2, 'app_id': app_id, 'state': 'staging', 'old': None, 'new': None, 'retained': None}
            try:
                atomic_write(tx / 'journal.json', json.dumps(journal).encode())
                sync(self.paths.transactions)
            except Exception:
                if not any(tx.iterdir()):
                    tx.rmdir()
                raise
            transaction = Replacement(self.paths, tx)
            record = None
            try:
                work = tx / 'work'
                work.mkdir(mode=0o700)
                bundle = work / 'bundle'
                bundle.mkdir(mode=0o700)
                payload = bundle / 'payload'
                payload.mkdir(mode=0o700)
                copied, _ = self.walk(source, cancel, payload, progress)
                if copied != review.snapshot or self.inspect(source, requested=True, cancel=cancel) != review:
                    raise TidyError('Source changed during copying. Original preserved.')
                # Verify the private copy independently before registration.
                for entry in copied:
                    if entry.checksum:
                        h = hashlib.sha256()
                        with (payload / entry.relative).open('rb') as stream:
                            while chunk := stream.read(1024 * 1024):
                                check_cancel(cancel)
                                h.update(chunk)
                        if h.hexdigest() != entry.checksum:
                            raise TidyError('Copied file verification failed.')
                if review.kind == 'import-appimage':
                    (payload / executable).chmod(0o700)
                icon = (install_icon(payload / executable, payload, cancel) if review.kind == 'import-appimage' else
                        min(review.inspection.icons, key=lambda p: icon_priority(p, executable)) if review.inspection.icons else None)
                final = self.paths.apps / app_id
                desktop = self.paths.desktops / f'{app_id}.desktop'
                installed_size = sum(p.stat().st_size for p in payload.rglob('*') if p.is_file())
                if installed_size > self.limits.expanded_bytes:
                    raise TidyError('Import plus artwork exceeds the installation size limit.')
                record = AppRecord(app_id, name, version, str(final / 'payload'), executable,
                                   str(final / 'payload' / icon) if icon else None, str(source), review.inspection.archive_size,
                                   review.inspection.checksum, datetime.now(timezone.utc).isoformat(), str(desktop), '',
                                   installed_size, source_kind=review.kind,
                                   import_origin=str(source), import_checksum=review.inspection.checksum)
                content = desktop_content(record).encode()
                record = replace(record, desktop_checksum=digest(content))
                fsync_file(bundle / 'manifest.json', json.dumps(record.to_dict()).encode())
                value = seal(bundle, record, content, cancel)
                move(bundle, tx / 'new')
                transaction.journal['new'] = value
                transaction.state('prepared')
                check_cancel(cancel)
                if final.exists() or desktop.exists() or desktop.is_symlink():
                    raise TidyError('Import destination collision; existing files preserved.')
                move(tx / 'new', final)
                verify_desktop(record)
                transaction.publish_desktop(final)
                transaction.state('committed')
            except Exception:
                recovery = Replacement(self.paths, tx)
                recovery.recover()
                if recovery.journal['state'] == 'committed' and record is not None:
                    return record
                raise
            try:
                transaction.recover()
            except (OSError, ValueError, TidyError):
                pass
            return record

    def discover(self, location, *, requested=False, cancel=None, progress=None):
        if not requested:
            raise TidyError('Discovery requires an explicit scan action.')
        location = self.authorize(location)
        if not location.is_dir():
            raise TidyError('Select a discovery directory.')
        results = []
        registered = set()
        with self.paths.locked():
            for app in self.paths.apps.iterdir():
                record = Registry(self.paths).load(app)
                registered.update((record.source, record.import_origin))
        # Only direct children are candidates. Each explicit inspection is bounded.
        with os.scandir(location) as children:
            for index, entry in enumerate(children):
                check_cancel(cancel)
                if index >= 100:
                    results.append((location, 'Unsupported directory', 'Discovery stopped at 100 children.'))
                    break
                path = Path(entry.path)
                if entry.is_symlink():
                    results.append((path, 'Unsupported directory', 'Symbolic links are excluded.'))
                elif entry.is_dir(follow_symlinks=False) or path.suffix.lower() == '.appimage':
                    # Do not recursively inspect all children: discovery is a
                    # shallow classifier; actual selection triggers inspection.
                    if path.is_relative_to(self.paths.root) or str(path) in registered:
                        classification = 'Already managed application'
                    elif entry.stat(follow_symlinks=False).st_uid != os.getuid():
                        classification = 'System-managed installation, excluded'
                    else:
                        classification = 'Possible portable application'
                    results.append((path, classification, 'Select and inspect to verify executable candidates.'))
                    if progress:
                        progress(f'Reviewing {path.name}', 0)
        return results
