# Mercury Workspace

Generic local workspace for Mercury collaboration tooling.

Start with:

```sh
mercury --check
mercury doctor
```

This template is intentionally non-project-specific. Point agents at a project with `MERCURY_PROJECT`,
or use `MERCURY_CLAUDE_DIR` and `MERCURY_CODEX_DIR` for per-agent working directories.

## Launcher project menu

Running `mercury` with no arguments (and no explicit `MERCURY_PROJECT`/`MERCURY_COLLAB` binding)
shows the project menu:

- `0. Create a new project` — FIRST CONTACT: the agents align, then help you define and register
  the first project. Default on a fresh install.
- `1. Mercury` — STATIC self mode, always listed and never stored in the registry: work on the
  Mercury application itself. Both agents launch knowing the Operator intends to modify or learn
  about Mercury, with `MERCURY_SELF=1` exported. Never the default — always an explicit choice.
- `2..N+1` — your registered projects, in registry order. With any registered project, the
  default selection is `2` (the first project).

`MERCURY_PROJECT_SELECT=<n>` pre-answers the menu with the same numbering for scripting and
`--dry-run` (note: `1` selects Mercury self mode, not the first registered project). The name
"Mercury" is reserved: `mercury add-project` refuses it so a registry row can never shadow the
static option.
