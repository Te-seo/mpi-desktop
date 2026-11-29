"""Build and identify MPI's Rust extension in the Windows engine."""
from __future__ import annotations

import hashlib
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import zlib


CRATE = "rust/mpi-netdev-rs"
WRAPPER = "python/mpi_netdev_rs/__init__.py"
MEMBER = "mpi_netdev_rs/_native.pyd"
NOTICES = "licenses/mpi-netdev-rs-NOTICES.txt"
INPUTS = ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs", "src/lib.rs", "src/port.rs", WRAPPER)
VERSION = "1.100.1"
TARGET = "x86_64-pc-windows-msvc"
RUSTC_COMMIT = "20ddd01716a87c0fcf06ae4752d85a4abc15bcdf"
CARGO_COMMIT = "3acc79c0c841844675bc53a605922dbfc441e750"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_inputs(checkout, commit):
    """Read tracked blobs, never an existing extension or a modified source tree."""
    paths = [f"{CRATE}/{name}" for name in INPUTS] + [NOTICES]
    return {p: subprocess.check_output(["git", "show", f"{commit}:{p}"], cwd=checkout) for p in paths}


def proof(inputs, native_hash):
    return {
        "crate": "mpi-netdev-rs", "archive_member": MEMBER, "sha256": native_hash,
        "target": TARGET, "rust_version": VERSION,
        "rustc_commit": RUSTC_COMMIT, "cargo_commit": CARGO_COMMIT,
        "source_sha256": {path: sha(data) for path, data in inputs.items()},
    }


def package_dir(work):
    return work / "rust" / "python" / "mpi_netdev_rs"


def build(inputs, python, work, env):
    crate = work / "rust" / "source"
    for name in INPUTS:
        dest = crate / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(inputs[f"{CRATE}/{name}"])
    rustc = Path(subprocess.check_output(
        ["rustup", "which", "--toolchain", f"{VERSION}-{TARGET}", "rustc"], text=True,
    ).strip()).resolve(strict=True)
    cargo = rustc.with_name("cargo.exe")
    target = work / "rust" / "target"
    # Cargo loads hierarchical .cargo/config even when CARGO_HOME is isolated.
    for parent in (crate, *crate.parents):
        for filename in ("config", "config.toml"):
            require(not (parent / ".cargo" / filename).exists(), f"ambient Cargo configuration under {parent}")
    build_env = dict(env, PATH=str(rustc.parent) + os.pathsep + env["PATH"],
                     RUSTC=str(rustc), CARGO_HOME=str(work / "rust" / "cargo-home"),
                     PYO3_PYTHON=str(python))
    for tool, expected in ((rustc, RUSTC_COMMIT), (cargo, CARGO_COMMIT)):
        identity = subprocess.check_output([str(tool), "-Vv"], cwd=crate, env=build_env, text=True).splitlines()
        require(f"commit-hash: {expected}" in identity and f"host: {TARGET}" in identity
                and f"release: {VERSION}" in identity, f"unreviewed compiler or Cargo: {tool.name}")
    subprocess.run([str(cargo), "fetch", "--locked"], cwd=crate, env=build_env, check=True)
    subprocess.run([str(python), "-I", str(Path(__file__).with_name("rust_engine_notices.py"))],
                   cwd=crate, env=build_env, check=True)
    subprocess.run([str(cargo), "build", "--frozen", "--release", "--target", TARGET,
                    "--target-dir", str(target)], cwd=crate, env=build_env, check=True)
    package = package_dir(work)
    package.mkdir(parents=True)
    shutil.copyfile(crate / WRAPPER, package / "__init__.py")
    native = package / "_native.pyd"
    shutil.copyfile(target / TARGET / "release" / "mpi_netdev_rs.dll", native)
    return proof(inputs, sha(native.read_bytes()))


def archive_hash(engine):
    """Read one named binary from the PyInstaller 6 CArchive without requiring build tools."""
    cookie = struct.Struct("!8sIIII64s")
    entry = struct.Struct("!IIIIBc")
    magic = b"MEI\x0c\x0b\x0a\x0b\x0e"
    with engine.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        footer = data.rfind(magic)
        require(0 <= footer <= len(data) - cookie.size, "missing PyInstaller CArchive cookie")
        _, size, toc_offset, toc_size, _, _ = cookie.unpack_from(data, footer)
        base = footer + cookie.size - size
        cursor = base + toc_offset
        require(0 <= base <= cursor < footer and cursor + toc_size == footer, "invalid CArchive bounds")
        result = None
        while cursor < footer:
            require(cursor + entry.size <= footer, "truncated CArchive entry")
            row_size, offset, length, original, compressed, kind = entry.unpack_from(data, cursor)
            require(entry.size < row_size <= footer - cursor, "invalid CArchive entry length")
            name = data[cursor + entry.size:cursor + row_size].rstrip(b"\0").replace(b"\\", b"/")
            cursor += row_size
            if name.lower() != MEMBER.encode():
                continue
            require(result is None and name == MEMBER.encode() and kind == b"b" and compressed in (0, 1),
                    "unexpected or duplicate Rust extension archive member")
            require(0 < original <= 32 * 1024 * 1024 and 0 < length <= 32 * 1024 * 1024 and
                    offset + length <= toc_offset, "invalid Rust extension archive bounds")
            raw = data[base + offset:base + offset + length]
            if compressed:
                stream = zlib.decompressobj()
                raw = stream.decompress(raw, original + 1)
                require(stream.eof and not stream.unused_data, "invalid Rust extension compression")
            require(len(raw) == original, "Rust extension archive size mismatch")
            result = sha(raw)
        require(result is not None, "Rust extension absent from CArchive")
        return result
