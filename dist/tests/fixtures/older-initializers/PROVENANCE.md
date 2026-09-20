# Older initializers — shipped test fixtures (S3c revision 3, claude-code, 2026-09-17)
protocol_version: 1

These are the byte-exact `bin/mercury-init` of two ACCEPTED Mercury cuts, kept so the installer's capability-aware
initializer invocation (install.sh) is tested from a clean shipped tree against real older initializers:

- s3a/mercury-init — accepted S3a revision 2 (no `--layout`; creates a legacy workspace)
  sha256 aaa1c3138013bd4626c3ed488387e471c535626a5a70b438f890e82b4946c49a
- s3b/mercury-init — accepted composed S3b (`--layout v2` supported, no `--final-home`)
  sha256 fdcf7c4e987adb9004df5b3e95640bb9d41994b7d5bae07bb7415bcc27520c12

tests/mercury-migrate.test.sh overlays one of them on a ship-only copy of the current tree (they source the current
sibling libraries, which are supersets of theirs) and runs the REAL current installer against it. They are test data,
never executed by the product.
