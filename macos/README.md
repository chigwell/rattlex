# Rattlex on Apple Silicon (experimental)

On macOS 15 or newer, [install a prebuilt compiler](../README.md#install-a-release)
from v0.0.4 and [run the example](../README.md#hello-world-on-apple-silicon).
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
export RATTLEX_LIBRARY="$PWD/rattlex/library"
macos/bin/rattlex run rattlex/tests/programs/hello/src/main.rt
```

The last command prints `hello`. A release installation locates its own library
and needs no environment variable or Python for single files. Both `run FILE.rt`
and `build FILE.rt` skip proofs. Use only trusted code. The latter creates
`FILE` beside the source and refuses to overwrite an existing file.

On the first invocation, the compiler prepares the standard library. You can
do this ahead of time with `rattlex prepare`. Each cache lives in a
`stdlib-<hash>` directory beside the compiler. Editing the library or changing
the compiler's source hash selects a new cache. A read-only install can use an
existing cache or build directly from sources. To recover a damaged cache,
remove just its reported directory and run `rattlex prepare` again.
Keep `libantt_facade.dylib` beside `rattlex`. The older `macos/compile.py`
helper remains available for v0.0.3 and for custom output paths. Use the
low-level compiler for multi-crate builds. To retest a v0.0.4 or newer pair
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
   I/O, single-file commands, standard library cache invalidation, x86-64 ELF
   generation, a valid contract and rejection of a false one.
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
