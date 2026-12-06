# Prepare and publish a release

Run the test suite before packaging. The [GitHub Actions workflow](.github/workflows/ci.yml) runs tests on Windows and Linux and produces downloadable packages. It does not publish releases.

To build locally on Windows x64 with Python 3.12:

```sh
python -m pip install ".[build]"
python -m build
python scripts/package_windows.py
```

The version in `pyproject.toml` names the source archive and wheel under `dist/` and the portable ZIP under `dist/release/`. The ZIP includes a SHA-256 sidecar. The app needs its entire `RCJLineStudio` folder after extraction.

Before publishing:

1. Build from the exact revision being released. Review the source archive and ZIP to ensure they contain only distributable files and the current license notices, not local runs, private data or optional robot integrations.
2. Install the wheel in a fresh environment. Run `rcj-line-sim --ideal --controller lighting-skid-gyro --course competition-ring --summary-only` and check that it finishes at the red goal.
3. Extract the ZIP to a fresh folder. Launch Studio, start a run, check the map and camera, then close Studio and verify the process exits. Windows x64 is the only supported frozen build.
4. Check that the version, tag and [release notes](CHANGELOG.md) agree. Create a draft GitHub release pointing to the tested revision. Attach the Windows ZIP and its checksum, the source archive and the wheel. Review the draft before publishing it as a preview. Publishing to PyPI is separate.
