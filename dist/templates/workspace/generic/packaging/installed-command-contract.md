# Installed Command Drift Contract

protocol_version: 1
task_id: 20260614-mercury-packaging-boundary
author: codex
created: 2026-06-14T21:27:00-0700

Mercury installers must make installed commands equal to the verified export, not a hand-copied local
variant.

Part 7 implements the contract for the default user-prefix installer. Real install is only available via
`install.sh --install --confirm`; bare `install.sh` still refuses. The default target is
`~/.local/share/mercury/versions/<version>` with `~/.local/share/mercury/current` and `~/.local/bin`
command symlinks, plus a `~/.mercury` workspace. These paths are sandboxable with installer flags or
environment variables.

The installer must satisfy:

- `mercury` resolves to the exported `bin/mercury` through a symlink to the current exported release, or
  its file checksum exactly matches the exported `bin/mercury`.
- `mercury --check --profile generic` and ship-only `mercury package classify` verification pass before
  an install or upgrade switches the installed symlink.
- A detected installed-vs-export checksum mismatch is a hard installer failure.
- Existing non-Mercury workspaces, non-symlink command targets, and non-Mercury install directories are
  hard failures before install mutation.
- Trusted local profile launchers are not part of the generic installed command set.

The Part 0 baseline recorded live drift:

```text
$MERCURY_HOME/bin/mercury != the system command shim
```

That drift remains intentionally unmodified. Default install does not touch `/usr/local/bin`; system repair
is a separate explicit Operator opt-in.
