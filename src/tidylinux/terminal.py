"""Opt-in commands for managed applications."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile

from .models import AppRecord, TidyError
from .registry import Paths, Registry
from .transactions import require_recovered


def managed_executable(record: AppRecord) -> Path:
    payload = Path(record.install_dir)
    executable = payload / record.executable
    if (not executable.is_file() or executable.is_symlink()
            or not executable.resolve().is_relative_to(payload.resolve())
            or not os.access(executable, os.X_OK)):
        raise TidyError("Executable is missing or unsafe. Reinstall the application.")
    return executable


class TerminalCommands:
    def __init__(self, paths: Paths):
        self.paths = paths

    @property
    def bin_dir(self):
        return Path.home() / ".local/bin"

    def _directory(self, record):
        return self.paths.root / "terminal" / record.app_id

    @staticmethod
    def valid_name(name):
        return name != "tidylinux" and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", name))

    def _wrapper(self, record):
        directory = self._directory(record)
        if directory.parent.is_symlink() or directory.is_symlink():
            raise TidyError("Terminal command directory is a symbolic link.")
        if not directory.exists():
            return None
        entries = list(directory.iterdir())
        if not entries:
            return None
        wrapper = entries[0]
        if len(entries) != 1 or not self.valid_name(wrapper.name) or wrapper.is_symlink() or not wrapper.is_file():
            raise TidyError("Unrecognized terminal command files were preserved.")
        return wrapper

    def _owns_link(self, wrapper):
        link = self.bin_dir / wrapper.name
        return link.is_symlink() and link.readlink() == wrapper

    def status(self, record):
        with self.paths.locked():
            current = Registry(self.paths).load(self.paths.apps / record.app_id)
            wrapper = self._wrapper(current)
            return (wrapper.name, self._owns_link(wrapper)) if wrapper else ("", False)

    def enable(self, record, name):
        if not self.valid_name(name):
            raise TidyError("Use up to 64 letters, numbers, dots, underscores, plus signs or hyphens. "
                            "Start with a letter or number. The manager reserves the name tidylinux.")
        with self.paths.locked():
            require_recovered(self.paths)
            current = Registry(self.paths).load(self.paths.apps / record.app_id)
            managed_executable(current)
            wrapper = self._wrapper(current)
            if wrapper and wrapper.name != name:
                raise TidyError("Remove the existing terminal command before choosing another.")
            directory = self._directory(current)
            wrapper = directory / name
            link = self.bin_dir / name
            if (link.exists() or link.is_symlink()) and not self._owns_link(wrapper):
                raise TidyError(f"{link} already exists. Choose another name or move the existing command first.")
            self.bin_dir.mkdir(parents=True, exist_ok=True)
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Use the same installed or development package that enabled the command.
            # Isolated Python ignores a project's PYTHONPATH and current directory.
            bootstrap = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
                         "from tidylinux.terminal import run; sys.exit(run())")
            invocation = [sys.executable, "-I", "-c", bootstrap,
                          str(Path(__file__).resolve().parents[1]), str(self.paths.data), current.app_id]
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory.parent, delete=False) as stream:
                staged = Path(stream.name)
                try:
                    stream.write(f'#!/bin/sh\nexec {shlex.join(invocation)} "$@"\n')
                    stream.flush()
                    staged.chmod(0o700)
                    staged.replace(wrapper)
                    if not self._owns_link(wrapper):
                        link.symlink_to(wrapper)
                finally:
                    staged.unlink(missing_ok=True)
            return link

    @contextmanager
    def retire(self, record, tombstone):
        """Temporarily remove the owned registration during uninstall or removal."""
        wrapper = self._wrapper(record)
        if wrapper is None:
            yield
            return
        link = self.bin_dir / wrapper.name
        saved = tombstone / "terminal"
        wrapper.parent.rename(saved)
        removed = False
        try:
            if self._owns_link(wrapper):
                link.unlink()
                removed = True
            yield
        except BaseException:
            saved.rename(wrapper.parent)
            if removed:
                try:
                    link.symlink_to(wrapper)
                except FileExistsError:
                    pass
            raise

    def disable(self, record):
        with self.paths.locked():
            require_recovered(self.paths)
            current = Registry(self.paths).load(self.paths.apps / record.app_id)
            with tempfile.TemporaryDirectory(prefix="terminal-", dir=self.paths.staging) as temp:
                with self.retire(current, Path(temp)):
                    pass


def run():
    data, app_id, *arguments = sys.argv[1:]
    paths = Paths(Path(data))
    try:
        with paths.locked(wait=True):
            require_recovered(paths)
            record = Registry(paths).load(paths.apps / app_id)
            executable = managed_executable(record)
            # VS Code's bundled CLI handles terminal flags and Electron CLI mode.
            cli = executable.parent / "bin" / "code"
            if (executable.name == "code" and cli.is_file() and not cli.is_symlink()
                    and cli.resolve().is_relative_to(Path(record.install_dir).resolve())
                    and os.access(cli, os.X_OK)):
                executable = cli
            os.execv(executable, [str(executable), *arguments])
    except (OSError, TidyError) as exc:
        print(f"TidyLinux: {exc}", file=sys.stderr)
        return 1
