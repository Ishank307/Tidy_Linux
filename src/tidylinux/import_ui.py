"""Compact source picker and explicit shallow discovery; no startup work."""
from pathlib import Path
from gi.repository import Adw, GLib, Gtk
from .importer import Importer


def inspect_import(window, path):
    if window.busy:
        return
    importer = Importer(window.installer)
    window.run_job(lambda: importer.inspect(path, requested=True, cancel=window.cancel,
                    progress=window.report_progress),
                    lambda review: window.review(review.inspection, import_review=review),
                    'Inspecting existing application…', progress=True)


def present_import(window):
    from .window import label, margins
    if window.busy:
        return
    dialog = Adw.Dialog(title='Import Existing App', content_width=460)
    toolbar = Adw.ToolbarView()
    toolbar.add_top_bar(Adw.HeaderBar())
    box = margins(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12))
    box.append(label('Copy a portable application into TidyLinux. Original files stay untouched. No install scripts are run.'))
    box.append(label('Choose an app folder or AppImage, or explicitly discover possible apps directly inside a folder such as ~/Applications or ~/.local/opt.'))
    def picker(mode):
        chooser = Gtk.FileDialog(title='Choose AppImage' if mode == 'appimage' else 'Choose folder')
        def selected(chooser, result):
            try:
                file = chooser.open_finish(result) if mode == 'appimage' else chooser.select_folder_finish(result)
                path = file.get_path()
                if not path:
                    window.message('Local files only', 'Select a local application folder or AppImage.')
                    return
            except GLib.Error:
                return
            dialog.close()
            if mode == 'discover':
                def found(results):
                    show_discovery(window, results)
                importer = Importer(window.installer)
                window.run_job(lambda: importer.discover(Path(path), requested=True, cancel=window.cancel,
                               progress=window.report_progress), found, 'Discovering possible applications…', progress=True)
            else:
                inspect_import(window, Path(path))
        if mode == 'appimage':
            chooser.open(window, None, selected)
        else:
            chooser.select_folder(window, None, selected)
    for text, mode in (('Choose Application Folder…', 'folder'), ('Choose AppImage…', 'appimage'), ('Discover in Folder…', 'discover')):
        button = Gtk.Button(label=text)
        button.connect('clicked', lambda _, mode=mode: picker(mode))
        box.append(button)
    toolbar.set_content(box)
    dialog.set_child(toolbar)
    dialog.present(window)


def show_discovery(window, results):
    from .window import label, margins
    dialog = Adw.Dialog(title='Possible applications', content_width=540, content_height=420)
    toolbar = Adw.ToolbarView()
    toolbar.add_top_bar(Adw.HeaderBar())
    box = margins(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12))
    box.append(label(f'{len(results)} items reviewed. Shallow discovery does not establish compatibility. Select Inspect for a bounded, read-only inspection.'))
    for path, classification, reason in results:
        box.append(label(f'{path}\n{classification}\n{reason}'))
        if classification in {'Possible portable application', 'Recognized portable application'}:
            inspect = Gtk.Button(label=f'Inspect {path.name}')
            inspect.connect('clicked', lambda _, path=path: (dialog.close(), inspect_import(window, path)))
            box.append(inspect)
    toolbar.set_content(Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER))
    dialog.set_child(toolbar)
    dialog.present(window)
