"""Typed provider adapters. No shells, repository edits or startup requests."""
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Timer
import re
import subprocess

from ..archive import check_cancel
from ..models import TidyError
from . import host_arch


@dataclass(frozen=True)
class State:
    status: str
    detail: str = ''
    record: object = None


@dataclass(frozen=True)
class Plan:
    app_id: str
    recipe: object
    version: str
    architecture: str
    size: int | None
    targets: tuple
    detail: str
    release: object = None
    changes: tuple = ()


@contextmanager
def operation(cancel=None, timeout=120):
    from gi.repository import Gio
    check_cancel(cancel)
    token = Gio.Cancellable()
    disconnect = cancel.connect(token.cancel) if hasattr(cancel, 'connect') else lambda: None
    expired = []
    def deadline():
        expired.append(True)
        token.cancel()
    timer = Timer(timeout, deadline)  # Only an explicit operation deadline.
    timer.daemon = True
    timer.start()
    try:
        yield token
        if expired:
            raise TidyError('Provider operation timed out. Recheck installed state before retrying.')
    except Exception as exc:
        if expired or (cancel and cancel.is_set()):
            raise TidyError('Provider timeout/cancellation requested. The package manager may still finish; recheck local state before retrying.') from exc
        raise
    finally:
        timer.cancel()
        disconnect()


def packagekit():
    import gi
    gi.require_version('PackageKitGlib', '1.0')
    from gi.repository import PackageKitGlib as Pk
    return Pk


class DnfProvider:
    def state(self, recipe):
        try:
            result = subprocess.run(['/usr/bin/rpm','-q','--qf','%{NAME}\n','--',recipe.target],
                                    capture_output=True,text=True,timeout=10,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
            if result.returncode == 0 and recipe.target in result.stdout.splitlines():
                return State('Installed through RPM / DNF')
            if result.returncode == 1 and 'not installed' in result.stdout:
                return State('Not installed')
        except (OSError, subprocess.TimeoutExpired):
            pass
        return State('Unable to determine', 'RPM database query failed.')

    @staticmethod
    def result(result):
        error = result.get_error_code()
        if error:
            raise TidyError(f'PackageKit failed: {error.get_details()}')
        if result.get_exit_code() != packagekit().ExitEnum.SUCCESS:
            raise TidyError('PackageKit did not report success; recheck local state.')
        return result

    def simulate(self, client, targets, token):
        Pk = packagekit()
        flags = (1 << int(Pk.TransactionFlagEnum.ONLY_TRUSTED)) | (1 << int(Pk.TransactionFlagEnum.SIMULATE))
        result = self.result(client.install_packages(flags,list(targets),token,lambda *_: None,None))
        changes = []
        for package in result.get_package_array():
            parts = package.get_id().split(';')
            info = package.get_info()
            if (len(parts)!=4 or parts[2] not in {host_arch(),'noarch'} or parts[3] not in {'fedora','updates'}
                    or info not in {Pk.InfoEnum.INSTALLING,Pk.InfoEnum.UPDATING}):
                raise TidyError('The solver proposes removals, downgrades or changes outside Fedora/updates. Use system Software/DNF for this transaction.')
            changes.append((package.get_id(),'Install' if info==Pk.InfoEnum.INSTALLING else 'Update dependency'))
        changes = tuple(sorted(set(changes)))
        if not changes or len(changes)>200 or not all(any(change[0]==target for change in changes) for target in targets):
            raise TidyError('PackageKit did not provide a complete bounded dependency plan.')
        return changes

    def prepare(self, app, recipe, cancel=None, progress=None):
        Pk = packagekit()
        with operation(cancel) as token:
            client = Pk.Client.new()
            client.set_interactive(False)
            result = self.result(client.resolve((1 << int(Pk.FilterEnum.NEWEST)) | (1 << int(Pk.FilterEnum.ARCH)) | (1 << int(Pk.FilterEnum.NOT_INSTALLED)),
                                                [recipe.target], token, lambda *_: None, None))
            choices = []
            for package in result.get_package_array():
                parts = package.get_id().split(';')
                if len(parts) == 4 and parts[0] == recipe.target and parts[2] in {host_arch(),'noarch'} and parts[3] in {'fedora','updates'}:
                    choices.append(tuple(parts))
            if not choices:
                raise TidyError('No exact package from the approved Fedora/updates repositories is available. No repository will be added.')
            # Resolve NEWEST should give one candidate. Ambiguity is not guessed.
            choices = sorted(set(choices))
            if len(choices) != 1:
                raise TidyError('Multiple Fedora candidates were returned; resolve through system Software/DNF.')
            parts = choices[0]
            changes = self.simulate(client,(';'.join(parts),),token)
            return Plan(app.app_id,recipe,parts[1],parts[2],None,(';'.join(parts),),
                        'PackageKit with Polkit authorization. Only trusted signed packages from Fedora/updates. Reviewed dependencies may be installed/updated; removals and downgrades are refused. No repositories are added. Updates/removal belong to DNF; TidyLinux rollback does not apply.',changes=changes)

    def install(self, plan, *, approved=False, cancel=None, progress=None):
        if not approved:
            raise TidyError('Installation requires explicit approval.')
        if self.state(plan.recipe).status != 'Not installed':
            raise TidyError('Package state changed or is unknown; refresh before installing.')
        if len(plan.targets) != 1 or not isinstance(plan.targets[0],str):
            raise TidyError('Invalid package plan.')
        parts = plan.targets[0].split(';')
        if len(parts) != 4 or parts[0] != plan.recipe.target or parts[2] not in {host_arch(),'noarch'} or parts[3] not in {'fedora','updates'}:
            raise TidyError('Unapproved package source/architecture; review again.')
        Pk = packagekit()
        with operation(cancel, 1800) as token:
            client = Pk.Client.new()
            client.set_interactive(False)
            if self.simulate(client,plan.targets,token) != plan.changes:
                raise TidyError('The dependency plan changed since review. Review again before authorization.')
            client.set_interactive(True)  # Native Polkit agent; never root GUI.
            def changed(value, kind, data=None):
                if cancel and cancel.is_set():
                    token.cancel()
                percent = value.get_percentage()
                if progress:
                    progress('PackageKit: downloading/installing; dependencies managed by Fedora', percent / 100 if 0 <= percent <= 100 else -1)
            self.result(client.install_packages(1 << int(Pk.TransactionFlagEnum.ONLY_TRUSTED), list(plan.targets), token, changed, None))
        if self.state(plan.recipe).status != 'Installed through RPM / DNF':
            raise TidyError('PackageKit finished without confirming installation; refresh local state.')
        return 'Completed: installed through PackageKit. CLI tools are available in your terminal; desktop apps appear in GNOME Applications.'


def flatpak():
    import gi
    gi.require_version('Flatpak', '1.0')
    from gi.repository import Flatpak
    return Flatpak


class FlatpakProvider:
    def state(self, recipe):
        try:
            F = flatpak()
            installations = [('user',F.Installation.new_user(None)),('system',F.Installation.new_system(None))]
            for label, installation in installations:
                for ref in installation.list_installed_refs(None):
                    if ref.get_kind() == F.RefKind.APP and ref.get_name() == recipe.target:
                        return State('Installed through Flatpak', label)
            return State('Not installed')
        except Exception:
            return State('Unable to determine', 'Flatpak metadata is unavailable.')

    def remote(self, token):
        F = flatpak()
        installation = F.Installation.new_user(token)
        remote = installation.get_remote_by_name('flathub',token)
        if remote.get_url() != 'https://dl.flathub.org/repo/' or not remote.get_gpg_verify() or remote.get_disabled():
            raise TidyError('An enabled, signature-verified user Flathub remote at https://dl.flathub.org/repo/ is required. No remote is added or modified.')
        return F, installation

    def transaction(self, installation, recipe, ref, token):
        F = flatpak()
        transaction = F.Transaction.new_for_installation(installation,token)
        transaction.set_no_interaction(True)
        transaction.connect('add-new-remote', lambda *_: False)
        transaction.connect('install-authenticator', lambda *_: None)
        transaction.connect('choose-remote-for-ref',lambda tx,owner,ref,remotes: remotes.index('flathub') if 'flathub' in remotes else -1)
        transaction.connect('basic-auth-start',lambda *_: False)
        transaction.connect('webflow-start',lambda *_: False)
        transaction.add_install('flathub',ref,None)
        return transaction

    @staticmethod
    def targets(transaction):
        result = []
        operations = transaction.get_operations()
        if len(operations) > 200:
            raise TidyError('Flatpak transaction exceeds the review limit.')
        for op in operations:
            if op.get_operation_type() not in {flatpak().TransactionOperationType.INSTALL,flatpak().TransactionOperationType.UPDATE}:
                raise TidyError('Removal/rebase operations are not authorized by this installation.')
            if op.get_remote() != 'flathub' or not re.fullmatch(r'[a-f0-9]{64}',op.get_commit() or ''):
                raise TidyError('Transaction requests a different remote or unverified commit; refused.')
            result.append((op.get_ref(),op.get_commit(),op.get_download_size(),op.get_installed_size()))
        return tuple(sorted(result))

    def prepare(self, app, recipe, cancel=None, progress=None):
        with operation(cancel) as token:
            F, installation = self.remote(token)
            ref = installation.fetch_remote_ref_sync('flathub',F.RefKind.APP,recipe.target,host_arch(),'stable',token)
            transaction = self.transaction(installation,recipe,ref.format_ref(),token)
            captured = []
            def ready(tx):
                try:
                    captured.append(self.targets(tx))
                except Exception:
                    return False
                return False  # Resolve the plan only. No deployment/download.
            transaction.connect('ready', ready)
            try:
                transaction.run(token)
            except Exception:
                if not captured:
                    raise
            if not captured or not captured[0]:
                raise TidyError('Flatpak did not return a reviewable installation plan.')
            return Plan(app.app_id,recipe,ref.get_commit()[:12],host_arch(),sum(t[2] for t in captured[0]),captured[0],
                        'User Flatpak / existing Flathub remote. Includes listed runtimes/related refs. No new remotes or authenticators. Flatpak manages updates/removal; TidyLinux rollback does not apply. Standard Flatpak sandbox support is required; restricted containers can fail and leave installed runtimes.')

    def install(self, plan, *, approved=False, cancel=None, progress=None):
        if not approved:
            raise TidyError('Installation requires explicit approval.')
        if self.state(plan.recipe).status != 'Not installed':
            raise TidyError('Flatpak is already installed or state is unknown; refresh first.')
        with operation(cancel,1800) as token:
            F, installation = self.remote(token)
            app_ref = f'app/{plan.recipe.target}/{plan.architecture}/stable'
            transaction = self.transaction(installation,plan.recipe,app_ref,token)
            rejected = []
            def ready(tx):
                try:
                    if self.targets(tx) != plan.targets:
                        rejected.append('Flatpak plan changed since review; review again.')
                        return False
                    return True
                except Exception as exc:
                    rejected.append(str(exc))
                    return False
            transaction.connect('ready', ready)
            def new_operation(tx, op, value):
                def changed(value):
                    if progress:
                        progress('Flatpak: ' + value.get_status(), -1 if value.get_is_estimating() else value.get_progress() / 100)
                value.connect('changed', changed)
            transaction.connect('new-operation',new_operation)
            try:
                if not transaction.run(token):
                    raise TidyError('Flatpak did not complete the installation.')
            except Exception as exc:
                if rejected:
                    raise TidyError(rejected[0]) from exc
                raise
        if self.state(plan.recipe).status != 'Installed through Flatpak':
            raise TidyError('Flatpak did not confirm installed state; refresh before retrying.')
        return 'Completed: installed through user Flatpak. Launch it from GNOME Applications.'
