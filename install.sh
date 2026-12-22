#!/usr/bin/env bash
# Install a tagged chigwell/rattlex tree and its native compiler.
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
dest=${2-rattlex}
[[ -n $dest && $dest != - ]] || usage
if [[ -e $dest || -L $dest ]]; then
    echo "Choose a new directory. $dest already exists." >&2
    exit 1
fi

if [[ $mode != --source-only ]]; then
    platform=$(uname -sm)
    # A translated shell reports x86_64 even when the host can run native ARM64.
    if [[ $platform == "Darwin x86_64" && $(sysctl -n hw.optional.arm64 2>/dev/null || :) == 1 ]]; then
        platform="Darwin arm64"
    fi
    case $platform in
        "Linux x86_64")
            grep -qw avx2 /proc/cpuinfo || { echo "Linux requires AVX2." >&2; exit 1; }
            archive=rattlex-linux-x86_64.tar.gz
            sums=SHA256SUMS
            ;;
        "Darwin arm64")
            if [[ $mode == --build ]]; then
                echo "For a macOS source build, use macos/build.py in a Git checkout. See macos/README.md." >&2
                exit 1
            fi
            archive=rattlex-macos-arm64.tar.gz
            sums=SHA256SUMS-macos-arm64
            ;;
        *)
            echo "Use x86-64 Linux with AVX2 or an Apple Silicon Mac. For sources use --source-only." >&2
            exit 1
            ;;
    esac
fi
if [[ $mode == --build ]]; then
    for tool in rustup cargo gcc bazel; do
        command -v "$tool" >/dev/null || { echo "Missing $tool. See rattlex/README.md." >&2; exit 1; }
    done
fi

unset CDPATH
if [[ $mode == --binary && $platform == "Darwin arm64" ]]; then
    # Keep downloads and extraction on the chosen volume, even on an external disk.
    parent=$(cd -- "$(dirname -- "$dest")" && pwd -P)
    tmp=$(mktemp -d "$parent/.rattlex.XXXXXXXX")
else
    tmp=$(mktemp -d)
    tmp=$(cd "$tmp" && pwd -P)
fi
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
tool=rattlex
if [[ $mode == --binary && $platform == "Darwin arm64" && $tag =~ ^v0\.0\.[012]$ ]]; then
    echo "The first macOS ARM64 binary release is v0.0.3. Use --source-only for $tag." >&2
    exit 1
fi
# The immutable first source archive predates the language rename.
if [[ $tag == v0.0.0 ]]; then
    if [[ $mode == --binary ]]; then
        echo "$tag is source-only. Use --source-only or --build for the original toolchain." >&2
        exit 1
    fi
    tool=rattle
fi
if [[ $mode == --binary ]]; then
    release="$repo/releases/download/$tag"
    if ! download "$release/$sums" "$sums"; then
        echo "Cannot fetch $sums for $tag. Check the release for your platform or retry later." >&2
        exit 1
    fi
    checksum=$(<"$tmp/$sums")
    hash='^([0-9a-f]{64})  '
    if [[ ! $checksum =~ $hash || $checksum != "${BASH_REMATCH[1]}  $archive" ]]; then
        echo "Invalid checksum file." >&2
        exit 1
    fi
    download "$release/$archive" "$archive"
    if [[ $platform == "Linux x86_64" ]]; then
        (cd "$tmp" && printf '%s\n' "$checksum" | sha256sum --check --strict -)
    else
        (cd "$tmp" && printf '%s\n' "$checksum" | shasum -a 256 --check -)
        tar -xOzf "$tmp/$archive" libantt_facade.dylib > "$tmp/libantt_facade.dylib"
        test -s "$tmp/libantt_facade.dylib"
        codesign --verify "$tmp/libantt_facade.dylib"
    fi
    tar -xOzf "$tmp/$archive" rattlex > "$tmp/compiler"
    test -s "$tmp/compiler"
    if [[ $platform == "Darwin arm64" ]]; then
        codesign --verify "$tmp/compiler"
    fi
fi
download "$repo/archive/refs/tags/$tag.tar.gz" source.tar.gz
mkdir -- "$dest"
cd -- "$dest"
tar -xzf "$tmp/source.tar.gz" --strip-components=1
for file in "$tool/MODULE.bazel" "$tool/bootstrap.sh" antt/Cargo.toml x86-model/README.md "skills/$tool/SKILL.md" skills/antt/SKILL.md; do
    [[ -f $file ]] || { echo "Incomplete archive, missing $file" >&2; exit 1; }
done
echo "Extracted chigwell/rattlex $tag in $PWD"
if [[ $mode == --binary ]]; then
    mkdir -p rattlex/build
    install -m 755 "$tmp/compiler" rattlex/build/rattlex
    if [[ $platform == "Darwin arm64" ]]; then
        test -f macos/compile.py
        install -m 755 "$tmp/libantt_facade.dylib" rattlex/build/libantt_facade.dylib
        ln -s ../rattlex/build macos/bin
    fi
elif [[ $mode == --build ]]; then
    (cd antt && rustup target add x86_64-unknown-linux-musl)
    (cd "$tool" && ./bootstrap.sh)
fi
if [[ $mode != --source-only ]]; then
    test -x "$tool/build/$tool"
    echo "Compiler: $PWD/$tool/build/$tool"
fi
echo "Bazel module: $PWD/$tool"
