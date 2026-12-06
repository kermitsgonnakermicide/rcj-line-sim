"""Build a portable Windows ZIP and its SHA-256 checksum."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib


def main():
    if sys.platform != 'win32' or sys.maxsize <= 2**32:
        raise SystemExit('Build on 64-bit Windows with x86-64 Python.')
    import platform
    if platform.machine().lower() not in ('amd64', 'x86_64'):
        raise SystemExit('Use an x86-64 Windows build machine.')

    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    output = root / 'dist' / 'release'
    bundle_name = 'RCJLineStudio'
    bundle = output / bundle_name
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm',
                    '--distpath', output, '--workpath', root / 'build' / 'release',
                    root / 'scripts' / 'RCJLineStudio.spec'], cwd=root, check=True)
    shutil.copyfile(root / 'LICENSE', bundle / 'LICENSE')
    shutil.copyfile(root / 'CHANGELOG.md', bundle / 'CHANGELOG.md')
    archive = Path(shutil.make_archive(str(output / f'{bundle_name}-{version}-windows-x64'), 'zip',
                                      root_dir=output, base_dir=bundle_name))
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='ascii')
    print(archive)


if __name__ == '__main__':
    main()
