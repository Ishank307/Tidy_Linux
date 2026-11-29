#!/usr/bin/env python3
"""Prepare checked local release assets; never calls GitHub or publishes."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from source_archive import ROOT, version


def prepare(tag, destination, rpm_path=None):
    value = version()
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag) or tag != f'v{value}':
        raise ValueError('Release tag must exactly match the authoritative application version.')
    packages = [rpm_path.resolve()] if rpm_path is not None else sorted((ROOT / 'dist').glob(f'rpmbuild.*/RPMS/noarch/tidylinux-{value}-*.rpm'))
    if len(packages) != 1:
        raise ValueError('Expected exactly one candidate RPM; use a clean build workspace.')
    package = packages[0]
    metadata = subprocess.check_output(['rpm', '-qp', '--qf', '%{NAME} %{VERSION} %{RELEASE} %{ARCH}', str(package)], text=True).strip()
    if not re.fullmatch(rf'tidylinux {re.escape(value)} [0-9]+\.fc45 noarch', metadata):
        raise ValueError('Expected a Fedora 45 noarch RPM with the reviewed version.')
    subprocess.run(['bash', str(ROOT / 'scripts/verify_release.sh'), str(package)], check=True)
    name, package_version, release, arch = metadata.split()
    if package.name != f'{name}-{package_version}-{release}.{arch}.rpm':
        raise ValueError('RPM filename does not match verified package metadata')
    destination.mkdir(parents=True, exist_ok=False)
    copied = destination / package.name
    shutil.copyfile(package, copied)
    major, minor, _ = value.split('.')
    notes = (ROOT / f'docs/V{major}_{minor}_RELEASE_NOTES.md').read_text()
    (destination / 'RELEASE_NOTES.md').write_text(notes + f'\n## Packaged artifact\n\n`{package.name}` · {package.stat().st_size} bytes.\n')
    (destination / 'SUPPORTED_FEDORA.md').write_text(
        f'# Fedora compatibility\n\nFedora 45 only; no other release is claimed tested.\n\n'
        f'```bash\nsha256sum -c SHA256SUMS\nsudo dnf install ./{package.name}\ntidylinux\n```\n\n'
        'Unsigned candidate RPM; checksum verification is not publisher authentication. '
        'DNF resolves system dependencies. Removing the manager preserves XDG user application data.\n')
    sums = []
    for path in sorted(destination.glob('*.rpm')):
        with path.open('rb') as stream:
            checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        sums.append(f'{checksum}  {path.name}')
    (destination / 'SHA256SUMS').write_text('\n'.join(sums) + '\n')
    (destination / (package.name + '.sha256')).write_text('\n'.join(sums) + '\n')
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=destination, check=True)
    print(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--rpm', type=Path, help='Explicit reviewed RPM when multiple local builds exist')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/release')
    args = parser.parse_args()
    prepare(args.tag, args.output, args.rpm)
