#!/usr/bin/env bash
# Install a tagged chigwell/rattle source tree in a new directory.
set -euo pipefail

usage() {
    echo "Usage: bash install.sh [--source-only] vMAJOR.MINOR.PATCH [directory]" >&2
    exit 2
}

build=yes
if [[ ${1:-} == --source-only ]]; then
    build=no
    shift
fi
(( $# == 1 || $# == 2 )) || usage
tag=$1
[[ $tag =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || usage
dest=${2-rattle}
[[ -n $dest && $dest != - ]] || usage
if [[ -e $dest || -L $dest ]]; then
    echo "Choose a new directory. $dest already exists." >&2
    exit 1
fi

if [[ $build == yes ]]; then
    if [[ $(uname -sm) != "Linux x86_64" ]] || ! grep -qw avx2 /proc/cpuinfo; then
        echo "Building requires x86-64 Linux with AVX2. Use --source-only to download." >&2
        exit 1
    fi
    for tool in rustup cargo gcc bazel; do
        command -v "$tool" >/dev/null || { echo "Missing $tool. See rattle/README.md." >&2; exit 1; }
    done
fi

unset CDPATH
tmp=$(mktemp -d)
tmp=$(cd "$tmp" && pwd -P)
trap 'rm -rf -- "$tmp"' EXIT
url="https://github.com/chigwell/rattle/archive/refs/tags/$tag.tar.gz"
echo "Downloading $url"
curl --fail --location --proto '=https' --retry 3 --output "$tmp/source.tar.gz" "$url"
mkdir -- "$dest"
cd -- "$dest"
tar -xzf "$tmp/source.tar.gz" --strip-components=1
for file in rattle/MODULE.bazel rattle/bootstrap.sh antt/Cargo.toml x86-model/README.md skills/{rattle,antt}/SKILL.md; do
    [[ -f $file ]] || { echo "Incomplete archive, missing $file" >&2; exit 1; }
done
echo "Extracted chigwell/rattle $tag in $PWD"
if [[ $build == yes ]]; then
    (cd antt && rustup target add x86_64-unknown-linux-musl)
    (cd rattle && ./bootstrap.sh)
    test -x rattle/build/rattle
    echo "Compiler: $PWD/rattle/build/rattle"
fi
echo "Bazel module: $PWD/rattle"
