"""Release preparation is local, bounded and fails closed on mismatched inputs."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, mock

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
try:
    spec = importlib.util.spec_from_file_location('prepare_release_tested', SCRIPTS / 'prepare_release.py')
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
finally:
    sys.path.remove(str(SCRIPTS))


class ReleaseTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(release, 'ROOT', self.root).start()
        mock.patch.object(release, 'version', return_value='1.5.0').start()
        (self.root / 'docs').mkdir()
        (self.root / 'docs/V1_5_RELEASE_NOTES.md').write_text('Fixture release notes')
        self.output = self.root / 'release'

    def rpm(self, build='first'):
        path = self.root / f'dist/rpmbuild.{build}/RPMS/noarch/tidylinux-1.5.0-1.fc45.noarch.rpm'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'fixture package bytes; not an installable RPM')
        return path

    def test_tag_mismatch_injection_and_missing_package_fail_before_output(self):
        for tag in ('v1.4.0', '1.5.0', 'v1.5.0; echo secret', '../v1.5.0', 'v1.5.0'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.prepare(tag, self.output)
        self.assertFalse(self.output.exists())

    def test_ambiguous_packages_refuse_silent_selection(self):
        self.rpm()
        self.rpm('second')
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            release.prepare('v1.5.0', self.output)

    def test_wrong_distribution_version_and_architecture_rejected(self):
        self.rpm()
        for metadata in ('tidylinux 1.4.0 1.fc45 noarch', 'tidylinux 1.5.0 1.fc44 noarch', 'tidylinux 1.5.0 1.fc45 x86_64'):
            with self.subTest(metadata=metadata), mock.patch.object(release.subprocess, 'check_output', return_value=metadata):
                with self.assertRaises(ValueError):
                    release.prepare('v1.5.0', self.output)
        self.assertFalse(self.output.exists())

    def test_prepared_checksums_match_actual_final_files_and_no_network(self):
        package = self.rpm()
        with mock.patch.object(release.subprocess, 'check_output', return_value='tidylinux 1.5.0 1.fc45 noarch'), \
             mock.patch.object(release.subprocess, 'run') as run:
            release.prepare('v1.5.0', self.output)
        self.assertEqual((self.output / package.name).read_bytes(), package.read_bytes())
        lines = (self.output / 'SHA256SUMS').read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual((self.output / (package.name + '.sha256')).read_text(),(self.output / 'SHA256SUMS').read_text())
        for line in lines:
            checksum, name = line.split('  ')
            self.assertEqual(hashlib.sha256((self.output / name).read_bytes()).hexdigest(), checksum)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[0][0], 'bash')
        self.assertEqual(commands[1], ['sha256sum', '-c', 'SHA256SUMS'])
        with mock.patch.object(release.subprocess, 'check_output', return_value='tidylinux 1.5.0 1.fc45 noarch'), \
             mock.patch.object(release.subprocess, 'run'), self.assertRaises(FileExistsError):
            release.prepare('v1.5.0', self.output)
