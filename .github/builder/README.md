# Linux release builder

The [release workflow](../workflows/release.yml) calls [Linux compiler](../workflows/compiler.yml) for each published merge tag. Only `chigwell/rattle` on `main` can use the `rattle-builder` environment. A direct push does not create a release. A scheduled run checks for missing assets at minutes 17 and 47 of each hour. A green launch means the request succeeded. Publication is complete when both files appear on the release.

## How it works

1. A GitHub-hosted job checks the published release, its lightweight tag and its ancestry on `main`. The server accepts only `ensure`, `retry` and `fetch` with a version and a full commit ID. It checks GitHub's public release and tag before starting a job.
2. The systemd unit fetches the fork and checks the commit against `main` and the tags again. It runs the full bootstrap with a new home, checkout and cache. Builds share a lock to bound memory use. Each has a 43 GiB limit and a 36-hour timeout including queue time. No GitHub token, SSH agent or administrator credentials are provided to the build.
3. The bootstrap compares stages 4 and 5. The service checks the compiler against both stages and runs `--help`. It bundles the executable, source commit, license and notices. These checks do not certify the compiler or its proofs.
4. A subsequent Actions run checks the embedded commit and uploads `rattle-linux-x86_64.tar.gz` and `SHA256SUMS`. It verifies GitHub's SHA-256 digests and never overwrites existing assets. Release write access stays on the hosted runner. Only merge trusted changes, including changes to workflows, dependencies and build scripts.

## Operations

- To collect a finished build immediately or backfill an existing release, run **Linux compiler** on `main` with the tag. For example, run `gh workflow run compiler.yml --ref main -f tag=v0.0.0`. This also works if GitHub pauses scheduled workflows.
- To inspect a build on the VPS, substitute the full commit in `systemctl status rattle-build@COMMIT.service` or `journalctl -u rattle-build@COMMIT.service`. After resolving a failure, select **Restart a failed bootstrap** in the manual workflow. A running job is left alone. If a published asset disagrees with the build, investigate the mismatch before taking further action.
- The archive remains in `/var/lib/rattle-build/COMMIT/` for recovery. Monitor disk usage and prune old copies only after verifying both published assets. Temporary files normally disappear on exit. After a hard kill or power loss, inspect inactive work directories before cleaning up.

## Host configuration

The VPS runs Ubuntu 24.04 on x86-64 with AVX2. Install `build-essential ca-certificates curl git rustup`, the standard GNU utilities, OpenSSH and polkit. The Rust toolchain comes from the tag's `antt/rust-toolchain.toml`.

- Use an unprivileged system user and group `rattle-build` with no login shell. Install [the bootstrap](rattle-build) and [the SSH gate](rattle-gate) as root-owned executables under `/usr/local/libexec/`. Install [the unit](rattle-build@.service) in `/etc/systemd/system/` and [the polkit rule](49-rattle-build.rules) in `/etc/polkit-1/rules.d/`. Verify the unit and reload systemd.
- Give `rattle-ci` no sudo access. Its shell must support the forced command. Its home, SSH directory and authorized keys file must be root-owned and non-writable by the account. The only authorized key line starts with `restrict,command="/usr/local/libexec/rattle-gate"` followed by the dedicated public key. Allow only public-key SSH and disable forwarding.
- Restrict the GitHub environment to the branch `main`. Set `BUILDER_SSH_KEY` to the dedicated CI private key and `BUILDER_KNOWN_HOSTS` to a verified OpenSSH host line with the builder's IPv4 address and Ed25519 key. Keep administrator credentials separate.
- Host scripts are installed separately. Review and deploy changes explicitly between builds. Never run a privileged installer from a pull request or mount a Docker socket into the builder.
