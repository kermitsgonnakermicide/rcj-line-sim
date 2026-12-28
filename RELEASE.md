# Release RCJ Line Studio

**Pushing a matching `vX.Y.Z` tag publishes a public GitHub prerelease automatically.** Branch pushes, pull requests and manual runs of [Simulator checks](.github/workflows/ci.yml) only produce a downloadable `rcj-line-sim-release-candidate` artifact. Nothing uploads to PyPI.

## Prepare a candidate

1. Set `project.version` in `pyproject.toml` to the numeric version without `v`. Start [CHANGELOG.md](CHANGELOG.md) with `# RCJ Line Studio X.Y.Z` and the user-facing notes. The workflow publishes the text up to the next top-level heading.
2. Run the [contributor checks](CONTRIBUTING.md). Wait for CI on the exact commit you intend to tag. Download the candidate from that run and review `notes.md`, the source archive, bundled files and license notices. Check for local runs or private files.
3. In the artifact's `release` directory, compare `Get-FileHash .\*.zip -Algorithm SHA256` with `Get-Content .\*.zip.sha256` in PowerShell. Extract the entire ZIP to a fresh folder. Open `RCJLineStudio.exe`, start a run, check the map and camera, then close Studio and confirm it exits. Keep `_internal` beside the executable. The Windows x64 bundle is unsigned.

## Build locally without publishing

Use a clean checkout, stable Rust and a fresh Windows x64 Python 3.12 virtual environment. The wheel includes the native extension and targets this Python version and platform. The portable ZIP requires no toolchain.

```sh
python .github/release_notes.py
python -m pip install ".[build]"
python -m build
python scripts/package_windows.py
```

`python -m build` builds the wheel from the source archive under `dist/`. Install that wheel in a second fresh environment with `python -m pip install <path-to-wheel>`. Outside the checkout, run `rcj-line-sim --summary-only` and confirm `offset-straight` and `slalom` finish. Run `python -m line_sim.course_check --fixed competition-ring` and repeat with `competition-broken` to verify the packaged presets.

The Windows script rebuilds `dist/release/RCJLineStudio`, extracts the ZIP to a temporary folder and launches and closes Studio before writing the checksum. Use `--output PATH` to build elsewhere.

## Publish

Restrict `v*` tag creation to maintainers. Only the release job needs `contents: write`. After review, substitute the real version and tested commit SHA below. Push only that tag:

```sh
git tag -a vX.Y.Z TESTED_COMMIT_SHA -m "RCJ Line Studio X.Y.Z"
git push origin refs/tags/vX.Y.Z
```

The tag run repeats tests and builds. It rejects version mismatches, verifies the ZIP checksum and publishes that run's ZIP, `.zip.sha256`, `.whl` and `.tar.gz` without rebuilding in the write-enabled job. Check all four downloads and the notes on GitHub Releases.

For a transient failure, inspect Releases for an incomplete draft before retrying the failed job. Do not move a published tag or overwrite its assets. If a fix changes the source, prepare a new version and tag.
