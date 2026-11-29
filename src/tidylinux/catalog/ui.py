"""Small native Discover view. Search only filters already loaded local data."""
from gi.repository import Adw, Gio, GLib, Gtk, Pango
from importlib.resources import files
from . import CATEGORIES, host_arch, search
from .service import CatalogService

def bounded_selector(strings, width=32):
    selector=Gtk.DropDown.new_from_strings(strings)
    factory=Gtk.SignalListItemFactory()
    factory.connect('setup',lambda _,item:item.set_child(Gtk.Label(xalign=0,ellipsize=Pango.EllipsizeMode.MIDDLE,max_width_chars=width)))
    def bind(_,item):
        text=item.get_item().get_string()
        item.get_child().set_text(text)
        item.get_child().set_tooltip_text(text)
    factory.connect('bind',bind)
    selector.set_factory(factory)
    selector.set_list_factory(factory)
    return selector


class Discover:
    def __init__(self, window):
        from ..window import label, margins
        self.window = window
        self.states = {}
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        try:
            self.service = CatalogService(window.installer)
        except (OSError,ValueError,RecursionError) as exc:
            self.service = None
            self.widget.append(label('Catalog unavailable: '+str(exc)))
            return
        css=Gtk.CssProvider()
        css.load_from_data(b".catalog-logo { background-color: #fafafa; border-radius: 8px; padding: 6px; }")
        Gtk.StyleContext.add_provider_for_display(self.widget.get_display(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        controls = margins(Gtk.Box(spacing=6), 10)
        self.search = Gtk.SearchEntry(placeholder_text='Search apps…', hexpand=True)
        self.search.set_property('width-chars', 12)
        self.search.connect('notify::text', lambda *_: self.render())
        controls.append(self.search)
        self.category = bounded_selector(['All categories', *CATEGORIES], width=14)
        self.category.set_tooltip_text('Filter application category')
        self.category.connect('notify::selected', lambda *_: self.render())
        controls.append(self.category)
        self.refresh_button = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Refresh installed status')
        self.refresh_button.add_css_class('flat')
        self.refresh_button.update_property([Gtk.AccessibleProperty.LABEL], ['Refresh installed status'])
        self.refresh_button.connect('clicked', lambda *_: self.refresh())
        controls.append(self.refresh_button)
        self.widget.append(controls)
        self.rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.rows.add_css_class('boxed-list')
        clamp = Adw.Clamp(maximum_size=720, child=margins(self.rows, 10))
        self.widget.append(Gtk.ScrolledWindow(child=clamp, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.render()

    def refresh(self):
        window = self.window
        if window.busy or self.service is None:
            return
        def done(states):
            self.states = states
            self.render()
        window.run_job(lambda: self.service.inventory(window.cancel,window.report_progress),done,
                       'Reading local installed state…',progress=True)

    def render(self):
        if self.service is None:
            return
        while self.rows.get_first_child():
            self.rows.remove(self.rows.get_first_child())
        index = self.category.get_selected()
        category = CATEGORIES[index-1] if 0 < index <= len(CATEGORIES) else None
        apps = search(self.service.apps,self.search.get_text(),category)
        for app in apps:
            states = self.states.get(app.app_id,())
            installed = next((s for s in states if s.status.startswith('Installed')),None)
            state = installed or (next((s for s in states if s.status == 'Unable to determine'),None))
            status = state.status if state else ('Not installed' if states and app.recipes else 'Setup instructions only' if not app.recipes else 'State not checked')
            providers = ' / '.join(r.provider.upper() for r in app.recipes) or 'Official setup'
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(app.name)
            summary = providers
            if state:
                summary = status
            row.set_subtitle(f'{app.description}\n{summary}')
            row.set_tooltip_text(f'{app.category} · {providers} · {status}')
            row.set_title_lines(1)
            row.set_subtitle_lines(2)
            if app.icon:
                image=Gtk.Image.new_from_file(str(files('tidylinux.catalog').joinpath('icons',app.icon)))
                image.add_css_class('catalog-logo')
            else:
                symbol={'Editors & IDEs':'applications-development-symbolic','AI & Machine Learning':'applications-science-symbolic',
                        'API & Database Tools':'view-list-symbolic','Productivity & Utilities':'document-properties-symbolic'}.get(app.category,'utilities-terminal-symbolic')
                image=Gtk.Image.new_from_icon_name(symbol)
            image.set_pixel_size(28)
            image.set_size_request(40,40)
            image.set_valign(Gtk.Align.CENTER)
            image.set_tooltip_text(app.name)
            row.add_prefix(image)
            if installed and installed.record:
                button = Gtk.Button(label='Open',valign=Gtk.Align.CENTER)
                button.connect('clicked',lambda _,record=installed.record: self.window.launch(record))
            elif installed and app.desktop_id and Gio.DesktopAppInfo.new(app.desktop_id):
                button = Gtk.Button(label='Open',valign=Gtk.Align.CENTER)
                info = Gio.DesktopAppInfo.new(app.desktop_id)
                button.connect('clicked',lambda _,info=info: self.window.run_job(lambda: info.launch([],None),lambda _: None,'Launching external application…',False))
            else:
                button = Gtk.Button(label='Installed' if installed else 'Setup…' if not app.recipes else 'Install…' if status=='Not installed' and app.recipes and host_arch() in app.architectures else 'Details…',valign=Gtk.Align.CENTER)
                button.connect('clicked',lambda _,app=app: self.details(app))
            button.set_tooltip_text(button.get_label()+" "+app.name)
            button.update_property([Gtk.AccessibleProperty.LABEL],[button.get_label()+" "+app.name])
            row.add_suffix(button)
            self.rows.append(row)
        if not apps:
            self.rows.append(Gtk.Label(label='No matching applications',margin_top=24,margin_bottom=24))

    def details(self, app):
        from ..window import label, margins
        if self.window.busy:
            return
        dialog = Adw.Dialog(title=app.name,content_width=500,content_height=430)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        box = margins(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12))
        box.append(label(f'{app.name}\n{app.description}\n{app.category}\nPublisher: {app.publisher}\n{app.website}\n{app.note}'))
        state_lines = self.states.get(app.app_id,())
        if state_lines:
            box.append(label('\n'.join(' · '.join(filter(None, (state.status, state.detail))) for state in state_lines)))
        website = Gtk.Button(label='Open Official Website')
        website.connect('clicked',lambda *_: Gtk.UriLauncher.new(app.website).launch(self.window,None,None))
        box.append(website)
        selector = bounded_selector(['Choose installation provider…']+[r.provider.upper()+' · '+r.target for r in app.recipes])
        if app.recipes and not state_lines:
            def check_state(*_):
                dialog.close()
                def checked(states):
                    self.states[app.app_id] = states
                    self.render()
                    self.details(app)
                self.window.run_job(lambda: self.service.states(app, self.window.cancel), checked,
                                    'Checking installed status…')
            check = Gtk.Button(label='Check Installed Status')
            check.connect('clicked', check_state)
            box.append(check)
        if app.recipes and state_lines:
            box.append(selector)
        action = Gtk.Button(label='Review Source',sensitive=False)
        def selected(*_):
            action.set_sensitive(bool(state_lines) and all(s.status=='Not installed' for s in state_lines) and host_arch() in app.architectures and 0 < selector.get_selected() <= len(app.recipes))
        selector.connect('notify::selected',selected)
        selected()
        def prepare(*_):
            recipe = app.recipes[selector.get_selected()-1]
            dialog.close()
            self.window.run_job(lambda: self.service.prepare(app,recipe,requested=True,cancel=self.window.cancel,progress=self.window.report_progress),
                                lambda plan: self.review(plan), 'Preparing installation plan…',progress=True)
        action.connect('clicked',prepare)
        toolbar.set_content(Gtk.ScrolledWindow(child=box,hscrollbar_policy=Gtk.PolicyType.NEVER))
        if app.recipes and state_lines:
            toolbar.add_bottom_bar(margins(action,12))
        dialog.set_child(toolbar)
        dialog.present(self.window)

    def review(self, plan):
        from ..window import label, margins
        app = self.service.app(plan.app_id)
        dialog = Adw.Dialog(title='Review installation source',content_width=540,content_height=460)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        box = margins(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=12))
        size = 'Not reported by provider' if plan.size is None else GLib.format_size(plan.size)+' (maximum estimate)'
        box.append(label(f'{app.name}\nPublisher: {app.publisher}\nSource: {plan.recipe.source}\nProvider: {plan.recipe.provider.upper()}\nVersion/commit: {plan.version}\nArchitecture: {plan.architecture}\nDownload: {size}\nAdministrator authorization: {"Polkit may prompt" if plan.recipe.provider=="dnf" else "Not required; user installation"}\n{plan.detail}'))
        if plan.changes or plan.targets:
            lines=[]
            if plan.changes:
                for package,action in plan.changes:
                    name,version,arch,repo=package.split(';')
                    lines.append(f'{action}: {name} {version} · {arch} · {repo}')
            elif plan.recipe.provider=='flatpak':
                for ref,commit,download,installed in plan.targets:
                    lines.append(f'{ref}\nCommit {commit[:12]} · download up to {GLib.format_size(download)}')
            else:
                lines=[str(t) for t in plan.targets]
            box.append(label('Reviewed changes:\n'+'\n'.join(lines)))
        selector = None
        action = Gtk.Button(label='Install',sensitive=True)
        if plan.release:
            selector = bounded_selector(['Choose the exact release asset…']+[a.name for a in plan.release.assets])
            box.append(selector)
            asset_label = label('Nothing is downloaded until you select an asset and confirm.')
            box.append(asset_label)
            action.set_label('Download for review')
            action.set_sensitive(False)
            def selected(*_):
                index = selector.get_selected()-1
                valid = 0 <= index < len(plan.release.assets)
                action.set_sensitive(valid)
                if valid:
                    asset = plan.release.assets[index]
                    asset_label.set_text(f'{asset.name}\n{GLib.format_size(asset.size)}\n{asset.compatibility}\nSHA-256: {asset.sha256 or "Not supplied; authenticity not established"}')
            selector.connect('notify::selected',selected)
        def confirmed(*_):
            dialog.close()
            if plan.release:
                asset = plan.release.assets[selector.get_selected()-1]
                self.window.run_job(lambda: self.service.download(plan,asset,confirmed=True,cancel=self.window.cancel,progress=self.window.report_progress),
                    lambda downloaded: self.window.review(downloaded.inspection,version_label=plan.version,downloaded=downloaded,catalog_plan=plan),
                    'Downloading selected AppImage…',progress=True)
            else:
                def completed(message):
                    self.window.toast(message)
                    self.refresh()
                self.window.run_job(lambda: self.service.install(plan,approved=True,cancel=self.window.cancel,progress=self.window.report_progress),
                                    completed,'Installing through '+plan.recipe.provider.upper()+'…',progress=True)
        action.connect('clicked',confirmed)
        buttons = Gtk.Box(spacing=8,homogeneous=True)
        cancel = Gtk.Button(label='Cancel')
        cancel.connect('clicked',lambda *_: dialog.close())
        buttons.append(cancel)
        buttons.append(action)
        toolbar.add_bottom_bar(margins(buttons,12))
        toolbar.set_content(Gtk.ScrolledWindow(child=box,hscrollbar_policy=Gtk.PolicyType.NEVER))
        dialog.set_child(toolbar)
        dialog.present(self.window)
