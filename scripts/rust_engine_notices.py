"""Regenerate or check the notices for the Windows Rust extension after cargo fetch --locked."""

import argparse
import hashlib
import os
import re
import subprocess
import tarfile
import tomllib
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
CRATES = tuple(ROOT / "rust" / name for name in ("mpi-netdev-rs", "mpi-axml-rs"))
NOTICES = ROOT / "licenses" / "mpi-netdev-rs-NOTICES.txt"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"

# The publisher's standard-library copyright report and the in-tree license
# terms it references, from the Rust 1.100.1 x86_64-pc-windows-msvc toolchain.
RUST_DOCUMENTS = {
    "COPYRIGHT-library.html": "626556344c12679d7cab2c1aa2ce80de01937b62c2c88c62f0650a469be18799",
    "licenses/Apache-2.0.txt": "074e6e32c86a4c0ef8b3ed25b721ca23aca83df277cd88106ef7177c354615ff",
    "licenses/MIT.txt": "b85dcd3e453d05982552c52b5fc9e0bdd6d23c6f8e844b984a88af32570b0cc0",
    "licenses/LLVM-exception.txt": "e34c58338bd89d43e709e226610d8f32b3e3c47f4ad9a99a8dc1d4ac7842488e",
    "licenses/Unicode-3.0.txt": "f5062c9a188d81dfe66b56db4182dcf9e4b17c0d9b0d311a8e20b3a1b075c443",
    "licenses/BSD-2-Clause.txt": "f32fb3b417a194167cfad068223fc975ba96c5960513a10f66a3c28720aec1df",
}


def check_digest(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {name}")


def text_ref(texts, body):
    normalized = "\n".join(line.rstrip() for line in body.strip().splitlines())
    if not normalized:
        raise ValueError("Empty publisher notice")
    number = texts.setdefault(normalized, len(texts) + 1)
    return f"[Text {number}]"


def crate_notices(packages, cache, texts):
    sections = []
    for package in packages:
        name, version = package["name"], package["version"]
        if package.get("source") != REGISTRY:
            raise ValueError(f"Unsupported crate source: {name}")
        crate = f"{name}-{version}"
        filename = f"{crate}.crate"
        archives = sorted(cache.glob(f"index.crates.io-*/{filename}"))
        if not archives:
            raise ValueError(f"Missing {filename}; run cargo fetch --locked for the engine crates")
        with archives[0].open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != package["checksum"]:
                raise ValueError(f"Cargo.lock checksum mismatch: {filename}")
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r:gz") as archive:
                manifest = tomllib.loads(archive.extractfile(f"{crate}/Cargo.toml").read().decode())
                meta = manifest["package"]
                if (meta["name"], meta["version"]) != (name, version):
                    raise ValueError(f"Package identity mismatch: {filename}")
                sections += ["", crate, f"https://crates.io/crates/{name}/{version}",
                             f"Cargo archive SHA-256: {package['checksum']}", f"License: {meta['license']}"]
                for author in meta.get("authors", []):
                    sections.append(f"Author: {author}")
                notices = sorted(m.name for m in archive if m.isfile() and
                                 re.fullmatch(r"(?:licen[cs]e|notice|copying|copyright|authors)(?:[-.].*)?",
                                              PurePosixPath(m.name).name, re.I))
                if not notices:
                    raise ValueError(f"Missing publisher license text: {filename}")
                for path in notices:
                    body = archive.extractfile(path).read().decode()
                    sections.append(f"{path}: {text_ref(texts, body)}")
    return sections


class StandardLibraryReport(HTMLParser):
    """Keep the publisher's attribution table and index identical preformatted license texts."""

    def __init__(self, texts):
        super().__init__()
        self.texts = texts
        self.paragraphs = []
        self.pre = None

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self.pre = []

    def handle_data(self, data):
        (self.paragraphs if self.pre is None else self.pre).append(data)

    def handle_endtag(self, tag):
        if tag == "pre":
            self.paragraphs.append(text_ref(self.texts, "".join(self.pre)))
            self.pre = None


def render():
    channels = {tomllib.loads((crate / "rust-toolchain.toml").read_text(encoding="utf-8"))["toolchain"]["channel"]
                for crate in CRATES}
    if len(channels) != 1:
        raise ValueError("Engine crates must share the pinned Windows Rust toolchain")
    channel = channels.pop()
    rustc = subprocess.check_output(["rustc", "-vV"], cwd=CRATES[0], text=True).splitlines()
    if f"release: {channel}" not in rustc or "host: x86_64-pc-windows-msvc" not in rustc:
        raise ValueError("Generate with the crate's pinned Windows x64 toolchain")
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], cwd=CRATES[0], text=True).strip())
    cache = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry" / "cache"
    packages = {}
    for crate in CRATES:
        lock = tomllib.loads((crate / "Cargo.lock").read_text(encoding="utf-8"))
        for package in lock["package"]:
            if package["name"] == crate.name and "source" not in package:
                continue
            key = (package["name"], package["version"])
            previous = packages.setdefault(key, package)
            if (package.get("source"), package.get("checksum")) != (previous.get("source"), previous.get("checksum")):
                raise ValueError(f"Inconsistent locked dependency identity: {key}")
    texts = {}
    sections = [
        "MPI Windows measurement engine — Rust third-party notices",
        "Cargo dependencies, including build tools and conditional targets, from mpi-netdev-rs/Cargo.lock and mpi-axml-rs/Cargo.lock",
    ]
    sections.extend(crate_notices([packages[k] for k in sorted(packages)], cache, texts))
    sections += ["", f"Rust {channel} standard library (std, core and alloc)",
                 "This section includes the publisher's distribution-wide standard library attributions."]
    for filename, digest in RUST_DOCUMENTS.items():
        data = (sysroot / "share" / "doc" / "rust" / filename).read_bytes()
        check_digest(data, digest, filename)
        sections += ["", f"{filename} (source SHA-256: {digest})"]
        if filename.endswith(".html"):
            report = StandardLibraryReport(texts)
            report.feed(data.decode())
            report.close()
            sections.extend(line.strip() for line in "".join(report.paragraphs).splitlines() if line.strip())
        else:
            sections.append(text_ref(texts, data.decode()))
    sections += ["", "Publisher license and attribution texts"]
    for body, number in texts.items():
        sections.extend(["", f"[Text {number}]", body])
    return ("\n".join(sections) + "\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace the checked-in notices with the generated copy")
    options = parser.parse_args()
    expected = render()
    if options.write:
        NOTICES.write_bytes(expected)
    elif NOTICES.read_bytes() != expected:
        parser.exit(1, "Rust notices differ from the pinned sources; regenerate with --write.\n")
    print(f"{NOTICES.name}  {hashlib.sha256(expected).hexdigest()}")
