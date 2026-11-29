#!/usr/bin/env python3
"""Explicit manual provider acceptance in the named disposable container only.

Never called by unit tests or CI; never executes downloaded vendor binaries.
"""
import os
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,'/repo/src')
if os.environ.get('TIDYLINUX_CONTAINER_TEST') != '1' or not Path('/run/.containerenv').exists():
    raise SystemExit('Disposable container test only')
from tidylinux.catalog import load_catalog
from tidylinux.catalog.providers import DnfProvider, FlatpakProvider
from tidylinux.catalog.service import CatalogService
from tidylinux.installer import Installer
from tidylinux.registry import Paths
from tidylinux.cancellation import CancelEvent
mode=sys.argv[1]
apps=load_catalog()
if mode=='dnf':
    app=next(a for a in apps if a.app_id=='jq')
    provider=DnfProvider()
    assert provider.state(app.recipes[0]).status=='Not installed'
    plan=provider.prepare(app,app.recipes[0],CancelEvent())
    print('Reviewed:',plan,flush=True)
    result=provider.install(plan,approved=True,cancel=CancelEvent())
    assert provider.state(app.recipes[0]).status=='Installed through RPM / DNF'
    print('PASS: actual PackageKit signed jq installation in disposable Fedora 45; interactive Polkit agent not tested.',result,flush=True)
elif mode=='flatpak':
    app=next(a for a in apps if a.app_id=='bruno')
    provider=FlatpakProvider()
    plan=provider.prepare(app,app.recipes[1],CancelEvent())
    print('Reviewed:',plan,flush=True)
    result=provider.install(plan,approved=True,cancel=CancelEvent())
    assert provider.state(app.recipes[1]).status=='Installed through Flatpak'
    print('PASS: actual user Flatpak installation in disposable Fedora 45; no vendor binary executed.',result,flush=True)
elif mode=='portable':
    app=next(a for a in apps if a.app_id=='bruno')
    # Isolate the user directory so the separately tested Flatpak copy is not
    # confused with an installation for this independent acceptance scenario.
    with tempfile.TemporaryDirectory() as directory:
        os.environ['XDG_DATA_HOME']=directory
        installer=Installer(Paths(Path(directory)))
        service=CatalogService(installer)
        plan=service.prepare(app,app.recipes[0],requested=True,cancel=CancelEvent())
        if len(plan.release.assets)!=1:
            raise RuntimeError('Manual asset choice required; probe refuses ambiguous automatic selection')
        asset=plan.release.assets[0]
        print('Explicit test asset:',asset,flush=True)
        downloaded=service.download(plan,asset,confirmed=True,cancel=CancelEvent())
        record=service.install_download(plan,downloaded,'application.AppImage','Bruno acceptance',approved=True,cancel=CancelEvent())
        assert record.catalog_id=='bruno' and Path(record.desktop_path).is_file()
        assert not downloaded.directory.exists()
        installer.uninstall(record)
        print('PASS: actual official Bruno AppImage download, verification, managed install, shortcut, cleanup and uninstall. Vendor binary not executed.',flush=True)
else:
    raise SystemExit('Expected dnf, flatpak or portable')
