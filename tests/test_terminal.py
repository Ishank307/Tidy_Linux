import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from unittest import TestCase, mock

from tidylinux.archive import inspect_archive
from tidylinux.installer import Installer
from tidylinux.models import TidyError
from tidylinux.registry import Paths


class TerminalCommandTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="tidy cli ' $")))
        self.home = self.root / "home"
        self.bin = self.home / ".local/bin"
        self.system_bin = self.root / "system"
        self.system_bin.mkdir()
        self.old_code = self.system_bin / "code"
        self.old_code.write_text("#!/bin/sh\nprintf 'system\\n'\n")
        self.old_code.chmod(0o700)
        self.env = {**os.environ, "HOME": str(self.home),
                    "PATH": f"{self.bin}:{self.system_bin}:{os.defpath}"}
        self.enterContext(mock.patch.dict(os.environ, self.env))
        self.installer = Installer(Paths(self.root / "custom data"))

    def bundle(self, version, bundle_dir="VSCode-linux-x64"):
        launcher = f"{bundle_dir}/code"
        source = self.root / f"{version}.tar.gz"
        with tarfile.open(source, "w:gz") as archive:
            for name, script in [
                (launcher, f"#!/bin/sh\nprintf 'gui-{version}' > launched\n"),
                (f"{bundle_dir}/bin/code", f"#!/bin/sh\nprintf '%s\\n' 'cli-{version}' \"$PWD\" \"$@\"\n"),
            ]:
                content = script.encode()
                member = tarfile.TarInfo(name)
                member.mode = 0o755
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))
        return inspect_archive(source), launcher

    def code(self, *args):
        return subprocess.check_output(["code", *args], cwd=self.root, env=self.env, text=True).splitlines()

    def test_command_shadows_system_version_and_follows_update_and_rollback(self):
        record = self.installer.install(*self.bundle("1"), "VS Code", "1")
        self.assertEqual(self.code("."), ["system"])
        link = self.installer.terminal.enable(record, "code")
        self.assertEqual(link, self.bin / "code")
        self.assertEqual(shutil.which("code"), str(link))
        self.assertEqual(self.installer.terminal.status(record), ("code", True))
        self.assertEqual(self.code(".", "--flag", "folder with spaces"),
                         ["cli-1", str(self.root), ".", "--flag", "folder with spaces"])
        self.assertEqual(self.installer.launch(record).wait(), 0)
        self.assertEqual((Path(record.install_dir) / record.executable).with_name("launched").read_text(), "gui-1")
        updated = self.installer.update(record, *self.bundle("2", "new-layout"), "2")
        self.assertEqual(self.code("."), ["cli-2", str(self.root), "."])
        restored = self.installer.rollback(updated)
        self.assertEqual(self.code("."), ["cli-1", str(self.root), "."])
        self.installer.uninstall(restored)
        self.assertFalse(link.is_symlink())
        self.assertEqual(self.code("."), ["system"])

    def test_conflicts_and_foreign_replacement_are_preserved(self):
        record = self.installer.install(*self.bundle("1"), "VS Code")
        self.bin.mkdir(parents=True)
        link = self.bin / "code"
        link.symlink_to(self.root / "missing")
        for name in ("code", "../code", "tidylinux"):
            with self.assertRaises(TidyError):
                self.installer.terminal.enable(record, name)
        self.assertEqual(link.readlink(), self.root / "missing")
        link.unlink()
        self.installer.terminal.enable(record, "code")
        other = self.installer.install(*self.bundle("2"), "Another VS Code")
        with self.assertRaisesRegex(TidyError, "already exists"):
            self.installer.terminal.enable(other, "code")
        link.unlink()
        link.write_text("external command")
        self.assertEqual(self.installer.terminal.status(record), ("code", False))
        self.installer.terminal.disable(record)
        self.assertEqual(self.installer.terminal.status(record), ("", False))
        self.assertEqual(link.read_text(), "external command")

    def test_uninstall_failure_restores_command(self):
        record = self.installer.install(*self.bundle("1"), "VS Code")
        link = self.installer.terminal.enable(record, "code")
        unlink = Path.unlink

        def fail_desktop(path, *args, **kwargs):
            if path == Path(record.desktop_path):
                raise PermissionError("desktop fixture")
            return unlink(path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", fail_desktop):
            with self.assertRaises(PermissionError):
                self.installer.uninstall(record)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.code("."), ["cli-1", str(self.root), "."])
        self.installer.terminal.disable(record)
        self.assertEqual(self.code("."), ["system"])
