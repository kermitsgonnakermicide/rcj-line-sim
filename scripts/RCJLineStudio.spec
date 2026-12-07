from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

scripts = Path(SPECPATH).resolve()
python_license = Path(sys.base_prefix) / 'LICENSE.txt'
if not python_license.is_file():
    raise SystemExit(f'Cannot locate the Windows Python license at {python_license}')
notices = [(str(path), 'licenses') for path in (
    scripts.parent / 'LICENSE', scripts / 'Roboto-NOTICE.txt', python_license,
)]
for package in ('numpy', 'opencv-python', 'pillow', 'pyinstaller'):
    notices.extend(copy_metadata(package))
notices.extend(copy_metadata('customtkinter', recursive=True))
analysis = Analysis(
    [str(scripts / 'studio_launcher.py')],
    pathex=[str(scripts.parent)],
    datas=collect_data_files('customtkinter') + collect_data_files('line_sim', includes=['presets/*.json']) + notices,
)
# Studio doesn't read or write video streams. Don't ship OpenCV's optional FFmpeg plugin.
analysis.binaries = [entry for entry in analysis.binaries if 'opencv_videoio_ffmpeg' not in entry[0].lower()]
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    [],
    exclude_binaries=True,
    name='RCJLineStudio',
    console=False,
)
coll = COLLECT(exe, analysis.binaries, analysis.datas, name='RCJLineStudio')
