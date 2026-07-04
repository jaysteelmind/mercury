# Installed Command Drift Contract

protocol_version: 1

Installed Mercury commands should resolve to a verified exported command tree.

Future installer parts must ensure:

- installed commands are symlinks into a verified export or byte-identical to it;
- `mercury --check` passes before switching an installed command;
- trusted local profile launchers are not part of the generic installed command set.
