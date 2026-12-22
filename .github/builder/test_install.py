"""Run install.sh offline against local source and binary release archives."""
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest


INSTALL = Path(__file__).resolve().parents[2] / "install.sh"
REPO = "https://github.com/chigwell/rattlex"
LINUX = "Linux x86_64"
MAC = "Darwin arm64"
DYLIB = "libantt_facade.dylib"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.dest = self.root / "fresh install"
        self.compiler = self.dest / "rattlex/build/rattlex"
        self.urls = self.root / "urls"
        self.urls.touch()
        self.stub("uname", """
case "$1" in
    -sm) echo "$PLATFORM" ;;
    -s) echo "${PLATFORM% *}" ;;
    -m) echo "${PLATFORM#* }" ;;
    *) exit 1 ;;
esac
""")
        self.stub("sysctl", "echo 0\n")
        self.stub("grep", """
case "$*" in
    *avx2*/proc/cpuinfo*) exit 0 ;;
    *) exec /usr/bin/grep "$@" ;;
esac
""")
        self.stub("codesign", "exit 0\n")  # Fixtures are shell scripts.
        if not shutil.which("sha256sum"):  # Simulate Linux on a stock Mac.
            self.stub("sha256sum", 'exec shasum -a 256 "$@"\n')
        self.stub("curl", """
while [ "$#" -gt 0 ]; do
    case "$1" in
        --output|-o) shift; out=$1 ;;
        https://*) url=$1 ;;
    esac
    shift
done
echo "$url" >> "$FIXTURES/urls"
if [ "$PLATFORM" = "Darwin arm64" ] && [ "$out" != /dev/null ]; then
    [ "$(dirname "$(dirname "$out")")" = "$FIXTURES" ] || exit 9
fi
if [ "$url" = "$REPO/releases/latest" ]; then
    echo "$REPO/releases/tag/v0.0.3"
else
    cp "$FIXTURES/${url##*/}" "$out"
fi
""")

    def stub(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/sh\nset -eu\n" + body)
        path.chmod(0o755)

    def archive(self, name, files):
        path = self.root / name
        with tarfile.open(path, "w:gz") as archive:
            for filename, data in files.items():
                member = tarfile.TarInfo(filename)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        return path

    def source(self, tag):
        files = dict.fromkeys(["rattlex/MODULE.bazel", "rattlex/bootstrap.sh",
                               "antt/Cargo.toml", "x86-model/README.md",
                               "skills/rattlex/SKILL.md", "skills/antt/SKILL.md"], b"fixture")
        if tag == "v0.0.3":
            files["macos/compile.py"] = (INSTALL.parent / "macos/compile.py").read_bytes()
        self.archive(f"{tag}.tar.gz", {f"src/{k}": v for k, v in files.items()})

    def binary(self, platform, *, dylib=True, corrupt=False):
        files = {"rattlex": b'#!/bin/sh\necho "$@"\n'}
        if platform == MAC:
            name, sums = "rattlex-macos-arm64.tar.gz", "SHA256SUMS-macos-arm64"
            files["REVISION"] = b"a" * 40 + b"\n"
            if dylib:
                files[DYLIB] = b"facade"
        else:
            name, sums = "rattlex-linux-x86_64.tar.gz", "SHA256SUMS"
            files["COMMIT"] = b"a" * 40 + b"\n"
        archive = self.archive(name, files)
        digest = "0" * 64 if corrupt else hashlib.sha256(archive.read_bytes()).hexdigest()
        (self.root / sums).write_text(f"{digest}  {name}\n")

    def install(self, platform, *args, success=True):
        env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}",
                   FIXTURES=str(self.root), PLATFORM=platform, REPO=REPO)
        result = subprocess.run(["bash", INSTALL, *args, self.dest], env=env, cwd=self.root,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        if not success:
            self.assertFalse(self.compiler.exists())
        return self.urls.read_text().splitlines()

    def test_old_linux_release(self):
        self.source("v0.0.2")
        self.binary(LINUX)
        urls = self.install(LINUX, "--binary", "v0.0.2")
        self.assertIn(f"{REPO}/releases/download/v0.0.2/SHA256SUMS", urls)
        self.assertTrue(os.access(self.compiler, os.X_OK))
        self.assertFalse(self.compiler.with_name(DYLIB).exists())

    def test_latest_mac_release_and_wrapper(self):
        self.source("v0.0.3")
        self.binary(MAC)
        urls = self.install(MAC, "latest")
        self.assertCountEqual(urls, [
            f"{REPO}/releases/latest",
            f"{REPO}/releases/download/v0.0.3/SHA256SUMS-macos-arm64",
            f"{REPO}/releases/download/v0.0.3/rattlex-macos-arm64.tar.gz",
            f"{REPO}/archive/refs/tags/v0.0.3.tar.gz",
        ])
        self.assertEqual(self.compiler.with_name(DYLIB).read_bytes(), b"facade")
        self.assertEqual(list(self.root.glob(".rattlex.*")), [])
        source = self.root / "example.rt"
        source.touch()
        args = subprocess.check_output([
            sys.executable, self.dest / "macos/compile.py",
            "--unproved", source, "-o", self.root / "example",
        ], text=True)
        self.assertIn("--target arm64-macos", args)

    def test_rosetta_uses_native_mac_archive(self):
        self.stub("sysctl", '[ "$*" = "-n hw.optional.arm64" ] && echo 1\n')
        self.source("v0.0.3")
        self.binary(MAC)
        urls = self.install("Darwin x86_64", "latest")
        self.assertIn(f"{REPO}/releases/download/v0.0.3/rattlex-macos-arm64.tar.gz", urls)
        self.assertTrue(self.compiler.samefile(self.dest / "macos/bin/rattlex"))

    def test_unknown_intel_host_is_rejected(self):
        self.stub("sysctl", "exit 1\n")
        self.assertEqual(self.install("Darwin x86_64", "latest", success=False), [])

    def test_mac_rejects_linux_only_tags_and_build(self):
        for args in [("v0.0.2",), ("--build", "v0.0.3")]:
            self.assertEqual(self.install(MAC, *args, success=False), [])

    def test_unsupported_hosts(self):
        self.stub("grep", "exit 1\n")
        for host in [LINUX, "Linux aarch64", "Darwin x86_64"]:
            self.assertEqual(self.install(host, "v0.0.3", success=False), [])

    def test_invalid_signature(self):
        self.stub("codesign", "exit 1\n")
        self.source("v0.0.3")
        self.binary(MAC)
        self.install(MAC, "v0.0.3", success=False)
        self.assertFalse(self.dest.exists())

    def test_source_only_skips_platform_and_binaries(self):
        self.source("v0.0.3")
        urls = self.install("Darwin x86_64", "--source-only", "v0.0.3")
        self.assertEqual(urls, [f"{REPO}/archive/refs/tags/v0.0.3.tar.gz"])
        self.assertTrue((self.dest / "rattlex/MODULE.bazel").is_file())
        self.assertFalse(self.compiler.exists())

    def test_bad_linux_checksum(self):
        self.source("v0.0.3")
        self.binary(LINUX, corrupt=True)
        self.install(LINUX, "v0.0.3", success=False)

    def test_bad_mac_checksum(self):
        self.source("v0.0.3")
        self.binary(MAC, corrupt=True)
        self.install(MAC, "v0.0.3", success=False)

    def test_mac_checksum_must_be_one_line(self):
        self.source("v0.0.3")
        self.binary(MAC)
        sums = self.root / "SHA256SUMS-macos-arm64"
        sums.write_text(sums.read_text() * 2)
        self.install(MAC, "v0.0.3", success=False)

    def test_missing_mac_dylib(self):
        self.source("v0.0.3")
        self.binary(MAC, dylib=False)
        self.install(MAC, "v0.0.3", success=False)


if __name__ == "__main__":
    unittest.main()
