"""Check the release identity before building and select only this version's notes."""

import os
from pathlib import Path
import re
import tomllib


version = tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version']
if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
    raise SystemExit('Expected a numeric X.Y.Z project version')
if os.getenv('GITHUB_REF_TYPE') == 'tag' and os.environ['GITHUB_REF_NAME'] != f'v{version}':
    raise SystemExit(f'Expected tag v{version} for this revision')

changelog = Path('CHANGELOG.md').read_text(encoding='utf-8')
heading, _, body = changelog.partition('\n')
notes = body.partition('\n# ')[0].strip()
if heading != f'# RCJ Line Studio {version}' or not notes:
    raise SystemExit(f'Add release notes for {version} at the top of CHANGELOG.md')

Path('dist').mkdir(exist_ok=True)
Path('dist/notes.md').write_text(notes + '\n', encoding='utf-8')
