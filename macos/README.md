# Rattlex on Apple Silicon (experimental)

On macOS 15 or newer, [install a prebuilt compiler](../README.md#install-a-release)
from v0.0.3 and [run the example](../README.md#hello-world-on-apple-silicon).
This path needs no Rust toolchain or bootstrap. From the installed tree,
`macos/bin` links to `rattlex/build`. Keep the compiler and its dynamic library together.

## Build and run

For a source build, use a trusted Git checkout. The build executes a third-party
bootstrap compiler and programs produced by an experimental backend.

Use Git, Python 3.11 or newer, Xcode Command Line Tools, and Rust via rustup
with the [pinned AnTT toolchain](../antt/rust-toolchain.toml). Run from the
repository root in a native arm64 terminal with a writable temporary directory
outside the checkout. The first build needs network access.

```sh
python3 -Bu macos/build.py macos/bin
macos/bin/rattlex --help
python3 macos/compile.py --unproved rattlex/tests/programs/hello/src/main.rt -o ./hello
./hello
```

The last command prints `hello`. Choose new output paths for each build.
Keep `libantt_facade.dylib` beside `rattlex`. The single-file helper uses
the standard library from this checkout. It explicitly skips proofs. Use
the low-level compiler for multi-crate builds. To retest a downloaded pair
against the matching checkout, run both checks.

```sh
python3 -B macos/test.py /path/to/rattlex
python3 -B macos/prove.py /path/to/rattlex
```

## What the build checks

1. Export the committed Linux sources at HEAD, including the matching AnTT and
   x86 model, into an isolated directory. Apply the local macOS overlays there.
   Uncommitted compiler changes outside `macos/` are omitted.
2. Check the [bootstrap archive](https://github.com/xymoxy/rattle/releases/tag/v0.1.4-arm64-macos)
   against a pinned SHA-256 and check its ad hoc signatures. Use `--seed ARCHIVE`
   for an existing download. The seed is trusted. This is a seeded rebuild.
3. Build AnTT from source. Use the seed to compile the first Rattlex, adapting
   the old dialect and ABI spelling only in temporary library files. Restore
   the originals before the two Rattlex self-builds. The dynamic library
   is built from this tree's Rust sources and rebuilt when the shims change.
4. Require byte-identical compiler executables and generated shims across the
   last two builds. Test native code signing, output, arithmetic, threads, file
   I/O, x86-64 ELF generation, a valid contract and rejection of a false one.
   Reproducibility does not establish correctness or remove trust in the seed.

AnTT checks the sample against Rattlex MIR using the existing logic. The
ARM64 emitter, Mach-O linker, ABI and Darwin runtime are outside the Linux
backend theorem. Host-dependent behavior such as system calls needs separate
testing. The port does not establish Linux-equivalent verification on macOS.
The Bazel workflow and Docker image target Linux x86-64.
See [NOTICE](NOTICE) for the upstream revision.

[Check Apple Silicon](../.github/workflows/macos.yml) runs manually on the
public repository's main branch. It uploads the checked pair with its Git
revision and a SHA-256 checksum for three days. It does not publish a release.
