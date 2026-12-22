// SPDX-License-Identifier: Apache-2.0

//! Process and filesystem support for the compiler's single-file commands.
//! Stay outside the proof checker. Only the CLI driver calls this unconfined import.

#[cfg(target_os = "macos")]
mod cache;

use std::env;
use std::fs;
use std::io;
use std::os::unix::fs::DirBuilderExt;
use std::os::unix::process::ExitStatusExt;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitStatus};

const LIBRARY: [(&str, &[&str]); 7] = [
    ("core", &[]),
    ("os", &["core"]),
    ("global", &["core"]),
    ("access", &["core", "os"]),
    ("alloc", &["core", "global"]),
    ("heap", &["core", "os", "access", "alloc"]),
    ("std", &["core", "os", "access", "heap", "global", "alloc"]),
];

struct Temporary(PathBuf);

impl Temporary {
    fn create(parent: &Path) -> io::Result<Self> {
        for attempt in 0..128 {
            let path = parent.join(format!(".rattlex-{}-{attempt}", std::process::id()));
            match fs::DirBuilder::new().mode(0o700).create(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e),
            }
        }
        Err(io::Error::other("cannot create a private build directory"))
    }
}

impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

pub fn single_file(action: &str, source: &str, compiler_hash: &[u8]) -> u8 {
    match dispatch(action, source, compiler_hash) {
        Ok(code) => code,
        Err(error) => {
            eprintln!("error: {action}: {error}");
            1
        }
    }
}

fn dispatch(action: &str, source: &str, compiler_hash: &[u8]) -> io::Result<u8> {
    let compiler = env::current_exe()?.canonicalize()?;
    let bin = compiler
        .parent()
        .ok_or_else(|| io::Error::other("missing compiler directory"))?;
    let library = match env::var_os("RATTLEX_LIBRARY") {
        Some(dir) => PathBuf::from(dir),
        None => bin.join("../library"),
    };
    if !library.join("std/src/lib.rt").is_file() {
        return Err(io::Error::other(
            "missing ../library beside the compiler directory. Install matching sources or set RATTLEX_LIBRARY",
        ));
    }
    let library = library.canonicalize()?;
    if library.to_str().is_none_or(|s| s.contains(',')) {
        return Err(io::Error::other("use a UTF-8 library path without commas"));
    }
    if action == "prepare" {
        #[cfg(target_os = "macos")]
        {
            let cache = cache::prepare(&compiler, &library, compiler_hash)?;
            eprintln!("Standard library ready in {}", cache.display());
            return Ok(0);
        }
        #[cfg(not(target_os = "macos"))]
        return Err(io::Error::other("prepare requires Apple Silicon macOS"));
    }
    if !matches!(action, "build" | "run") || source.starts_with('-') || source.contains(',') {
        return Err(io::Error::other(
            "expected a .rt path without commas or a leading dash",
        ));
    }
    let src = Path::new(source);
    if src.extension().is_none_or(|ext| ext != "rt") || !src.is_file() {
        return Err(io::Error::other(format!(
            "expected an existing .rt file: {source}"
        )));
    }
    let output = src.with_extension("");
    let run = action == "run";
    if !run && output.symlink_metadata().is_ok() {
        return Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            format!("refusing to replace {}", output.display()),
        ));
    }
    let parent = if run {
        env::temp_dir()
    } else {
        output.parent().unwrap_or(Path::new(".")).to_owned()
    };
    let work = Temporary::create(&parent)?;
    let program = work.0.join("program");
    #[cfg(target_os = "macos")]
    let cache = cache::prepare(&compiler, &library, compiler_hash)
        .map_err(|e| {
            eprintln!("note: using standard library sources (cache unavailable: {e})");
        })
        .ok();
    #[cfg(not(target_os = "macos"))]
    let cache: Option<PathBuf> = {
        let _ = compiler_hash;
        None
    };

    let mut build = Command::new(compiler);
    build.args(["build", "--unproved"]);
    #[cfg(target_os = "macos")]
    build.args(["--target", "arm64-macos", "--threads", "3"]);
    build
        .args(["--crate-name", "app", "--output"])
        .arg(&program);
    build
        .arg("--library-crates")
        .arg(LIBRARY.map(|(name, _)| name).join(","));
    for (name, dependencies) in LIBRARY {
        if let Some(dir) = &cache {
            build.arg(format!("{name}={}/{name}.rti", dir.display()));
        } else {
            let mut input = format!("{name}={}/{name}/src/lib.rt", library.display());
            for dependency in dependencies {
                input.push(',');
                input.push_str(dependency);
            }
            build.arg(input);
        }
    }
    let status = build.arg(format!("app={source},core,os,std")).status()?;
    if !status.success() {
        return Ok(exit_code(status));
    }
    if run {
        return Ok(exit_code(Command::new(&program).status()?));
    }
    // Publish atomically on the destination filesystem. Never replace a file
    // created by another process while we were compiling, even a dangling link.
    fs::hard_link(&program, &output)?;
    Ok(0)
}

fn exit_code(status: ExitStatus) -> u8 {
    status
        .code()
        .unwrap_or_else(|| 128 + status.signal().unwrap_or(1)) as u8
}
