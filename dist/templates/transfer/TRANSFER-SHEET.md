<!-- 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric project menu. -->
<!-- 2026-09-18T21:22:00-05:00 — protocol_version: 1: operational v2 home requirement -->
# Claude → Mercury Transfer Sheet
<!-- protocol_version: 1 · mercury_transfer_sheet_version: 1
     Give this ENTIRE file to the Claude session (claude.ai, Claude Code, etc.) that holds the
     project context you want to transfer into Mercury. That session follows the instructions and
     produces ONE file — the Mercury Transfer Dossier — which you then hand to Mercury via the
     `mercury import-context <dossier.md>` command. Menu option 1 is now Mercury-to-Mercury
     repository and history transfer, not dossier intake. -->

## Instructions for the Claude session (read all of this before writing anything)

You are transferring your working context on a project into **Mercury**, a two-agent engineering
collaboration system. Your output will be strictly machine-validated and then handed to two frontier
coding agents who will CONTINUE the work. They treat everything you write as **unverified claims**
and will check it against the repository — so accuracy beats completeness, and honesty about
uncertainty beats polish.

Produce exactly ONE file named `MERCURY-DOSSIER.md` (save it in the project repo root unless the
user names another location) with EXACTLY the structure in the skeleton below. The parser is strict
and fail-closed:

- The file must START with the six header lines — no title, no preamble, no extra keys, each key
  exactly once, in any order, `mercury_transfer_version: 1` unchanged.
- `repo_dir` and `collab_dir` must be ABSOLUTE paths. `repo_dir` is the existing project repository on
  the user's machine (ask if unknown). `collab_dir` remains a required field in dossier format 1 for
  compatibility, but current Mercury ignores it: coordination always lives at `<home>/projects/<id>`.
  Use an absolute placeholder such as `/unused/mercury-collab`; Mercury will not create or write there.
  A legacy Mercury home must be migrated before import.
- All nine `##` sections are required, exactly once, in the order shown, with these exact titles.
  Use `none` as the content of a section that is truly empty. No other `##` headings anywhere
  (use `###` or lists inside a section if you need structure).
- Keep it tight: the whole file well under 64KB, target ≤ 200 lines.

Content rules:

- **Facts only.** State what you actually did, saw, or were told. Mark anything uncertain
  explicitly ("unverified:", "as of <date>"). Never claim tests pass unless you ran them.
- **NO secrets** — no tokens, passwords, keys, or credentials. Say where they live instead
  ("API key in .env, not included").
- **First Job is the most important section.** Write the single concrete next task, imperative and
  testable — this is what the Mercury agents will start on.
- **Decisions need their why**: each with the alternatives that were rejected and the reason.

Self-audit before you finish (fix, then deliver): six header keys present exactly once; all nine
headings exact, once, in order; First Job is actionable; every path absolute; no secrets anywhere;
uncertainty marked.

## Dossier skeleton (copy from the next line to the end, replace the placeholders)

```
mercury_transfer_version: 1
project_name: <short display name>
repo_dir: </absolute/path/to/the/project/repo>
collab_dir: </absolute/path/to/a/new/dedicated/mercury-collab-dir>
created: <ISO-8601 timestamp>
source: <who you are, e.g. "claude.ai session, Claude Opus, 2026-08-05">

## Mission
<one paragraph: what this project is and what done looks like>

## First Job
<the single concrete next task, imperative and testable>

## Repo State
<branch, clean/dirty, how to build, how to run tests, key entry points>

## Completed Work
<dated bullets of what is genuinely done>

## In-Flight / Next Steps
<what was mid-stream, in priority order>

## Decisions
<one bullet per decision: what / why / rejected alternatives>

## Risks & Known Issues
<known bugs, fragile areas, deadlines, external dependencies>

## Verification
<commands that should pass right now and their expected results — only ones you actually ran>

## References
<paths, URLs, tickets, docs — or none>
```
