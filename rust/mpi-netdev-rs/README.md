# Rust network counters for MPI Desktop

Android single-sample and streaming capture share `parse_proc_net_dev(text)`.
It sums RX and TX bytes across non-loopback interfaces and returns
`(None, None)` when a sample has no usable counters. The PyO3 extension
returns Python integers, including totals beyond 64 bits. The Python
reference used for replay lives in [netdev.py](../../mpi/android/netdev.py).

## Use in a development checkout

Activate the Python environment used to run the desktop app and run these
commands from the repository root. The extension builds from source with
rustup and the platform linker. The crate pins the Rust toolchain used for
verification.

```powershell
python -m pip install ./rust/mpi-netdev-rs
python -c "from mpi.android.parsers import parse_proc_net_dev as f; print(f.__module__)"
```

The second command should print `mpi_netdev_rs._native`. Start the usual
`npm run electron:dev` from `frontend/` in the same environment. To restore
the reference parser, run `python -m pip uninstall mpi-netdev-rs` and restart
the app. The Windows release builder compiles and bundles the Rust parser
from the locked sources. Its receipt records the native module, toolchain,
source and license hashes. See the [engine build proof](../../docs/windows-engine-build-proof.md).

## Replay the original behavior

Run from this crate directory. The gate builds the extension, compares the
recorded outputs and checks formatting, Clippy and Rust tests. The recorded
corpus includes synthetic Android interface data, malformed rows, Unicode
whitespace and counters that exceed 64 bits.

```powershell
npx --yes rust-anything@5.0.2 gate .
npx --yes rust-anything@5.0.2 bench .
```

After an intentional change to the Python reference or input set, regenerate
the recording with `npx --yes rust-anything@5.0.2 record . --inputs ../netdev-inputs.jsonl`
and review the changed cases before running the gate again.
