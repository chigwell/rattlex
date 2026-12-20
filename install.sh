#!/usr/bin/env bash
# Install a tagged chigwell/rattlex tree and its matching Linux compiler.
set -euo pipefail

usage() {
    echo "Usage: bash install.sh [--binary|--build|--source-only] [latest|vMAJOR.MINOR.PATCH] [directory]" >&2
    exit 2
}

mode=--binary
case ${1:-} in
    --binary|--build|--source-only) mode=$1; shift ;;
esac
(( $# <= 2 )) || usage
tag=${1-latest}
version='^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'
[[ $tag == latest || $tag =~ $version ]] || usage
dest=${2-rattle}
[[ -n $dest && $dest != - ]] || usage
if [[ -e $dest || -L $dest ]]; then
    echo "Choose a new directory. $dest already exists." >&2
    exit 1
fi

if [[ $mode != --source-only ]]; then
    if [[ $(uname -sm) != "Linux x86_64" ]] || ! grep -qw avx2 /proc/cpuinfo; then
        echo "Rattle requires x86-64 Linux with AVX2. Use --source-only to download." >&2
        exit 1
    fi
fi
if [[ $mode == --build ]]; then
    for tool in rustup cargo gcc bazel; do
        command -v "$tool" >/dev/null || { echo "Missing $tool. See rattle/README.md." >&2; exit 1; }
    done
fi

unset CDPATH
tmp=$(mktemp -d)
tmp=$(cd "$tmp" && pwd -P)
trap 'rm -rf -- "$tmp"' EXIT
download() {
    echo "Downloading $1"
    curl --fail --location --proto '=https' --retry 3 --output "$tmp/$2" "$1"
}
repo=https://github.com/chigwell/rattlex
if [[ $tag == latest ]]; then
    # Resolve once so a new release cannot change versions between downloads.
    url=$(curl --proto '=https' -fsSL --retry 3 --head --output /dev/null \
        --write-out '%{url_effective}' "$repo/releases/latest")
    tag=${url#"$repo/releases/tag/"}
    if [[ $url == "$tag" || ! $tag =~ $version ]]; then
        echo "Could not resolve the latest chigwell/rattlex release." >&2
        exit 1
    fi
    echo "Latest release: $tag"
fi
if [[ $mode == --binary ]]; then
    archive=rattle-linux-x86_64.tar.gz
    release="$repo/releases/download/$tag"
    if ! download "$release/SHA256SUMS" SHA256SUMS; then
        echo "Cannot fetch the checksum for $tag. Check the release, retry later or use --build." >&2
        exit 1
    fi
    checksum=$(<"$tmp/SHA256SUMS")
    if [[ ! $checksum =~ ^[0-9a-f]{64}\ \ rattle-linux-x86_64\.tar\.gz$ ]]; then
        echo "Invalid checksum file." >&2
        exit 1
    fi
    download "$release/$archive" "$archive"
    (cd "$tmp" && printf '%s\n' "$checksum" | sha256sum --check --strict -)
    tar -xOzf "$tmp/$archive" rattle > "$tmp/compiler"
    test -s "$tmp/compiler"
fi
download "$repo/archive/refs/tags/$tag.tar.gz" source.tar.gz
mkdir -- "$dest"
cd -- "$dest"
tar -xzf "$tmp/source.tar.gz" --strip-components=1
for file in rattle/MODULE.bazel rattle/bootstrap.sh antt/Cargo.toml x86-model/README.md skills/{rattle,antt}/SKILL.md; do
    [[ -f $file ]] || { echo "Incomplete archive, missing $file" >&2; exit 1; }
done
echo "Extracted chigwell/rattlex $tag in $PWD"
if [[ $mode == --binary ]]; then
    mkdir -p rattle/build
    install -m 755 "$tmp/compiler" rattle/build/rattle
elif [[ $mode == --build ]]; then
    (cd antt && rustup target add x86_64-unknown-linux-musl)
    (cd rattle && ./bootstrap.sh)
fi
if [[ $mode != --source-only ]]; then
    test -x rattle/build/rattle
    echo "Compiler: $PWD/rattle/build/rattle"
fi
echo "Bazel module: $PWD/rattle"
