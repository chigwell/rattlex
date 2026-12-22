<p align="center">
  <img src="logo-transparent.png" width="160" alt="Rattlex">
</p>

<h1 align="center">Rattlex</h1>

Rattlex is a Rust-like systems language with contracts and proofs written in [AnTT](antt/README.md). Its verified backends compile programs from the compiler’s intermediate representation (MIR) to x86-64 Linux executables.

[Language guide](rattlex/docs/GUIDE.md) · [Releases](https://github.com/chigwell/rattlex/releases) · [Contributing](CONTRIBUTING.md)

## Getting started

[Install a prebuilt compiler](#install-a-release) on Linux x86-64 or Apple Silicon.
For a first program, use [Docker on Linux](#hello-world-with-docker) or
[run the native macOS example](#hello-world-on-apple-silicon).

### Hello World with Docker

Run this in an empty directory on x86-64 Linux with AVX2, Bash and Docker.

```bash
image=rattlex/rattlex:v0.0.1
docker pull --platform linux/amd64 "$image"

cat > hello.rt <<'EOF'
fn main() {
    println!("Hello, world!");
}
EOF

docker run --rm --platform linux/amd64 --network none --user "$(id -u):$(id -g)" -v "$PWD:/work" "$image" build hello.rt
docker run --rm --platform linux/amd64 --network none --user "$(id -u):$(id -g)" -v "$PWD:/work:ro" --entrypoint /work/hello "$image"
```

This prints `Hello, world!`. Docker’s `build` shortcut skips proofs (`--unproved`). For verification, use the [Bazel workflow](rattlex/README.md#getting-started).

### Install a release

Run the [installer](install.sh) in a directory without a `rattlex/` subdirectory.
Both platforms need Bash, curl and tar.

- **Linux x86-64** requires AVX2 and GNU coreutils.
- **macOS ARM64** requires an Apple Silicon Mac running macOS 15 or newer.
  Use a native terminal (`uname -m` should print `arm64`). The installer uses
  the system `shasum` and `codesign`. The example below needs Python 3.11+.
  To use an external drive, pass a new directory there as the last argument,
  for example `bash install-rattlex.sh v0.0.3 /Volumes/Elements/rattlex`.
  Downloads and extraction use the destination volume.

```bash
curl -fsSL https://raw.githubusercontent.com/chigwell/rattlex/main/install.sh -o install-rattlex.sh &&
  bash install-rattlex.sh latest &&
  ./rattlex/rattlex/build/rattlex --help
```

Replace `latest` with `v0.0.3` to pin the first release with both binaries.
The installer verifies the archive checksum and installs the compiler and
matching source tree together. Keep that directory intact. On macOS the
compiler loads `libantt_facade.dylib` from the same directory as the executable.
The Linux Bazel module lives in the inner `rattlex/rattlex/` directory.

### Hello World on Apple Silicon

From the same directory, compile the bundled example and run it.

```bash
python3 rattlex/macos/compile.py --unproved rattlex/rattlex/tests/programs/hello/src/main.rt -o ./hello
./hello
```

This prints `hello`. Choose a new output path on each run. The helper skips
proofs. The [experimental macOS port](macos/README.md) can check contracts at
the MIR level. The ARM64 backend and Darwin runtime are outside the x86-64
Linux verification theorem. For a source build on Mac use the
[Git checkout instructions](macos/README.md#build-and-run). The installer’s
`--build` option and the Docker image target Linux x86-64.

## Manage dependencies with rpack

From the installation’s parent directory, create a project and add [rattle-json](https://github.com/chigwell/rattle-json). [rpack](https://github.com/chigwell/rpack) requires Python 3.11+ and Git.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'https://github.com/chigwell/rpack/archive/refs/tags/v0.2.0.tar.gz'
mkdir my_app && cd my_app
rpack init --name my_app --toolchain ../rattlex/rattlex
rpack add rattle_json --git https://github.com/chigwell/rattle-json.git --version '^0.2.0'
rpack check
rpack tree
```

rpack resolves dependencies and writes Bazel overrides. Add `@rattle_json//:rattle_json` to your target’s `deps` in `BUILD.bazel`. See the [complete application example](https://github.com/chigwell/rattle-json#install-with-rpack).

## Create your own package

The [Cookiecutter template](https://github.com/chigwell/cookiecutter-rattlex-package) generates a library, a contract and proof, unit tests, and a separate app that imports your library through rpack.

Start in a fresh directory with Python 3.11+ and Git. Replace `your-account` with your GitHub username or organization.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install cookiecutter==2.6.0
cookiecutter --no-input gh:chigwell/cookiecutter-rattlex-package \
  project_slug=example_math github_owner=your-account
cd example_math
```

Edit `src/lib.rt`, `specs/Lib.antt` and `proofs/Lib.antt`. On [a supported Linux host](https://github.com/chigwell/cookiecutter-rattlex-package#check-the-result), install the tools and check the package.

```bash
bash scripts/bootstrap.sh
bash scripts/check.sh
```

## Explore verification

Rattlex functions are annotated with `requires` and `ensures` contracts, which are expressed in AnTT. For example, this accessor of [a `Vec`](rattlex/tests/programs/vec/vec/src/lib.rt) has no bounds check, since each caller proves that the index is in bounds.

```rattlex
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

The frontend that translates source to MIR is trusted. Rattlex has not been security audited. Avoid using it in production or with untrusted inputs. See the [threat model](rattlex/docs/THREAT_MODEL.md) for assumptions and known gaps.

- Learn from the [AnTT primer](antt/docs/primer.md), [verified compiler](rattlex/examples/exprc/README.md) and [ray tracer](rattlex/examples/ray_tracer/README.md).
- [Build from source](rattlex/README.md#building-from-source) or explore the [x86 model](x86-model/README.md).

## Project and license

Rattlex is an independently maintained fork of Anthropic’s Rattle. See the [acknowledgments](ACKNOWLEDGMENTS.md).

The original upstream code is Copyright 2026 Anthropic PBC. Rattlex modifications and additions are Copyright 2026 Eugene Evstafev.

The upstream code and the Rattlex modifications and additions are available under the [Apache License 2.0](LICENSE), except where a folder's `NOTICE` or license file says otherwise. [`NOTICE`](NOTICE) lists the notices for the work of others.
