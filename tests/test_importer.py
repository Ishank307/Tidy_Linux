"""Offline, disposable imports; fixture scripts only execute after explicit launch."""
from pathlib import Path
from threading import Event
from unittest import TestCase, mock
import errno
import io
import json
import os
import tarfile
import tempfile

from tidylinux.archive import Limits, inspect_archive
from tidylinux.importer import Importer, architecture, diagnostics
from tidylinux.installer import Installer, trash_source
from tidylinux.launchers import recommend_launcher
from tidylinux.models import Cancelled, TidyError
from tidylinux.registry import Paths
from tidylinux import transactions as tx


class PowerLoss(BaseException):
    pass


class ImportTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tidylinux-import-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paths = Paths(self.root / 'data')
        self.paths.prepare()
        self.installer = Installer(self.paths)
        self.importer = Importer(self.installer)
        self.source = self.root / 'Portable app with spaces'
        self.source.mkdir()
        self.launcher = self.source / 'run'
        self.launcher.write_bytes(b'#!/bin/sh\nprintf launched > result\n')
        self.launcher.chmod(0o755)
        (self.source / 'resource').write_bytes(b'keep original')

    def inspect(self):
        return self.importer.inspect(self.source, requested=True)

    def install(self, review=None):
        return self.importer.import_app(review or self.inspect(), 'run', 'Imported app', '1.0', approved=True)

    def test_explicit_actions_and_constructor_do_no_scanning(self):
        with mock.patch.object(Importer, 'walk', side_effect=AssertionError('automatic scan')):
            Importer(self.installer)
            with self.assertRaises(TidyError):
                self.importer.inspect(self.source)
            with self.assertRaises(TidyError):
                self.importer.discover(self.source)
        with self.assertRaises(TidyError):
            self.importer.import_app(self.inspect(), 'run', 'Demo')

    def test_inspection_does_not_execute_or_write_source(self):
        before = {p.name: (p.read_bytes(), p.stat().st_mode) for p in self.source.iterdir()}
        with mock.patch('subprocess.Popen', side_effect=AssertionError('execution')):
            review = self.inspect()
        self.assertEqual(review.inspection.candidates[0].path, 'run')
        self.assertEqual(review.kind, 'import-directory')
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mode) for p in self.source.iterdir()})

    def test_copy_inventory_shortcut_and_original_preservation(self):
        review = self.inspect()
        record = self.install(review)
        self.assertEqual(record.source_kind, 'import-directory')
        self.assertEqual(record.source, str(self.source))
        self.assertEqual(self.installer.registry.inventory()[0], [record])
        self.assertTrue(Path(record.desktop_path).is_file())
        self.assertEqual((Path(record.install_dir) / 'resource').read_bytes(), b'keep original')
        self.assertEqual(self.inspect(), review)
        self.assertEqual((Path(record.install_dir) / 'run').stat().st_mode & 0o777, 0o700)

    def test_import_then_launch_does_not_launch_original(self):
        record = self.install()
        process = self.installer.launch(record)
        self.assertEqual(process.wait(timeout=5), 0)
        self.assertTrue((Path(record.install_dir) / 'result').is_file())
        self.assertFalse((self.source / 'result').exists())

    def test_update_rollback_and_uninstall_keep_original(self):
        record = self.install()
        source = self.root / 'replacement.tar.gz'
        with tarfile.open(source, 'w:gz') as archive:
            data = b'#!/bin/sh\nexit 0\n'
            member = tarfile.TarInfo('updated/run')
            member.size, member.mode = len(data), 0o755
            archive.addfile(member, io.BytesIO(data))
        updated = self.installer.update(record, inspect_archive(source), 'updated/run', '2.0')
        restored = self.installer.rollback(updated)
        self.assertEqual(restored, record)
        self.installer.uninstall(restored)
        self.assertTrue(self.launcher.is_file())
        self.assertTrue(source.is_file())
        self.assertEqual(self.installer.registry.inventory()[0], [])

    def test_duplicate_source_and_identical_copy_are_rejected(self):
        self.install()
        with self.assertRaisesRegex(TidyError, 'already registered'):
            self.install()
        import shutil
        other = self.root / 'copy'
        shutil.copytree(self.source, other)
        with self.assertRaisesRegex(TidyError, 'already registered'):
            self.install(self.importer.inspect(other, requested=True))

    def test_no_original_trash_for_import(self):
        record = self.install()
        with self.assertRaisesRegex(TidyError, 'independent'):
            trash_source(record)

    def test_source_changes_after_review(self):
        review = self.inspect()
        (self.source / 'resource').write_bytes(b'modified')
        with self.assertRaisesRegex(TidyError, 'changed'):
            self.install(review)
        self.assertEqual(list(self.paths.apps.iterdir()), [])

    def test_source_mutation_during_copy_is_rejected(self):
        review = self.inspect()
        original_walk = self.importer.walk
        def mutate(source, cancel=None, destination=None, progress=None):
            if destination is not None:
                (source / 'resource').write_bytes(b'mutated during copy')
            return original_walk(source, cancel, destination, progress)
        with mock.patch.object(self.importer, 'walk', side_effect=mutate):
            with self.assertRaisesRegex(TidyError, 'changed'):
                self.install(review)
        self.assertEqual(list(self.paths.apps.iterdir()), [])
        self.assertEqual(list(self.paths.transactions.iterdir()), [])

    def test_no_missing_or_nonexecutable_launcher(self):
        self.launcher.chmod(0o600)
        with self.assertRaisesRegex(TidyError, 'No supported'):
            self.inspect()
        self.launcher.unlink()
        with self.assertRaises(TidyError):
            self.inspect()

    def test_multiple_launchers_and_recommendation(self):
        apprun = self.source / 'AppRun'
        apprun.write_bytes(self.launcher.read_bytes())
        apprun.chmod(0o755)
        review = self.inspect()
        self.assertEqual(len(review.inspection.candidates), 2)
        self.assertEqual(recommend_launcher(review.inspection)[0], 'AppRun')

    def test_helpers_cannot_be_import_launcher(self):
        helper = self.source / 'chrome-sandbox'
        helper.write_bytes(self.launcher.read_bytes())
        helper.chmod(0o755)
        with self.assertRaises(TidyError):
            self.importer.import_app(self.inspect(), 'chrome-sandbox', 'Demo', approved=True)

    def test_architecture_and_interpreter_diagnostics(self):
        header = bytearray(64)
        header[:6] = b'\x7fELF\x02\x01'
        for machine, expected in ((62, 'x86_64'), (183, 'aarch64'), (3, 'i686')):
            header[18:20] = machine.to_bytes(2, 'little')
            self.assertEqual(architecture(header), expected)
        with mock.patch('tidylinux.importer.platform.machine', return_value='aarch64'):
            header[18:20] = (62).to_bytes(2, 'little')
            self.assertIn('mismatch', diagnostics(header))
        self.assertIn('missing', diagnostics(b'#!/does/not/exist\n'))
        self.assertIn('cannot be validated', diagnostics(b'#!/usr/bin/env -S python3\n'))

    def test_appimage_import_preserves_original_and_provenance(self):
        path = self.root / 'Demo.AppImage'
        path.write_bytes(b'\x7fELF\x02\x01\x01\x00AI\x02' + b'\0' * 53)
        before = path.read_bytes(), path.stat().st_mode
        review = self.importer.inspect(path, requested=True)
        record = self.importer.import_app(review, 'application.AppImage', 'Image', approved=True)
        self.assertEqual(record.source_kind, 'import-appimage')
        self.assertEqual((path.read_bytes(), path.stat().st_mode), before)
        self.assertTrue(os.access(Path(record.install_dir) / record.executable, os.X_OK))
        with self.assertRaises(TidyError):
            trash_source(record)

    def test_regular_non_appimage_file_rejected(self):
        with self.assertRaises(TidyError):
            self.importer.inspect(self.launcher, requested=True)

    def test_links_internal_absolute_broken_and_loops_rejected(self):
        for target in ('resource', '/etc/passwd', '../outside', 'link'):
            with self.subTest(target=target):
                link = self.source / 'link'
                link.symlink_to(target)
                with self.assertRaises(TidyError):
                    self.inspect()
                link.unlink()

    def test_symlink_source_and_ancestor_rejected(self):
        link = self.root / 'alias'
        link.symlink_to(self.source, target_is_directory=True)
        for path in (link, link / 'run'):
            with self.assertRaises(TidyError):
                self.importer.inspect(path, requested=True)

    def test_hardlinks_special_files_and_privileged_mode_rejected(self):
        linked = self.source / 'hardlink'
        os.link(self.launcher, linked)
        with self.assertRaises(TidyError):
            self.inspect()
        linked.unlink()
        special = self.source / 'pipe'
        os.mkfifo(special)
        with self.assertRaises(TidyError):
            self.inspect()
        special.unlink()
        self.launcher.chmod(0o4755)
        with self.assertRaises(TidyError):
            self.inspect()

    def test_system_paths_home_and_managed_paths_excluded(self):
        for path in (Path('/usr'), Path('/etc'), Path('/'), Path.home(), self.paths.root, self.paths.apps):
            with self.subTest(path=path), self.assertRaises(TidyError):
                self.importer.inspect(path, requested=True)

    def test_size_entry_and_depth_limits(self):
        limited = Importer(Installer(self.paths, Limits(expanded_bytes=1)))
        with self.assertRaises(TidyError):
            limited.inspect(self.source, requested=True)
        with mock.patch('tidylinux.importer.MAX_ENTRIES', 1), self.assertRaises(TidyError):
            self.inspect()
        with mock.patch('tidylinux.importer.MAX_DEPTH', 0), self.assertRaises(TidyError):
            self.inspect()

    def test_cancel_and_lock_contention(self):
        cancel = Event()
        cancel.set()
        with self.assertRaises(Cancelled):
            self.importer.inspect(self.source, requested=True, cancel=cancel)
        review = self.inspect()
        with self.paths.locked(), self.assertRaises(TidyError):
            self.install(review)

    def test_disk_full_during_copy_rolls_back_registration(self):
        review = self.inspect()
        original = self.importer.walk
        def no_space(source, cancel=None, destination=None, progress=None):
            if destination is not None:
                (destination / 'partial').write_bytes(b'partial copy')
                raise OSError(errno.ENOSPC, 'disk full')
            return original(source, cancel, destination, progress)
        with mock.patch.object(self.importer, 'walk', side_effect=no_space):
            with self.assertRaises(OSError):
                self.install(review)
        self.assertEqual(list(self.paths.apps.iterdir()), [])
        self.assertTrue(self.launcher.is_file())

    def test_failed_desktop_publication_rolls_back(self):
        review = self.inspect()
        with mock.patch.object(tx.Replacement, 'publish_desktop', side_effect=OSError('desktop failed')):
            with self.assertRaises(OSError):
                self.install(review)
        self.assertEqual(list(self.paths.apps.iterdir()), [])
        self.assertEqual(list(self.paths.desktops.iterdir()), [])
        self.assertEqual(list(self.paths.transactions.iterdir()), [])

    def test_interrupted_import_at_publication_recovers_without_original_changes(self):
        original_move = tx.move
        def interrupt(source, destination):
            original_move(source, destination)
            if destination.parent == self.paths.apps:
                raise PowerLoss()
        with mock.patch('tidylinux.importer.move', side_effect=interrupt), self.assertRaises(PowerLoss):
            self.install()
        self.assertTrue(list(self.paths.transactions.iterdir()))
        records, warnings = self.installer.registry.inventory()
        self.assertEqual(records, [])
        self.assertTrue(warnings)
        self.assertTrue(self.launcher.is_file())
        self.assertEqual(list(self.paths.transactions.iterdir()), [])

    def test_interrupted_committed_import_is_retained(self):
        original_state = tx.Replacement.state
        def interrupt(transaction, state):
            original_state(transaction, state)
            if state == 'committed':
                raise PowerLoss()
        with mock.patch.object(tx.Replacement, 'state', interrupt), self.assertRaises(PowerLoss):
            self.install()
        records, warnings = self.installer.registry.inventory()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source_kind, 'import-directory')
        self.assertTrue(Path(records[0].desktop_path).is_file())
        self.assertEqual(list(self.paths.transactions.iterdir()), [])

    def test_legacy_manifest_without_provenance_loads(self):
        record = self.install()
        path = self.paths.apps / record.app_id / 'manifest.json'
        raw = json.loads(path.read_text())
        for key in ('source_kind', 'import_origin', 'import_checksum', 'catalog_id'):
            del raw[key]
        path.write_text(json.dumps(raw))
        self.assertEqual(self.installer.registry.load(path.parent).source_kind, 'archive')

    def test_discovery_is_shallow_and_conservative(self):
        location = self.root / 'discover'
        location.mkdir()
        moved = location / self.source.name
        self.source.rename(moved)
        self.source, self.launcher = moved, moved / 'run'
        with mock.patch.object(self.importer, 'walk', side_effect=AssertionError('recursive scan')):
            found = self.importer.discover(location, requested=True)
        self.assertIn((self.source, 'Possible portable application', 'Select and inspect to verify executable candidates.'), found)
        self.install()
        found = self.importer.discover(location, requested=True)
        self.assertTrue(any(path == self.source and category == 'Already managed application' for path, category, _ in found))

    def test_import_origin_survives_repeated_updates(self):
        record = self.install()
        source = self.root / 'update.zip'
        import zipfile
        with zipfile.ZipFile(source, 'w') as archive:
            entry = zipfile.ZipInfo('updated/run')
            entry.external_attr = (0o100755) << 16
            archive.writestr(entry, b'#!/bin/sh\nexit 0\n')
        inspection = inspect_archive(source)
        for version in ('2.0', '3.0'):
            record = self.installer.update(record, inspection, 'updated/run', version)
        self.assertEqual(record.import_origin, str(self.source))
        with self.assertRaisesRegex(TidyError, 'already registered'):
            self.install()

    def test_cancel_during_copy_removes_only_private_work(self):
        review = self.inspect()
        original = self.importer.walk
        cancel = Event()
        def cancelled(source, token=None, destination=None, progress=None):
            if destination is not None:
                cancel.set()
            return original(source, cancel, destination, progress)
        with mock.patch.object(self.importer, 'walk', side_effect=cancelled), self.assertRaises(Cancelled):
            self.importer.import_app(review, 'run', 'Demo', approved=True, cancel=cancel)
        self.assertEqual(list(self.paths.apps.iterdir()), [])
        self.assertEqual(list(self.paths.transactions.iterdir()), [])
        self.assertTrue(self.launcher.is_file())

    def test_corrupt_import_recovery_is_preserved(self):
        def interrupt(transaction, state):
            if state == 'prepared':
                raise PowerLoss()
        with mock.patch.object(tx.Replacement, 'state', interrupt), self.assertRaises(PowerLoss):
            self.install()
        transaction = next(self.paths.transactions.iterdir())
        (transaction / 'new' / 'manifest.json').write_text('corrupt')
        records, warnings = self.installer.registry.inventory()
        self.assertEqual(records, [])
        self.assertTrue(warnings)
        self.assertTrue(transaction.exists())
        self.assertTrue(self.launcher.is_file())

    def test_interrupted_import_at_each_transaction_sync(self):
        original_sync = tx.sync
        calls = []
        def count(path):
            calls.append(path)
            original_sync(path)
        with mock.patch.object(tx, 'sync', side_effect=count):
            self.install()
        for boundary in range(1, len(calls) + 1):
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / 'Fixture'
                source.mkdir()
                run = source / 'run'
                run.write_bytes(b'#!/bin/sh\nexit 0\n')
                run.chmod(0o755)
                installer = Installer(Paths(root / 'data'))
                importer = Importer(installer)
                review = importer.inspect(source, requested=True)
                counter = [0]
                def power_loss(path):
                    original_sync(path)
                    counter[0] += 1
                    if counter[0] == boundary:
                        raise PowerLoss()
                with mock.patch.object(tx, 'sync', side_effect=power_loss):
                    try:
                        importer.import_app(review, 'run', 'Fixture', approved=True)
                    except PowerLoss:
                        pass
                records, warnings = installer.registry.inventory()
                self.assertLessEqual(len(records), 1)
                self.assertTrue(run.is_file())
                self.assertEqual(run.read_bytes(), b'#!/bin/sh\nexit 0\n')
                self.assertFalse(list(installer.paths.transactions.iterdir()), warnings)
                for record in records:
                    self.assertTrue(Path(record.desktop_path).is_file())
                    self.assertEqual(record.source_kind, 'import-directory')

    def test_discovery_item_limit_and_no_network(self):
        location = self.root / 'discovery'
        location.mkdir()
        for index in range(102):
            (location / str(index)).mkdir()
        with mock.patch('tidylinux.updates.build_opener', side_effect=AssertionError('network')):
            found = self.importer.discover(location, requested=True)
        self.assertEqual(len(found), 101)
        self.assertIn('100 children', found[-1][2])

    def test_unowned_source_rejected(self):
        with mock.patch('tidylinux.importer.os.getuid', return_value=os.getuid() + 1), self.assertRaises(TidyError):
            self.inspect()
