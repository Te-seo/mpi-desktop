# Android application labels

MPI Desktop loads these PyO3 bindings from `mpi.android.axml`. The native parser borrows APK member bytes for each call. Python code keeps its call signatures and the reference parser handles unusual buffer or integer-like objects. In development the module imports the Python reference when the extension is absent. The Windows frozen engine requires the extension.

Build for a development interpreter with `python -m pip install ./rust/mpi-axml-rs` from the repository root. The Windows release builder compiles both locked parser crates and records their source and archive hashes.

Run Rust Anything 5.0.2 from this directory with `build .`, `diff . --json`, `bench . --json` and `gate . --json`. The checked-in corpus was recorded before the implementation. Its reference now lives byte-for-byte in `mpi/android/_reference/axml.py`. To update it after a reviewed behavior change, use a Python environment without the extension, set `PYTHONPATH` to the checkout and run `rust-anything record . --inputs inputs.jsonl --from-tests -- python -m pytest <absolute-path-to-tests/test_axml.py>`.
