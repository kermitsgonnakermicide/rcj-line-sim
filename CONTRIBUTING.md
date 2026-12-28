# Contributing to RCJ Line Studio

## Set up a checkout

Install Python 3.12+ with Tk and [stable Rust](https://rustup.rs/). Check `cargo --version` in a new terminal. On Windows the default MSVC toolchain needs the Visual Studio C++ build tools and Windows SDK. From the repository root, run `python -m venv .venv`, then activate the environment:

- Windows PowerShell: `.\.venv\Scripts\Activate.ps1`
- macOS or Linux: `source .venv/bin/activate`

Install the project in editable mode and run the default courses:

```sh
python -m pip install -e .
python -m line_sim --summary-only
```

Rerun `python -m pip install -e .` after editing `src/` to rebuild the optimized `_rcj_core` extension. Python controllers need no rebuild. Check that `offset-straight` and `slalom` finish. Launch Studio with `python -m line_sim.studio`.

## Run tests

Run the full suite before submitting a change:

```sh
cargo fmt --check
cargo clippy --locked -- -D warnings
python -m unittest discover -s tests
```

To focus on one file while developing, use `python -m unittest discover -s tests -p "test_line_controller.py"`. The Studio playback test skips when Tk cannot open a window. For UI changes, rerun on a graphical desktop and try the affected controls.

[CI](.github/workflows/ci.yml) runs tests on Windows and Linux with Python 3.12 and 3.14. It also checks the default courses, skid drive, both fixed competition layouts, the installed wheel, and the extracted Windows app.

## Submit a change

- Keep each pull request focused on one change. Explain the problem, what changed, and which checks you ran or skipped.
- For simulator bugs, include the course or seed, controller, drive model, lighting, noise settings, and expected versus actual behavior. Include a command that reproduces the issue when possible.
- Add or extend a test in `tests/` for behavior changes. Use a fixed seed for random courses so failures can be replayed.
- Update the relevant docs when changing the [CLI or controller API](line_sim/README.md), [tile format](line_sim/TILES.md), or [simulation assumptions](SIMULATION_ASSUMPTIONS.md).
- Leave local runs, virtual environments, and build outputs out of the pull request.

For packaging, verification, and publishing, follow [RELEASE.md](RELEASE.md).
