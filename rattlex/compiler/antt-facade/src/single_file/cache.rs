// SPDX-License-Identifier: Apache-2.0

//! ARM64 builds consume prebuilt interfaces and MIR bodies. Linux's default
//! development build uses different artifacts, so it still uses sources.

use super::{LIBRARY, Temporary};
use antt_elab::artifact::sha256;
use std::fs;
use std::io;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::Command;

pub(super) fn prepare(
    compiler: &Path,
    library: &Path,
    compiler_hash: &[u8],
) -> io::Result<PathBuf> {
    let bin = compiler
        .parent()
        .ok_or_else(|| io::Error::other("no compiler directory"))?;
    let key = inputs(library, compiler_hash)?;
    let dir = bin.join(format!("stdlib-{}", key.trim_start_matches("sha256:")));
    if dir.symlink_metadata().is_ok() {
        check(&dir, compiler)?;
        return Ok(dir);
    }

    let work = Temporary::create(bin)?;
    eprintln!("Preparing the standard library for Apple Silicon...");
    for (name, dependencies) in LIBRARY {
        for (step, suffix) in [("interface", "rti"), ("bodies", "rtb")] {
            let mut cmd = Command::new(compiler);
            cmd.args([step, "--threads", "3", "--library-crates"])
                .arg(LIBRARY.map(|(n, _)| n).join(","))
                .args(["--crate-name", name, "--output"])
                .arg(work.0.join(format!("{name}.{suffix}")));
            if step == "interface" {
                cmd.arg("--codegen-output")
                    .arg(work.0.join(format!("{name}.rtc")));
            }
            for dep in dependencies {
                cmd.arg("--interface")
                    .arg(work.0.join(format!("{dep}.rti")));
                cmd.arg("--codegen-interface")
                    .arg(work.0.join(format!("{dep}.rtc")));
            }
            if !cmd
                .arg(library.join(format!("{name}/src/lib.rt")))
                .status()?
                .success()
            {
                return Err(io::Error::other(format!("failed to compile {name} {step}")));
            }
        }
    }
    if inputs(library, compiler_hash)? != key {
        return Err(io::Error::other("standard library changed while compiling"));
    }
    fs::write(work.0.join("digest"), artifacts(&work.0)?)?;
    // A complete directory becomes visible in a single operation. If two
    // compilers raced, accept the other result only after checking it.
    match fs::rename(&work.0, &dir) {
        Ok(()) => std::mem::forget(work),
        Err(_) if dir.symlink_metadata().is_ok() => check(&dir, compiler)?,
        Err(e) => return Err(e),
    }
    Ok(dir)
}

fn check(dir: &Path, compiler: &Path) -> io::Result<()> {
    let meta = dir.symlink_metadata()?;
    if !meta.is_dir() || meta.uid() != compiler.metadata()?.uid() || meta.mode() & 0o022 != 0 {
        return Err(io::Error::other(format!(
            "untrusted cache {}",
            dir.display()
        )));
    }
    if fs::read_to_string(dir.join("digest"))? != artifacts(dir)? {
        return Err(io::Error::other(format!("damaged cache {}", dir.display())));
    }
    Ok(())
}

fn artifacts(dir: &Path) -> io::Result<String> {
    let mut bytes = Vec::new();
    for (name, _) in LIBRARY {
        for ext in ["rti", "rtc", "rtb"] {
            let file = dir.join(format!("{name}.{ext}"));
            if !file.symlink_metadata()?.is_file() {
                return Err(io::Error::other(
                    "expected regular standard library cache files",
                ));
            }
            append(&mut bytes, &fs::read(file)?);
        }
    }
    Ok(sha256(&bytes))
}

fn inputs(library: &Path, compiler_hash: &[u8]) -> io::Result<String> {
    let mut bytes = b"rattlex-arm64-macos-stdlib-v1".to_vec();
    append(&mut bytes, compiler_hash);
    for (name, _) in LIBRARY {
        collect(library, &Path::new(name).join("src"), &mut bytes)?;
    }
    Ok(sha256(&bytes))
}

// Several library sources are symlinks to vendored files. Read their contents
// and keep paths relative so moving a complete installation preserves its cache.
fn collect(root: &Path, folder: &Path, bytes: &mut Vec<u8>) -> io::Result<()> {
    let mut entries = fs::read_dir(root.join(folder))?.collect::<Result<Vec<_>, _>>()?;
    entries.sort_by_key(|entry| entry.file_name());
    for entry in entries {
        let relative = folder.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            collect(root, &relative, bytes)?;
        } else if entry.path().is_file() {
            append(bytes, relative.as_os_str().as_encoded_bytes());
            append(bytes, &fs::read(entry.path())?);
        } else {
            return Err(io::Error::other(format!(
                "unexpected input {}",
                relative.display()
            )));
        }
    }
    Ok(())
}

fn append(bytes: &mut Vec<u8>, part: &[u8]) {
    bytes.extend_from_slice(&(part.len() as u64).to_le_bytes());
    bytes.extend_from_slice(part);
}
