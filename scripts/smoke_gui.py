#!/usr/bin/env python3
"""Native GTK smoke check. Only temporary XDG directories and fixture apps are used."""
import io
import hashlib
import json
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
from threading import Event, get_ident
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main():
    with tempfile.TemporaryDirectory(prefix="tidylinux-gui-") as temporary, ExitStack() as mocks:
        root = Path(temporary)
        for key, name in (("XDG_DATA_HOME", "data"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache")):
            os.environ[key] = str(root / name)
        os.environ["GSETTINGS_BACKEND"] = "memory"
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, Gio, GLib, Gtk
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            print("SKIP: no accessible graphical display", file=sys.stderr)
            return 77
        Adw.init()
        # Programmatic dialog replacement should not sample transition frames.
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        print(f"Environment: GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}, "
              f"Libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}.{Adw.get_micro_version()}")
        from tidylinux.app import TidyApplication
        from tidylinux.archive import inspect_archive
        from tidylinux.window import MainWindow
        from tidylinux.updates import GitHubClient
        from tidylinux.sources import SourceStore
        mocks.enter_context(patch("tidylinux.updates.build_opener", side_effect=AssertionError("Real update network is forbidden in GUI smoke")))
        command_bin = root / "home/.local/bin"
        mocks.enter_context(patch("tidylinux.terminal.TerminalCommands.bin_dir", command_bin))
        errors = []
        def on_error(*exc):
            errors.append(exc)
            sys.__excepthook__(*exc)
        sys.excepthook = on_error
        application = TidyApplication()
        # Keep the test local even when the real desktop application is running.
        application.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
        application.register(None)
        window = MainWindow(application)
        window.present()

        def pump_until(predicate, seconds=5):
            deadline = time.monotonic() + seconds
            context = GLib.MainContext.default()
            while not predicate():
                if time.monotonic() > deadline:
                    raise AssertionError("GUI operation timed out")
                while context.pending():
                    context.iteration(False)
                time.sleep(0.005)
            for _ in range(20):
                while context.pending():
                    context.iteration(False)
                time.sleep(0.005)
            if errors:
                raise AssertionError(errors)

        pump_until(lambda: not window.busy)
        # Opening Cleanup is local-only and never starts a scan.
        with patch("tidylinux.cleanup.Cleanup.scan", side_effect=AssertionError("Automatic scan")):
            window.lookup_action("cleanup").activate(None)
            cleanup_dialog = window.get_visible_dialog()
            assert cleanup_dialog.get_title() == "Cleanup"
            cleanup_dialog.close()
        assert window.stack.get_visible_child_name() == "empty"
        # A deliberately blocked worker must leave the GTK main context live.
        main_thread = get_ident()
        release = Event()
        ticks = []
        completed = []
        def slow_work():
            assert get_ident() != main_thread
            assert release.wait(3)
        def tick():
            ticks.append(get_ident())
            if len(ticks) == 5:
                release.set()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        window.run_job(slow_work, lambda _: completed.append(get_ident()), "Testing responsiveness…", False)
        assert window.on_close()  # Noncancellable work must not claim cancellation.
        assert not window.cancel.is_set()
        GLib.timeout_add(20, tick)
        pump_until(lambda: bool(completed))
        assert ticks == [main_thread] * 5 and completed == [main_thread]
        fixture = root / "sample.tar.gz"
        with tarfile.open(fixture, "w:gz") as archive:
            data = b"#!/bin/sh\nprintf launched > smoke-result\n"
            entry = tarfile.TarInfo("Sample App/run")
            entry.mode, entry.size = 0o755, len(data)
            archive.addfile(entry, io.BytesIO(data))
            icon = (Path(__file__).resolve().parents[1] / "data/icons/io.github.tidylinux.TidyLinux.svg").read_bytes()
            entry = tarfile.TarInfo("Sample App/icon.svg")
            entry.size = len(icon)
            archive.addfile(entry, io.BytesIO(icon))
        assert window.on_drop(None, Gio.File.new_for_path(str(fixture)), 0, 0)
        pump_until(lambda: not window.busy)
        assert window.get_visible_dialog().get_title() == "Review installation"
        window.get_visible_dialog().force_close()
        inspection = inspect_archive(fixture)
        # Multiple executable candidates require an explicit launcher choice.
        from dataclasses import replace
        from tidylinux.models import Candidate
        window.review(replace(inspection, candidates=inspection.candidates +
                              (Candidate("Sample App/helper", "Linux executable"),)))
        review = window.get_visible_dialog()

        def descendants(widget):
            yield widget
            child = widget.get_first_child()
            while child is not None:
                yield from descendants(child)
                child = child.get_next_sibling()

        def capture(name):
            if "--screenshots" not in sys.argv:
                return
            gi.require_version("Graphene", "1.0")
            from gi.repository import Graphene
            destination = Path(sys.argv[sys.argv.index("--screenshots") + 1])
            destination.mkdir(parents=True, exist_ok=True)
            snapshot = Gtk.Snapshot()
            Gtk.WidgetPaintable.new(window).snapshot(snapshot, window.get_width(), window.get_height())
            node = snapshot.to_node()
            assert node is not None
            texture = window.get_renderer().render_texture(node, Graphene.Rect().init(0, 0, window.get_width(), window.get_height()))
            assert texture.save_to_png(str(destination / name))

        widgets = list(descendants(review))
        selector = next(w for w in widgets if isinstance(w, Gtk.DropDown))
        install_button = next(w for w in widgets if isinstance(w, Gtk.Button) and w.get_label() == "Install")
        assert selector.get_selected() == 0
        assert not install_button.get_sensitive()
        selector.set_selected(1)
        assert install_button.get_sensitive()
        name = next(w for w in widgets if isinstance(w, Adw.EntryRow) and w.get_title() == "Name")
        name.set_text("")
        assert not install_button.get_sensitive()
        name.set_text("Sample App")
        assert install_button.get_sensitive()
        review.force_close()
        # Exercise recommendation and helper rejection through the real widgets.
        window.review(replace(inspection, candidates=inspection.candidates +
                              (Candidate("Sample App/chrome-sandbox", "Linux executable"),)))
        review = window.get_visible_dialog()
        widgets = list(descendants(review))
        selector = next(w for w in widgets if isinstance(w, Gtk.DropDown))
        install_button = next(w for w in widgets if isinstance(w, Gtk.Button) and w.get_label() == "Install")
        assert selector.get_selected() == 1 and install_button.get_sensitive()
        selector.set_selected(2)
        assert not install_button.get_sensitive()
        review.force_close()

        # Both color schemes and a compact window must allocate the review.
        style = Adw.StyleManager.get_default()
        window.set_default_size(480, 360)
        # X11 configure events are asynchronous, and client-side decorations
        # can consume part of the requested size (470x350 content for 480x360).
        # Require compact content before the modal review measures itself.
        try:
            pump_until(lambda: 0 < window.get_width() <= 480 and 0 < window.get_height() <= 360)
        except AssertionError as exc:
            raise AssertionError(f"Compact resize failed: requested 480x360, got "
                                 f"{window.get_width()}x{window.get_height()}") from exc
        long_path = "Sample App/" + "long-directory/" * 12 + "launcher"
        window.review(replace(inspection, source=root / ("long-name-" * 20 + ".tar.gz"),
                              candidates=(Candidate(long_path, "Linux executable"),)))
        review = window.get_visible_dialog()
        pump_until(lambda: review.get_width() > 0)
        assert 0 < window.get_width() <= 480
        selector = next(w for w in descendants(review) if isinstance(w, Gtk.DropDown))
        assert selector.get_width() <= review.get_width() <= window.get_width()
        capture("review-long-path.png")
        review.force_close()
        window.review(inspection)
        review = window.get_visible_dialog()
        for scheme in (Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK):
            style.set_color_scheme(scheme)
            pump_until(lambda: review.get_width() > 0)
            assert style.get_dark() == (scheme == Adw.ColorScheme.FORCE_DARK)
            assert review.get_width() <= window.get_width()
            button = next(w for w in descendants(review) if isinstance(w, Gtk.Button) and w.get_label() == "Install")
            success, bounds = button.compute_bounds(review)
            assert success and bounds.get_y() >= 0 and bounds.get_y() + bounds.get_height() <= review.get_height()
            capture("review-dark.png" if style.get_dark() else "review-light.png")
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        install_button = next(w for w in descendants(review) if isinstance(w, Gtk.Button) and w.get_label() == "Install")
        install_button.emit("clicked")
        pump_until(lambda: not window.busy)
        # Success callback queues an inventory refresh.
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application installed")
        assert window.stack.get_visible_child_name() == "apps"
        record = window.installer.registry.inventory()[0][0]
        window.get_visible_dialog().force_close()
        window.terminal_command(record)
        pump_until(lambda: not window.busy and isinstance(window.get_visible_dialog(), Adw.AlertDialog))
        command = window.get_visible_dialog()
        command.get_extra_child().get_first_child().set_text("tidylinux-smoke-fixture")
        command.emit("response", "enable")
        pump_until(lambda: not window.busy)
        link = command_bin / "tidylinux-smoke-fixture"
        assert link.is_symlink()
        subprocess.run([str(link)], cwd=root, check=True, timeout=5)
        if window.get_visible_dialog() is not None:
            window.get_visible_dialog().force_close()
        window.terminal_command(record)
        pump_until(lambda: not window.busy and isinstance(window.get_visible_dialog(), Adw.AlertDialog))
        window.get_visible_dialog().emit("response", "remove")
        pump_until(lambda: not window.busy)
        assert not link.is_symlink()
        window.details(record)
        pump_until(lambda: window.get_visible_dialog() is not None)
        window.get_visible_dialog().force_close()
        window.launch(record)
        pump_until(lambda: not window.busy)
        result_path = Path(record.install_dir) / "Sample App/smoke-result"
        pump_until(result_path.exists)
        assert result_path.read_text() == "launched"
        # Replace through the real review controls, retaining identity and the
        # existing shortcut. The initial fixture has no version information.
        replacement = root / "replacement.tar.xz"
        with tarfile.open(replacement, "w:xz") as archive:
            data = b"#!/bin/sh\nprintf replacement > smoke-result\n"
            entry = tarfile.TarInfo("Replacement/run")
            entry.mode, entry.size = 0o755, len(data)
            archive.addfile(entry, io.BytesIO(data))
        window.inspect(replacement, record)
        pump_until(lambda: not window.busy)
        review = window.get_visible_dialog()
        assert review.get_title() == "Replace installation"
        widgets = list(descendants(review))
        replace_button = next(w for w in widgets if isinstance(w, Gtk.Button) and w.get_label() == "Replace installation")
        assert replace_button.get_sensitive()
        version = next(w for w in widgets if isinstance(w, Adw.EntryRow) and w.get_title() == "New version (optional)")
        version.set_text("2")
        # An unknown current version must still use replacement wording.
        assert replace_button.get_label() == "Replace installation"
        assert any(isinstance(w, Gtk.Label) and "Version ordering cannot be verified" in w.get_text() for w in widgets)
        pump_until(lambda: review.get_mapped() and review.get_width() > 0)
        capture("update-review.png")
        replace_button.emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application updated")
        updated = window.installer.registry.inventory()[0][0]
        assert updated.app_id == record.app_id and updated.desktop_path == record.desktop_path
        assert updated.version == "2"
        row_widgets = list(descendants(window.rows))
        assert any(isinstance(w, Gtk.Button) and w.get_label() == "Roll Back…" for w in row_widgets)
        window.get_visible_dialog().force_close()
        window.launch(updated)
        pump_until(lambda: not window.busy)
        new_result = Path(updated.install_dir) / "Replacement/smoke-result"
        pump_until(new_result.exists)
        assert new_result.read_text() == "replacement"
        window.confirm_rollback(updated)
        dialog = window.get_visible_dialog()
        dialog.emit("response", "rollback")
        dialog.force_close()
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application restored")
        assert window.installer.registry.inventory()[0] == [record]
        assert replacement.exists()
        window.get_visible_dialog().force_close()
        # With both labels present the review says Update, without asserting
        # that the replacement label sorts after the current label.
        window.review(inspect_archive(replacement), updated)
        review = window.get_visible_dialog()
        version = next(w for w in descendants(review) if isinstance(w, Adw.EntryRow) and w.get_title() == "New version (optional)")
        version.set_text("1")
        assert review.get_title() == "Review update"
        assert any(isinstance(w, Gtk.Button) and w.get_label() == "Update" for w in descendants(review))
        review.force_close()
        # V1.2 is entirely mocked, including all response bodies. No real
        # repository, redirect host, or third-party program is contacted.
        window.lookup_action("check-updates").activate(None)
        pump_until(lambda: not window.busy)
        assert window.update_results[record.app_id].status == "Not configured"
        window.online.configure(record)
        source_dialog = window.get_visible_dialog()
        source_entry = next(w for w in descendants(source_dialog) if isinstance(w, Adw.EntryRow))
        link_button = next(w for w in descendants(source_dialog) if isinstance(w, Gtk.Button) and w.get_label() == "Link Source")
        source_entry.set_text("http://github.com/Publisher/Demo")
        assert not link_button.get_sensitive()
        source_entry.set_text("https://github.com/Publisher/Demo")
        assert link_button.get_sensitive()
        link_button.emit("clicked")
        confirmation = window.get_visible_dialog()
        assert SourceStore(window.installer.paths).read(record) is None
        confirmation.emit("response", "confirm")
        confirmation.force_close()
        pump_until(lambda: not window.busy)
        pump_until(lambda: record.app_id in window.installer.registry.update_sources)

        calls = []
        remote = {"draft": False, "prerelease": False, "tag_name": "v3.0", "assets": [
            {"id": 17, "name": "demo-linux-x86_64.tar.xz", "state": "uploaded", "size": replacement.stat().st_size,
             "digest": "sha256:" + hashlib.sha256(replacement.read_bytes()).hexdigest()}]}
        class Response(io.BytesIO):
            def __init__(self, content, url):
                super().__init__(content)
                self.url, self.headers = url, {}
            def getcode(self):
                return 200
            def geturl(self):
                return self.url
        class MockNetwork:
            error = False
            def open(self, request, timeout):
                from urllib.error import URLError
                assert get_ident() != main_thread
                calls.append(request.full_url)
                if self.error:
                    raise URLError("simulated offline")
                if request.full_url.endswith("/releases/latest"):
                    return Response(json.dumps(remote).encode(), request.full_url)
                assert request.full_url.endswith("/releases/assets/17")
                return Response(replacement.read_bytes(), request.full_url)
        network = MockNetwork()
        window.online.client = GitHubClient(opener=network, machine="x86_64")
        # A new real native window with a configured source must make no check.
        reopened = MainWindow(application)
        reopened.present()
        pump_until(lambda: not reopened.busy)
        assert calls == []
        reopened.close()
        window.present()
        window.lookup_action("check-updates").activate(None)
        assert window.busy
        pump_until(lambda: not window.busy)
        result = window.update_results[record.app_id]
        assert result.status == "Version unknown"
        assert calls == ["https://api.github.com/repos/Publisher/Demo/releases/latest"]
        assert window.installer.registry.inventory()[0] == [record]
        assert list(window.installer.paths.downloads.iterdir()) == []

        def download_review():
            window.online.review_release(result)
            dialog = window.get_visible_dialog()
            selector = next(w for w in descendants(dialog) if isinstance(w, Gtk.DropDown))
            download_button = next(w for w in descendants(dialog) if isinstance(w, Gtk.Button) and w.get_label() == "Download for review")
            assert selector.get_selected() == 0 and not download_button.get_sensitive()
            selector.set_selected(1)
            assert download_button.get_sensitive()
            return dialog, download_button
        dialog, download_button = download_review()
        for scheme in (Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK):
            style.set_color_scheme(scheme)
            pump_until(lambda: dialog.get_width() > 0)
            assert 0 < window.get_width() <= 480 and dialog.get_width() <= window.get_width()
            def download_button_visible():
                success, bounds = download_button.compute_bounds(dialog)
                return (success and download_button.get_height() > 0 and bounds.get_y() >= 0
                        and bounds.get_y() + bounds.get_height() <= dialog.get_height())
            pump_until(download_button_visible)
            assert download_button_visible()
            capture("release-download-dark.png" if style.get_dark() else "release-download-light.png")
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        dialog.close()
        assert len(calls) == 1  # Reviewing and cancelling never download.
        _, download_button = download_review()
        download_button.emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Replace installation")
        assert len(calls) == 2
        assert window.installer.registry.inventory()[0] == [record]  # Download is not installation.
        assert len(list(window.installer.paths.downloads.iterdir())) == 1
        window.get_visible_dialog().close()  # Cancelling the final review discards only its download.
        pump_until(lambda: not window.busy)
        assert list(window.installer.paths.downloads.iterdir()) == []
        _, download_button = download_review()
        download_button.emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Replace installation")
        final_review = window.get_visible_dialog()
        approve = next(w for w in descendants(final_review) if isinstance(w, Gtk.Button) and w.get_label() == "Replace installation")
        approve.emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application updated")
        online_record = window.installer.registry.inventory()[0][0]
        assert online_record.app_id == record.app_id and online_record.desktop_path == record.desktop_path
        assert online_record.version == "v3.0"
        assert list(window.installer.paths.downloads.iterdir()) == []
        assert not any(isinstance(w, Gtk.Button) and w.get_label() == "Move Downloaded File to Trash" for w in descendants(window.get_visible_dialog()))
        window.get_visible_dialog().force_close()
        window.lookup_action("check-updates").activate(None)
        pump_until(lambda: not window.busy)
        assert window.update_results[record.app_id].status == "Up to date"
        remote["tag_name"] = "v4.0"
        window.lookup_action("check-updates").activate(None)
        pump_until(lambda: not window.busy)
        assert window.update_results[record.app_id].status == "Update available"
        pump_until(lambda: not window.busy)
        if "--screenshots" in sys.argv:
            window.set_default_size(760, 540)
            # Wait for the enlargement without assuming decoration dimensions.
            pump_until(lambda: window.get_width() > 480)
        capture("updates-list.png")
        # Real Cleanup widgets and scan, using only disposable fixture downloads.
        from tidylinux.cleanup_ui import present_cleanup
        scan_location = root / "cleanup-fixtures"
        scan_location.mkdir()
        (scan_location / "sample-a.zip").write_bytes(b"duplicate installer fixture")
        (scan_location / "sample-b.zip").write_bytes(b"duplicate installer fixture")
        with patch("tidylinux.cleanup_ui.GLib.get_user_special_dir", return_value=str(scan_location)):
            present_cleanup(window)
        cleanup = window.get_visible_dialog()
        scan_button = next(w for w in descendants(cleanup) if isinstance(w, Gtk.Button) and w.get_label() == "Scan")
        scan_button.emit("clicked")
        pump_until(lambda: not window.busy)
        checkboxes = [w for w in descendants(cleanup) if isinstance(w, Gtk.CheckButton)]
        assert len(checkboxes) == 1 and not checkboxes[0].get_active()
        trash_button = next(w for w in descendants(cleanup) if isinstance(w, Gtk.Button) and w.get_label() == "Move Selected to Trash")
        assert not trash_button.get_sensitive()
        checkboxes[0].set_active(True)
        assert trash_button.get_sensitive()
        pump_until(lambda: cleanup.get_width() > 0)
        capture("cleanup-review.png")
        cleanup.force_close()
        network.error = True
        window.lookup_action("check-updates").activate(None)
        pump_until(lambda: not window.busy)
        assert window.update_results[record.app_id].status == "Unable to check"
        network.error = False
        window.confirm_rollback(online_record)
        dialog = window.get_visible_dialog()
        dialog.emit("response", "rollback")
        dialog.force_close()
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application restored")
        assert window.installer.registry.inventory()[0] == [record]
        assert fixture.exists() and replacement.exists()
        window.get_visible_dialog().force_close()
        window.confirm_uninstall(record)
        dialog = window.get_visible_dialog()
        dialog.emit("response", "uninstall")
        dialog.force_close()
        pump_until(lambda: not window.busy)
        pump_until(lambda: window.stack.get_visible_child_name() == "empty")
        assert not Path(record.desktop_path).exists()
        assert fixture.exists()
        window.confirm_trash(record)
        dialog = window.get_visible_dialog()
        dialog.emit("response", "trash")
        dialog.force_close()
        pump_until(lambda: not window.busy)
        if fixture.exists():
            # Some system/internal mounts (including /tmp here) do not support Trash.
            dialog = window.get_visible_dialog()
            assert isinstance(dialog, Adw.AlertDialog)
            assert "archive was preserved" in dialog.get_body()
            dialog.force_close()
            trash_result = "native Trash failure feedback and source preservation"
        else:
            assert (root / "data/Trash/files/sample.tar.gz").is_file()
            trash_result = "native Trash success"
        # Exercise AppImage drop, review and installation without executing it.
        appimage = root / "Sample.AppImage"
        appimage.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\0" * 53 + b"fixture")
        assert window.on_drop(None, Gio.File.new_for_path(str(appimage)), 0, 0)
        pump_until(lambda: not window.busy)
        review = window.get_visible_dialog()
        assert review.get_title() == "Review installation"
        install_button = next(w for w in descendants(review) if isinstance(w, Gtk.Button) and w.get_label() == "Install")
        assert install_button.get_sensitive()
        install_button.emit("clicked")
        pump_until(lambda: not window.busy)
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application installed")
        record = window.installer.registry.inventory()[0][0]
        assert (Path(record.install_dir) / record.executable).read_bytes() == appimage.read_bytes()
        window.get_visible_dialog().force_close()
        window.run_job(lambda: window.installer.uninstall(record), lambda _: window.refresh(), "Removing AppImage…")
        pump_until(lambda: not window.busy)
        assert window.stack.get_visible_child_name() == "empty"
        assert appimage.exists()
        # V1.5: menu opening never inspects; actual import stays on the worker.
        with patch("tidylinux.importer.Importer.walk", side_effect=AssertionError("Automatic import scan")):
            window.lookup_action("import").activate(None)
            assert window.get_visible_dialog().get_title() == "Import Existing App"
            window.get_visible_dialog().force_close()
        original_app = root / "Existing portable application with a long name"
        original_app.mkdir()
        original_run = original_app / "run"
        original_run.write_bytes(b"#!/bin/sh\nprintf imported > imported-result\n")
        original_run.chmod(0o755)
        (original_app / "resources.txt").write_text("Original remains independent")
        from tidylinux.import_ui import inspect_import
        inspect_import(window, original_app)
        assert window.busy
        pump_until(lambda: not window.busy)
        review = window.get_visible_dialog()
        assert review.get_title() == "Review import"
        button = next(w for w in descendants(review) if isinstance(w, Gtk.Button) and w.get_label() == "Import")
        assert button.get_sensitive()
        import_selector = next(w for w in descendants(review) if isinstance(w, Gtk.DropDown))
        assert import_selector.get_selected() == 0
        for scheme in (Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK):
            style.set_color_scheme(scheme)
            pump_until(lambda: review.get_width() > 0 and button.get_height() > 0)
            assert review.get_width() <= window.get_width()
            success, bounds = button.compute_bounds(review)
            assert success and bounds.get_y() + bounds.get_height() <= review.get_height()
            capture("import-dark.png" if style.get_dark() else "import-light.png")
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        button.emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title() == "Application imported")
        record = window.installer.registry.inventory()[0][0]
        assert record.source_kind == "import-directory"
        assert not any(isinstance(w, Gtk.Button) and w.get_label() == "Move Downloaded File to Trash"
                       for w in descendants(window.get_visible_dialog()))
        assert original_run.exists() and original_run.stat().st_mode & 0o111
        assert Path(record.desktop_path).exists()
        window.get_visible_dialog().force_close()
        window.launch(record)
        pump_until(lambda: not window.busy)
        pump_until(lambda: (Path(record.install_dir) / "imported-result").exists())
        assert not (original_app / "imported-result").exists()
        window.run_job(lambda: window.installer.uninstall(record), lambda _: window.refresh(), "Removing imported fixture…")
        pump_until(lambda: not window.busy)
        assert window.stack.get_visible_child_name() == "empty" and original_run.is_file()
        # V1.6 Discover: package managers are mocked; only GTK/worker integration
        # and local fixture AppImage installation are exercised here.
        from tidylinux.catalog.providers import Plan, State
        class MockCatalogProvider:
            installed = set()
            install_calls = []
            def state(self, recipe):
                return State("Installed through RPM / DNF" if recipe.target in self.installed else "Not installed")
            def prepare(self, app, recipe, cancel=None, progress=None):
                assert get_ident() != main_thread
                if recipe.provider=="flatpak":
                    targets=((f"app/{recipe.target}/x86_64/stable","a"*64,12,30),)
                    changes=()
                else:
                    targets=(recipe.target+";fixture-version;x86_64;fedora",)
                    changes=((targets[0],"Install"),)
                return Plan(app.app_id,recipe,"fixture-version","x86_64",None,targets,"Mocked provider plan for GUI verification; no real system package installation.",changes=changes)
            def install(self, plan, approved=False, cancel=None, progress=None):
                assert approved and get_ident() != main_thread
                self.install_calls.append(plan.recipe.target)
                if progress:
                    progress("Mocked package installation",0.5)
                self.installed.add(plan.recipe.target)
                return "Completed mocked package installation"
        provider = MockCatalogProvider()
        window.discover.service.providers = {"dnf":provider,"flatpak":provider}
        discover = window.discover
        with patch.object(discover.service, "inventory", side_effect=AssertionError("Tab switches must not refresh")):
            for tab in ("discover", "installed", "discover"):
                window.content_stack.set_visible_child_name(tab)
                assert not window.busy
            assert not discover.states
        discover.details(discover.service.app("jq"))
        dialog = window.get_visible_dialog()
        status_button = next(w for w in descendants(dialog)
                             if isinstance(w, Gtk.Button) and w.get_label() == "Check Installed Status")
        status_button.emit("clicked")
        pump_until(lambda: not window.busy and "jq" in discover.states)
        assert set(discover.states) == {"jq"}
        window.get_visible_dialog().force_close()
        discover.refresh_button.emit("clicked")
        pump_until(lambda: not window.busy and len(discover.states) == len(discover.service.apps))
        discover.search.set_text("CoDe")
        window.content_stack.set_visible_child_name("installed")
        window.content_stack.set_visible_child_name("discover")
        assert discover.search.get_text() == "CoDe" and not window.busy
        assert any(isinstance(w,Adw.ActionRow) and w.get_title()=="Visual Studio Code" for w in descendants(discover.rows))
        discover.search.set_text("not-a-catalog-application")
        assert not any(isinstance(w,Adw.ActionRow) for w in descendants(discover.rows))
        discover.search.set_text("")
        discover.category.set_selected(6)
        assert any(isinstance(w,Adw.ActionRow) and "Jupyter" in w.get_title() for w in descendants(discover.rows))
        discover.category.set_selected(0)
        python_row = next(w for w in descendants(discover.rows) if isinstance(w,Adw.ActionRow) and w.get_title()=="Python")
        python_logo = next(w for w in descendants(python_row) if isinstance(w,Gtk.Image) and w.get_tooltip_text()=="Python")
        assert python_logo.get_paintable() is not None and python_logo.get_pixel_size()==28
        window.set_default_size(480,360)
        pump_until(lambda: 0 < window.get_width() <= 480)
        if "--screenshots" in sys.argv:
            discover.search.set_text("python")
            window.overlay.dismiss_all()
            window.set_default_size(760,540)
            pump_until(lambda: window.get_width()>480)
        for scheme in (Adw.ColorScheme.FORCE_LIGHT,Adw.ColorScheme.FORCE_DARK):
            style.set_color_scheme(scheme)
            pump_until(lambda: discover.search.get_width()>0)
            assert discover.search.get_width() <= window.get_width()
            capture("discover-dark.png" if style.get_dark() else "discover-light.png")
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        discover.search.set_text("")
        def catalog_plan(app, choice):
            discover.details(app)
            dialog = window.get_visible_dialog()
            selector = next(w for w in descendants(dialog) if isinstance(w,Gtk.DropDown))
            review_button = next(w for w in descendants(dialog) if isinstance(w,Gtk.Button) and w.get_label()=="Review Source")
            assert not review_button.get_sensitive()
            selector.set_selected(choice)
            assert review_button.get_sensitive()
            review_button.emit("clicked")
            pump_until(lambda: not window.busy)
            assert window.get_visible_dialog().get_title()=="Review installation source"
            return window.get_visible_dialog()
        jq_app = discover.service.app("jq")
        review = catalog_plan(jq_app,1)
        capture("catalog-install-review.png")
        next(w for w in descendants(review) if isinstance(w,Gtk.Button) and w.get_label()=="Cancel").emit("clicked")
        assert provider.install_calls==[]
        review = catalog_plan(jq_app,1)
        next(w for w in descendants(review) if isinstance(w,Gtk.Button) and w.get_label()=="Install").emit("clicked")
        pump_until(lambda: not window.busy)
        assert provider.install_calls==["jq"]
        assert discover.states["jq"][0].status=="Installed through RPM / DNF"
        bruno = discover.service.app("bruno")
        review = catalog_plan(bruno,2)  # Explicit Flatpak choice; cancel its plan.
        next(w for w in descendants(review) if isinstance(w,Gtk.Button) and w.get_label()=="Cancel").emit("clicked")
        assert provider.install_calls==["jq"]
        header = bytearray(b"\x7fELF\x02\x01\x01\x00AI\x02"+b"\0"*53)
        header[18:20] = (62).to_bytes(2,"little")
        catalog_bytes = bytes(header)+b"local catalog fixture; never executed"
        catalog_requests = []
        class CatalogNetwork:
            def open(self,request,timeout):
                assert get_ident()!=main_thread
                catalog_requests.append(request.full_url)
                if request.full_url.endswith("/latest"):
                    data = {"draft":False,"prerelease":False,"tag_name":"v1.0","assets":[{"state":"uploaded","id":31,"name":"bruno_x86_64_linux.AppImage","size":len(catalog_bytes),"digest":"sha256:"+hashlib.sha256(catalog_bytes).hexdigest()}]}
                    return Response(json.dumps(data).encode(),request.full_url)
                assert request.full_url.endswith("/assets/31")
                return Response(catalog_bytes,request.full_url)
        discover.service.client = GitHubClient(opener=CatalogNetwork(),machine="x86_64")
        review = catalog_plan(bruno,1)
        assert len(catalog_requests)==1
        selector = next(w for w in descendants(review) if isinstance(w,Gtk.DropDown))
        download_button = next(w for w in descendants(review) if isinstance(w,Gtk.Button) and w.get_label()=="Download for review")
        assert not download_button.get_sensitive()
        selector.set_selected(1)
        download_button.emit("clicked")
        pump_until(lambda: not window.busy)
        review = window.get_visible_dialog()
        assert review.get_title()=="Review installation" and len(catalog_requests)==2
        assert window.installer.registry.inventory()[0]==[]  # Download never installs.
        next(w for w in descendants(review) if isinstance(w,Gtk.Button) and w.get_label()=="Install").emit("clicked")
        pump_until(lambda: window.get_visible_dialog() is not None and window.get_visible_dialog().get_title()=="Application installed")
        record = window.installer.registry.inventory()[0][0]
        assert record.catalog_id=="bruno"
        assert list(window.installer.paths.downloads.iterdir())==[]
        assert discover.service.states(bruno)[0].status=="Installed through TidyLinux"
        window.get_visible_dialog().force_close()
        window.run_job(lambda:window.installer.uninstall(record),lambda _:window.refresh(),"Removing catalog fixture…")
        pump_until(lambda:not window.busy)
        window.content_stack.set_visible_child_name("installed")
        window.about()
        pump_until(lambda: window.get_visible_dialog() is not None)
        window.get_visible_dialog().force_close()
        # File dialog construction is checked without opening a native chooser.
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(Gtk.FileFilter(name="All files", patterns=["*"]))
        Gtk.FileDialog(title="Choose archive", filters=filters)
        window.close()
        print("PASS: native window, empty/list views, review/drop handler, launcher guidance/helper rejection, light/dark compact review, responsive worker/main-thread completion, icon, install, inventory refresh, details, launch, update/replacement review, retained identity, rollback/menu, uninstall with backup, AppImage install/remove, V1.5 import action/read-only inspection/review/themes/copy/launch/uninstall/original preservation, V1.6 Discover/search/categories/provider choice/mock install/state/portable approvals, About, file dialog APIs; V1.2 mocked source confirmation, no startup requests, manual check/statuses, explicit asset/download/install approvals, cancellation cleanup, online rollback; " + trash_result)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
