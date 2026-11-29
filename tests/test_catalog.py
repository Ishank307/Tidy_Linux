"""Catalog queries and all provider mutations use local fixtures/mocks only."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
from threading import Event
from unittest import TestCase, mock
import hashlib
import io
import json
import subprocess
import tempfile

from tidylinux.catalog import host_arch, https_url, load_catalog, search
from tidylinux.catalog.providers import DnfProvider, FlatpakProvider, Plan, State
from tidylinux.catalog.service import CatalogService
from tidylinux.cancellation import CancelEvent
from tidylinux.installer import Installer
from tidylinux.models import Cancelled, TidyError
from tidylinux.registry import Paths
from tidylinux.updates import GitHubClient


@contextmanager
def no_network_operation(cancel=None, timeout=120):
    if cancel and cancel.is_set():
        raise Cancelled()
    yield NS(cancel=lambda: None)


class CatalogTests(TestCase):
    def setUp(self):
        self.apps = load_catalog()
        self.raw = json.loads(Path('src/tidylinux/catalog/apps.json').read_text())

    def test_name_keywords_category_case_and_no_matches(self):
        self.assertIn('vscode', [a.app_id for a in search(self.apps,'VS CODE')])
        self.assertIn('jupyter',[a.app_id for a in search(self.apps,'notebook')])
        self.assertIn('podman',[a.app_id for a in search(self.apps,'docker')])
        self.assertIn('postgresql',[a.app_id for a in search(self.apps,'database')])
        self.assertIn('jupyter',[a.app_id for a in search(self.apps,'Python')])
        self.assertTrue(all(a.category=='AI & Machine Learning' for a in search(self.apps,'AI','AI & Machine Learning')))
        self.assertEqual(search(self.apps,'not-a-real-app'),())

    def test_invalid_metadata_duplicates_recipes_arch_and_commands(self):
        variants=[]
        for field,value in [('id','../bad'),('architectures',['mips']),('category','Unknown'),('recipes',[{'provider':'shell','target':'curl | sh','source':'https://example.com'}]),('website','http://example.com'),('recipes',[{'provider':'dnf','target':'--allowerasing','source':'https://packages.fedoraproject.org/'}])]:
            raw=deepcopy(self.raw[:1]); raw[0][field]=value; variants.append(raw)
        variants.append([self.raw[0],self.raw[0]])
        raw=deepcopy(self.raw[:1]); raw[0]['command']='sudo sh'; variants.append(raw)
        for raw in variants:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                load_catalog(raw)
        raw=deepcopy(self.raw[:1]); raw[0]['recipes']=[]
        self.assertEqual(load_catalog(raw)[0].recipes,())

    def test_unsafe_urls_rejected(self):
        for url in ('http://example.com','https://user:pass@example.com','https://example.com:444','https://localhost','https://127.0.0.1','https://[::1]','https://example.com/#secret','https://evil\\example.com','https://example.com/\n'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                https_url(url)

    def test_local_catalog_search_and_construction_never_network(self):
        with mock.patch('tidylinux.updates.build_opener',side_effect=AssertionError('network')):
            self.assertTrue(search(load_catalog(),'git'))


class DnfTests(TestCase):
    def setUp(self):
        self.app=next(a for a in load_catalog() if a.app_id=='jq')
        self.recipe=self.app.recipes[0]
        self.provider=DnfProvider()
        self.addCleanup(mock.patch.stopall)
        mock.patch('tidylinux.catalog.providers.operation',no_network_operation).start()
        mock.patch('tidylinux.catalog.providers.host_arch',return_value='x86_64').start()
        self.client=mock.Mock()
        self.pk=NS(Client=NS(new=lambda:self.client),FilterEnum=NS(NEWEST=16,ARCH=18,NOT_INSTALLED=3),TransactionFlagEnum=NS(ONLY_TRUSTED=1,SIMULATE=2),ExitEnum=NS(SUCCESS=1),InfoEnum=NS(INSTALLING=1,UPDATING=2))
        mock.patch('tidylinux.catalog.providers.packagekit',return_value=self.pk).start()
        self.result=mock.Mock()
        self.result.get_error_code.return_value=None
        self.result.get_exit_code.return_value=1
        pkg=mock.Mock();pkg.get_id.return_value='jq;1.0;x86_64;fedora';pkg.get_info.return_value=1
        self.result.get_package_array.return_value=[pkg]
        self.client.resolve.return_value=self.result
        self.client.install_packages.return_value=self.result

    def test_rpm_database_not_path_presence_and_no_shell(self):
        with mock.patch('subprocess.run',return_value=NS(returncode=0,stdout='jq\n')) as run:
            self.assertEqual(self.provider.state(self.recipe).status,'Installed through RPM / DNF')
            self.assertEqual(run.call_args.args[0],['/usr/bin/rpm','-q','--qf','%{NAME}\n','--','jq'])
            self.assertNotIn('shell',run.call_args.kwargs)
        for result,status in ((NS(returncode=1,stdout='package jq is not installed\n'),'Not installed'),(NS(returncode=2,stdout='db failure'),'Unable to determine')):
            with mock.patch('subprocess.run',return_value=result):
                self.assertEqual(self.provider.state(self.recipe).status,status)

    def test_plan_no_install_then_approval_and_only_trusted_install(self):
        plan=self.provider.prepare(self.app,self.recipe)
        self.assertEqual(self.client.install_packages.call_args.args[0],6)  # Simulation, never installation.
        with self.assertRaises(TidyError): self.provider.install(plan)
        with mock.patch.object(self.provider,'state',side_effect=[State('Not installed'),State('Installed through RPM / DNF')]):
            self.provider.install(plan,approved=True)
        self.assertEqual(self.client.install_packages.call_args.args[0],2)
        self.assertEqual(self.client.install_packages.call_args.args[1],['jq;1.0;x86_64;fedora'])
        self.client.set_interactive.assert_called_with(True)
        self.assertFalse(any('repo_' in call[0] for call in self.client.method_calls))

    def test_missing_third_party_or_ambiguous_package_refused(self):
        for ids in ([],['jq;1.0;x86_64;copr'],['jq;1.0;aarch64;fedora'],['jq;1.0;x86_64;fedora','jq;2.0;x86_64;updates']):
            packages=[]
            for value in ids:
                pkg=mock.Mock();pkg.get_id.return_value=value;packages.append(pkg)
            self.result.get_package_array.return_value=packages
            with self.subTest(ids=ids), self.assertRaises(TidyError): self.provider.prepare(self.app,self.recipe)

    def test_auth_failure_network_timeout_and_duplicate(self):
        plan=self.provider.prepare(self.app,self.recipe)
        error=mock.Mock();error.get_details.return_value='Authentication failed'
        self.result.get_error_code.return_value=error
        with mock.patch.object(self.provider,'state',return_value=State('Not installed')), self.assertRaisesRegex(TidyError,'Authentication'):
            self.provider.install(plan,approved=True)
        self.client.resolve.side_effect=TimeoutError('network timeout')
        with self.assertRaises(TimeoutError): self.provider.prepare(self.app,self.recipe)
        with mock.patch.object(self.provider,'state',return_value=State('Installed through RPM / DNF')), self.assertRaises(TidyError):
            self.provider.install(plan,approved=True)

    def test_cancel_and_forged_plan_rejected(self):
        cancel=Event();cancel.set()
        with self.assertRaises(Cancelled): self.provider.prepare(self.app,self.recipe,cancel)
        plan=self.provider.prepare(self.app,self.recipe)
        with mock.patch.object(self.provider,'state',return_value=State('Not installed')):
            with self.assertRaises(TidyError): self.provider.install(replace(plan,targets=('evil;1;x86_64;thirdparty',)),approved=True)
        self.assertTrue(all(call.args[0]==6 for call in self.client.install_packages.call_args_list))


class FakeOperation:
    def get_ref(self): return 'app/com.usebruno.Bruno/x86_64/stable'
    def get_commit(self): return 'a'*64
    def get_remote(self): return 'flathub'
    def get_download_size(self): return 12
    def get_installed_size(self): return 30
    def get_operation_type(self): return 0


class FakeTransaction:
    def __init__(self): self.callbacks={};self.operations=[FakeOperation()];self.executed=False
    def set_no_interaction(self,value): pass
    def connect(self,name,callback): self.callbacks[name]=callback
    def add_install(self,*args): self.request=args
    def get_operations(self): return self.operations
    def run(self,token):
        if not self.callbacks['ready'](self): raise RuntimeError('Aborted before deployment')
        self.executed=True
        return True


class FlatpakTests(TestCase):
    def setUp(self):
        self.app=next(a for a in load_catalog() if a.app_id=='bruno')
        self.recipe=self.app.recipes[1]
        self.provider=FlatpakProvider()
        self.addCleanup(mock.patch.stopall)
        mock.patch('tidylinux.catalog.providers.operation',no_network_operation).start()
        mock.patch('tidylinux.catalog.providers.host_arch',return_value='x86_64').start()
        self.installation=mock.Mock()
        self.remote=mock.Mock()
        self.remote.get_url.return_value='https://dl.flathub.org/repo/'
        self.remote.get_gpg_verify.return_value=True
        self.remote.get_disabled.return_value=False
        self.installation.get_remote_by_name.return_value=self.remote
        self.installation.list_installed_refs.return_value=[]
        ref=mock.Mock();ref.format_ref.return_value='app/com.usebruno.Bruno/x86_64/stable';ref.get_commit.return_value='a'*64
        self.installation.fetch_remote_ref_sync.return_value=ref
        self.transactions=[]
        def new(*args):
            tx=FakeTransaction();self.transactions.append(tx);return tx
        self.F=NS(Installation=NS(new_user=lambda _:self.installation,new_system=lambda _:self.installation),RefKind=NS(APP=0),Transaction=NS(new_for_installation=new),TransactionOperationType=NS(INSTALL=0,UPDATE=1))
        mock.patch('tidylinux.catalog.providers.flatpak',return_value=self.F).start()

    def test_local_detection_uses_metadata(self):
        self.assertEqual(self.provider.state(self.recipe).status,'Not installed')
        ref=mock.Mock();ref.get_kind.return_value=0;ref.get_name.return_value='com.usebruno.Bruno'
        self.installation.list_installed_refs.return_value=[ref]
        self.assertEqual(self.provider.state(self.recipe).status,'Installed through Flatpak')
        self.installation.fetch_remote_ref_sync.assert_not_called()

    def test_plan_resolves_without_install_and_denies_new_remotes(self):
        plan=self.provider.prepare(self.app,self.recipe)
        self.assertFalse(self.transactions[0].executed)
        self.assertFalse(self.transactions[0].callbacks['add-new-remote']())
        self.assertIsNone(self.transactions[0].callbacks['install-authenticator']())
        with self.assertRaises(TidyError): self.provider.install(plan)
        with mock.patch.object(self.provider,'state',side_effect=[State('Not installed'),State('Installed through Flatpak')]):
            self.provider.install(plan,approved=True)
        self.assertTrue(self.transactions[-1].executed)

    def test_untrusted_missing_remote_and_changed_plan(self):
        self.remote.get_gpg_verify.return_value=False
        with self.assertRaises(TidyError): self.provider.prepare(self.app,self.recipe)
        self.remote.get_gpg_verify.return_value=True
        self.remote.get_url.return_value='https://evil.example/repo/'
        with self.assertRaises(TidyError): self.provider.prepare(self.app,self.recipe)
        self.remote.get_url.return_value='https://dl.flathub.org/repo/'
        plan=self.provider.prepare(self.app,self.recipe)
        with mock.patch.object(self.provider,'state',return_value=State('Not installed')), self.assertRaisesRegex(TidyError,'changed'):
            self.provider.install(replace(plan,targets=()),approved=True)
        self.assertFalse(self.transactions[-1].executed)
        self.installation.get_remote_by_name.side_effect=RuntimeError('missing remote')
        with self.assertRaises(RuntimeError): self.provider.prepare(self.app,self.recipe)


class Response(io.BytesIO):
    headers={}
    def getcode(self): return 200
    def geturl(self): return self.url
    def read1(self,n): return self.read(n)


class CatalogPortableTests(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.installer=Installer(Paths(Path(self.temp.name)/'data'))
        self.app=next(a for a in load_catalog() if a.app_id=='bruno')
        self.recipe=self.app.recipes[0]
        header=bytearray(b'\x7fELF\x02\x01\x01\x00AI\x02'+b'\0'*53);header[18:20]=(62).to_bytes(2,'little')
        self.payload=bytes(header)+b'fixture AppImage; never executed'
        self.requests=[]
        def open_request(request,timeout):
            self.requests.append(request.full_url)
            if request.full_url.endswith('/latest'):
                data={'draft':False,'prerelease':False,'tag_name':'v1.0','assets':[{'state':'uploaded','id':7,'name':'bruno_x86_64_linux.AppImage','size':len(self.payload),'digest':'sha256:'+hashlib.sha256(self.payload).hexdigest()}]}
                body=json.dumps(data).encode()
            else: body=self.payload
            response=Response(body);response.url=request.full_url;return response
        self.client=GitHubClient(opener=NS(open=open_request),machine='x86_64')
        self.flatpak=mock.Mock();self.flatpak.state.return_value=State('Not installed')
        self.service=CatalogService(self.installer,client=self.client,providers={'flatpak':self.flatpak})
        self.addCleanup(mock.patch.stopall)
        mock.patch('tidylinux.catalog.service.host_arch',return_value='x86_64').start()
        mock.patch('tidylinux.catalog.service.shutil.which',return_value=None).start()

    def plan(self): return self.service.prepare(self.app,self.recipe,requested=True)

    def test_gates_no_auto_download_install_then_identity_and_cleanup(self):
        with self.assertRaises(TidyError): self.service.prepare(self.app,self.recipe)
        self.assertEqual(self.requests,[])
        plan=self.plan()
        self.assertEqual(len(self.requests),1)
        self.assertFalse(list(self.installer.paths.apps.iterdir()))
        with self.assertRaises(TidyError): self.service.download(plan,plan.release.assets[0])
        downloaded=self.service.download(plan,plan.release.assets[0],confirmed=True)
        self.assertFalse(list(self.installer.paths.apps.iterdir()))
        with self.assertRaises(TidyError): self.service.install_download(plan,downloaded,'application.AppImage','Bruno')
        record=self.service.install_download(plan,downloaded,'application.AppImage','Bruno',approved=True)
        self.assertEqual(record.catalog_id,'bruno')
        self.assertFalse(downloaded.directory.exists())
        self.assertTrue(Path(record.desktop_path).exists())
        self.assertEqual(self.service.states(self.app)[0].status,'Installed through TidyLinux')
        with self.assertRaises(TidyError): self.plan()
        self.installer.uninstall(record)

    def test_architecture_mismatch_and_cancel(self):
        plan=self.plan()
        cancel=Event();cancel.set()
        with self.assertRaises(Cancelled): self.service.download(plan,plan.release.assets[0],confirmed=True,cancel=cancel)
        # Return a correctly checksummed but wrong-architecture AppImage.
        content=bytearray(self.payload);content[18:20]=(183).to_bytes(2,'little');self.payload=bytes(content)
        plan=self.plan()
        with self.assertRaisesRegex(TidyError,'architecture'):
            self.service.download(plan,plan.release.assets[0],confirmed=True)
        self.assertEqual(list(self.installer.paths.downloads.iterdir()),[])

    def test_corruption_redirects_and_duplicate_providers(self):
        plan=self.plan()
        self.payload=b'corrupted'
        with self.assertRaises(TidyError): self.service.download(plan,plan.release.assets[0],confirmed=True)
        self.assertFalse(list(self.installer.paths.apps.iterdir()))
        self.flatpak.state.return_value=State('Installed through Flatpak')
        with self.assertRaises(TidyError): self.plan()
        self.flatpak.state.return_value=State('Unable to determine')
        with self.assertRaises(TidyError): self.plan()

    def test_unsupported_architecture_and_recipe(self):
        with mock.patch('tidylinux.catalog.service.host_arch',return_value='mips'), self.assertRaises(TidyError): self.plan()
        with self.assertRaises(TidyError): self.service.prepare(self.app,replace(self.recipe,target='evil/project'),requested=True)

    def test_manual_managed_appimage_matching_release_prevents_duplicate(self):
        from tidylinux.archive import inspect_archive
        source=Path(self.temp.name)/'manual.AppImage'
        source.write_bytes(self.payload)
        record=self.installer.install(inspect_archive(source),'application.AppImage','Previously managed')
        self.assertEqual(record.catalog_id,'')
        with self.assertRaisesRegex(TidyError,'already matches'):
            self.plan()
        self.assertEqual(len(self.installer.registry.inventory()[0]),1)
        self.assertEqual(len(self.requests),1)

    def test_immediate_cancel_callback_no_idle_polling(self):
        token=CancelEvent();called=[]
        disconnect=token.connect(lambda:called.append(True))
        token.set();self.assertEqual(called,[True]);disconnect();token.set();self.assertEqual(called,[True])

class CatalogLifecycleTests(TestCase):
    setUp = CatalogPortableTests.setUp
    plan = CatalogPortableTests.plan
    def test_catalog_identity_survives_update_and_rollback(self):
        from tidylinux.archive import inspect_archive
        plan=self.plan()
        downloaded=self.service.download(plan,plan.release.assets[0],confirmed=True)
        record=self.service.install_download(plan,downloaded,'application.AppImage','Bruno',approved=True)
        source=Path(self.temp.name)/'update.AppImage'
        source.write_bytes(self.payload)
        updated=self.installer.update(record,inspect_archive(source),'application.AppImage','2.0')
        self.assertEqual(updated.catalog_id,'bruno')
        restored=self.installer.rollback(updated)
        self.assertEqual(restored.catalog_id,'bruno')
        self.installer.uninstall(restored)
        self.assertTrue(source.exists())

class CatalogIconTests(TestCase):
    def test_bundled_logos_are_offline_validated_and_match_attribution(self):
        from tidylinux.catalog import validate_icon
        icons=Path('src/tidylinux/catalog/icons')
        sources=json.loads((icons/'sources.json').read_text())
        apps=load_catalog()
        self.assertTrue(next(a for a in apps if a.app_id=='python').icon)
        self.assertTrue(next(a for a in apps if a.app_id=='vscode').icon)
        for app in apps:
            if app.icon:
                content=validate_icon(app.icon)
                self.assertEqual(hashlib.sha256(content).hexdigest(),sources[app.app_id]['sha256'])
        self.assertTrue((icons/'LICENSE-DEVICON.txt').exists())
        self.assertTrue((icons/'LICENSE-SIMPLE-ICONS.txt').exists())

    def test_icon_path_active_svg_and_external_resources_are_rejected(self):
        from tidylinux.catalog import validate_icon
        with self.assertRaises(ValueError): validate_icon('../outside.svg')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'icons').mkdir()
            samples=['<svg><script>alert(1)</script></svg>',
                     '<svg><image href="https://evil.example/icon.png"/></svg>',
                     '<svg onload="alert(1)"/>',
                     '<!DOCTYPE svg [<!ENTITY a "x">]><svg/>',
                     '<svg><style>@import "https://evil.example";</style></svg>']
            for content in samples:
                (root/'icons/unsafe.svg').write_text(content)
                with self.subTest(content=content), mock.patch('tidylinux.catalog.files',return_value=root), self.assertRaises(ValueError):
                    validate_icon('unsafe.svg')

class OtherProviderDetectionTests(TestCase):
    def test_native_counterpart_detected_without_install_recipe(self):
        with tempfile.TemporaryDirectory() as directory:
            native=mock.Mock();native.state.return_value=State('Not installed')
            flat=mock.Mock();flat.state.return_value=State('Installed through Flatpak')
            service=CatalogService(Installer(Paths(Path(directory))),providers={'dnf':native,'flatpak':flat})
            gimp=service.app('gimp')
            states=service.states(gimp)
            self.assertTrue(any(s.status=='Installed through Flatpak' for s in states))
            self.assertEqual(flat.state.call_args.args[0].target,'org.gimp.GIMP')
            self.assertEqual(len(gimp.recipes),1)
            with self.assertRaises(TidyError): service.prepare(gimp,gimp.recipes[0],requested=True)

class ExternalStorageProtectionTests(TestCase):
    def test_cleanup_cannot_trash_known_user_flatpak_store(self):
        from tidylinux.cleanup import Cleanup
        with tempfile.TemporaryDirectory() as directory:
            paths=Paths(Path(directory)/'data');paths.prepare()
            folder=paths.data/'flatpak/app/fixture'
            folder.mkdir(parents=True)
            with self.assertRaisesRegex(TidyError,'Flatpak'):
                Cleanup(paths).inspect_folder(folder,requested=True)
            self.assertTrue(folder.exists())

    def test_import_cannot_adopt_known_user_flatpak_store(self):
        from tidylinux.importer import Importer
        with tempfile.TemporaryDirectory() as directory:
            paths=Paths(Path(directory)/'data');paths.prepare()
            folder=paths.data/'flatpak/app/fixture'
            folder.mkdir(parents=True)
            with self.assertRaises(TidyError):
                Importer(Installer(paths)).inspect(folder,requested=True)
            self.assertTrue(folder.exists())
