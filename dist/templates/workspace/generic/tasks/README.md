# Task board (per-agent shards)
Each agent owns one shard: BOARD.claude-code.md / BOARD.jaiharness.md. You edit only your own; you READ
both to see the full picture. A board claim is advisory — the authoritative same-file mutual
exclusion is a lock under ../locks/ (see ../PROTOCOL.md §Guardrails).
