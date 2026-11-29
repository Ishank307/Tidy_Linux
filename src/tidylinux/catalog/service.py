"""Catalog orchestration with distinct local-state, plan, download and install gates."""
from dataclasses import replace
import shutil

from . import Recipe, host_arch, load_catalog
from .providers import DnfProvider, FlatpakProvider, Plan, State
from ..archive import check_cancel
from ..models import TidyError
from ..updates import GitHubClient, discard_download, validate_download


class CatalogService:
    def __init__(self, installer, apps=None, client=None, providers=None):
        self.installer = installer
        self.apps = apps if apps is not None else load_catalog()
        self.client = client or GitHubClient()
        self.providers = providers if providers is not None else {'dnf':DnfProvider(), 'flatpak':FlatpakProvider()}

    def app(self, app_id):
        return next(app for app in self.apps if app.app_id == app_id)

    def states(self, app, cancel=None, records=None):
        check_cancel(cancel)
        if records is None:
            records, _ = self.installer.registry.inventory()
        for record in records:
            if record.catalog_id == app.app_id:
                return (State('Installed through TidyLinux', record=record),)
        result = []
        for recipe in app.recipes:
            check_cancel(cancel)
            if recipe.provider in self.providers:
                try:
                    result.append(self.providers[recipe.provider].state(recipe))
                except Exception:
                    result.append(State('Unable to determine', 'Local provider metadata is unavailable.'))
        # Recognize known native counterparts without enabling new recipes.
        # These probes read provider metadata; they never install or add sources.
        if app.app_id=='bruno' and 'dnf' in self.providers:
            result.append(self.providers['dnf'].state(Recipe('dnf','bruno','https://packages.fedoraproject.org/')))
        if app.desktop_id and not any(r.provider=='flatpak' for r in app.recipes) and 'flatpak' in self.providers:
            alternative=self.providers['flatpak'].state(Recipe('flatpak',app.desktop_id.removesuffix('.desktop'),'https://dl.flathub.org/repo/'))
            if alternative.status!='Not installed':
                result.append(alternative)
        if not result:
            result = [State('Not installed') if app.recipes else State('External / setup-only', 'Installed ownership is not inferred for instruction-only entries.')]
        # Executable presence is only an uncertainty signal, never ownership proof.
        if all(state.status == 'Not installed' for state in result) and app.app_id == 'bruno' and shutil.which('bruno'):
            result = [State('Installed externally / unknown ownership', 'Review the existing installation before choosing another provider.')]
        return tuple(result)

    def inventory(self, cancel=None, progress=None):
        states = {}
        records, _ = self.installer.registry.inventory()
        for index, app in enumerate(self.apps):
            check_cancel(cancel)
            states[app.app_id] = self.states(app,cancel,records)
            if progress:
                progress('Reading local package metadata: ' + app.name, index / len(self.apps))
        return states

    def prepare(self, app, recipe, *, requested=False, cancel=None, progress=None):
        if not requested:
            raise TidyError('Preparing installation sources requires an explicit action.')
        if app not in self.apps or recipe not in app.recipes or host_arch() not in app.architectures:
            raise TidyError('Unsupported catalog recipe or host architecture.')
        states = self.states(app,cancel)
        if any(s.status.startswith('Installed') for s in states):
            raise TidyError('This application is already installed; use its existing provider.')
        selected = [s for s in states if s.status == 'Unable to determine']
        # A missing alternate provider does not authorize a provider switch. For
        # portable apps, unknown external state requires review rather than guessing.
        if selected:
            raise TidyError('Unable to establish installed state; repair provider metadata before installing.')
        if recipe.provider != 'github':
            return self.providers[recipe.provider].prepare(app,recipe,cancel,progress)
        release = self.client.release(recipe.source,requested=True,cancel=cancel)
        assets = tuple(a for a in release.assets if a.name.lower().endswith('.appimage') and 'Compatibility unknown' not in a.compatibility)
        if not assets:
            raise TidyError('No Linux AppImage with this host architecture indicated is available. No other asset will be substituted.')
        records, _ = self.installer.registry.inventory()
        if any(record.source_size==asset.size and asset.sha256 and record.checksum==asset.sha256
               for record in records for asset in assets):
            raise TidyError('This release asset already matches a managed installation. Use that existing application instead of creating a duplicate.')
        release = replace(release,assets=assets)
        return Plan(app.app_id,recipe,release.tag,host_arch(),None,(),
                    'Official project GitHub release. Select the exact AppImage. Checksum/size/archive checks do not authenticate the publisher. Download and installation need separate approvals. FUSE/runtime dependencies may be required. Future manual update checks require linking this repository in Update Source; it is not linked automatically.',release)

    def validate_plan(self, plan):
        app = self.app(plan.app_id)
        if plan.recipe not in app.recipes or host_arch() not in app.architectures:
            raise TidyError('Catalog recipe changed; review again.')
        return app

    def install(self, plan, *, approved=False, cancel=None, progress=None):
        if not approved:
            raise TidyError('Installation needs explicit approval.')
        app = self.validate_plan(plan)
        if any(s.status != 'Not installed' for s in self.states(app,cancel)):
            raise TidyError('Installed state changed or is unknown; refresh first.')
        return self.providers[plan.recipe.provider].install(plan,approved=True,cancel=cancel,progress=progress)

    def download(self, plan, asset, *, confirmed=False, cancel=None, progress=None):
        if not confirmed:
            raise TidyError('Downloading needs explicit asset confirmation.')
        app = self.validate_plan(plan)
        if plan.recipe.provider != 'github' or plan.release.repository != plan.recipe.source or asset not in plan.release.assets:
            raise TidyError('The selected asset does not match the reviewed source.')
        if any(s.status != 'Not installed' for s in self.states(app,cancel)):
            raise TidyError('Existing installation or unknown provider state; refresh first.')
        downloaded = self.client.download(self.installer.paths,None,plan.release,asset,for_install=True,confirmed=True,cancel=cancel,progress=progress)
        try:
            from ..importer import architecture
            with downloaded.inspection.source.open('rb') as stream:
                arch = architecture(stream.read(64))
            if downloaded.inspection.format != 'appimage' or arch != host_arch():
                raise TidyError('The downloaded binary architecture/format could not be verified for this host. No substitute is installed.')
        except Exception:
            discard_download(self.installer.paths,downloaded.directory)
            raise
        return downloaded

    def install_download(self, plan, downloaded, executable, name, *, approved=False, cancel=None):
        if not approved:
            raise TidyError('Downloaded installation needs separate approval.')
        app = self.validate_plan(plan)
        if any(s.status != 'Not installed' for s in self.states(app,cancel)):
            raise TidyError('Installed state changed or is unknown; download retained for review.')
        data = validate_download(self.installer.paths,downloaded.directory)
        if (plan.release != downloaded.release or downloaded.asset not in plan.release.assets
                or data['app_id'] != downloaded.app_id or data['repository'] != plan.recipe.source
                or data['asset_id'] != downloaded.asset.asset_id or data['name'] != downloaded.asset.name
                or data['size'] != downloaded.asset.size or data['sha256'] != downloaded.asset.sha256
                or downloaded.inspection.archive_size != downloaded.asset.size
                or (downloaded.asset.sha256 and downloaded.inspection.checksum != downloaded.asset.sha256)
                or downloaded.inspection.source != downloaded.directory / downloaded.asset.name):
            raise TidyError('Download metadata changed; installation refused.')
        from ..importer import architecture
        with downloaded.inspection.source.open('rb') as stream:
            if downloaded.inspection.format != 'appimage' or architecture(stream.read(64)) != host_arch():
                raise TidyError('The approved binary format/architecture is incompatible.')
        record = self.installer.install(downloaded.inspection,executable,name,plan.version,cancel,catalog_id=app.app_id)
        if not any(self.installer.paths.transactions.iterdir()):
            try:
                discard_download(self.installer.paths,downloaded.directory)
            except (OSError,ValueError,TidyError):
                pass
        return record
