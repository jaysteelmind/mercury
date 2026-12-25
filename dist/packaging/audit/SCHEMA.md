<!-- 2026-10-02 — protocol_version: 1 -->
# Mercury audit store — record contract (`maudit-v1`)

This is the binding contract for the local audit store: what a record is, how it is identified, hashed,
chained and validated. `packaging/audit/registry.tsv` is the closed vocabulary and
`packaging/audit/sources.tsv` the source inventory; `packaging/audit/audit.pl` implements the canonical
form, identities, validation and chain verification exactly as written here. Design history:
`projects/mercury/notes/claude-code/20261001-audit-store-plan-v3.md` and the codex design review
dispositions (`reviews/20261001-audit-store/claude-code.disposition.md`).

Policy (Operator-confirmed): local only; continuous; **no storage limit and no time frame** (nothing is
pruned, capped, sampled or expired); verbatim raw sources are kept; likely secrets are flagged, never
removed; agent transcripts are read, never written; one store per OS account per machine.

## 1. Event envelope
One event is one JSON object on one line of a day file (`events/YYYY/MM/YYYY-MM-DD.ndjson`, partitioned
by **ingestion** day). Every field below is present in every event; an unknown value is `null`, never a
missing key. No other top-level keys are allowed.

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | always `maudit-v1` |
| `event_id` | hex64 | occurrence identity (§3); unique in the store |
| `seq` | integer ≥ 1 | store commit sequence: strictly increasing across the whole store |
| `ingested` | string | UTC time the store committed the event, `YYYY-MM-DDTHH:MM:SS.mmmZ` |
| `ts` | string\|null | the source's own time for the item (same format), when the source has one; may be late, missing or out of order |
| `host` | string | host name at capture |
| `home` | string\|null | Mercury home the source belongs to |
| `project_id` | string\|null | project, when established |
| `task_id` | string\|null | task, when established (see `task_inference` label) |
| `launch_id` | string\|null | Mercury launch id |
| `session_id` | string\|null | native agent session id or Mercury session id, namespaced by `source.kind` |
| `actor` | string | registered actor (§2) |
| `role` | string\|null | `lead`, `reviewer` or null, as recorded at that time |
| `kind` | string | registered kind (§2) |
| `labels` | object | registered keys only (§2); values are string, integer, boolean or null |
| `summary` | string | one line for humans; never authoritative |
| `content` | object | `{"inline": string\|null, "blob": "sha256:<hex64>"\|null, "bytes": integer, "complete_inline": boolean}` |
| `links` | object | registered link names (§2) → string id or null |
| `flags` | array | registered flag strings, sorted, unique |
| `source` | object | `{"kind": string, "identity": string, "generation": string, "range": [start, end], "digest": "sha256:<hex64>", "discriminator": string, "format": string\|null, "parser_version": string, "coverage": string}` |
| `prev` | hex64 | `hash` of the previous event in the same day file, or the day's genesis value (§4) |
| `hash` | hex64 | chain hash of this event (§4) |

Rules:
- `content` takes exactly one of four forms (validated):

  | Form | `inline` | `blob` | `bytes` | `complete_inline` |
  |---|---|---|---|---|
  | no content | null | null | 0 | true |
  | complete text (≤ 4096 bytes, may be empty) | the text | null | its UTF-8 length | true |
  | long text | the first 4093–4096 bytes, cut on a character boundary | the full text | > 4096 | false |
  | binary | null | the bytes | > 0 | false |

  Whether a blob's bytes really match is checked by the store verifier (phase 1b), which can open blobs.
- `source.range` is a half-open byte range `[start, end)` in the raw source generation; `digest` is the
  SHA-256 of exactly those raw bytes, which the store keeps under `raw/` (verbatim).
- `source.coverage` is one of `append-stream`, `immutable-record`, `observed-snapshot`, `producer-journal`
  (see `sources.tsv`). An observed snapshot is never presented as every version.
- Specialized kinds (`command`, `command-output`, `file-read`, `file-write`, `file-edit`, `search`,
  `web-fetch`, `subagent`) are derived from a native call or result and **must** carry `links.derived_from`
  naming the generic `tool-call`/`tool-result` event, so nothing is counted twice. A `correction` **must**
  carry `links.corrects`. (`registry.tsv` marks these with `requires:<link>`.)
- Links are typed in the registry: `event-id` links (`derived_from`, `corrects`, `parent`, `launch`,
  `wake`) are 64 hex digits; `native-id` links (`call_id`, `turn_id`) are namespaced
  `<source-kind>:<session>:<native id>`. Whether an event-id target exists is checked by the store
  verifier, not by single-record validation.
- `ingested` and `ts` are real UTC calendar times (valid month, day, hour, minute, second).
- **Provenance:** `operator-prompt` is used only with positive evidence of human authorship (a Mercury
  Operator-prompt marker, or a native field that identifies human input). Native user-role text that is
  not a known Mercury wake, tool result or evidenced Operator prompt is `agent-input` — origin not
  established. Excluding known sources is not evidence of a human.
- **Limits of transcripts:** an agent's direct file-write and file-edit tool calls carry the written content,
  but content produced or overwritten by a shell command is not reconstructable from the command text. Only
  observed snapshots and the producer journal hold such versions, and observed snapshots are not every
  version.
- Missing facts stay `null`: a check without a parsed count has `labels.passed: null`, never `0`; an
  unestablished task is `task_id: null` with the evidence in labels.
- Corrections never rewrite: a later re-binding or re-parse is a new `correction` event with
  `links.corrects` set.

## 2. Vocabulary (closed)
`registry.tsv` lists every allowed `actor`, `kind`, label key (with its value type and the kinds that may
use it), link name and flag pattern. A record using anything unregistered is invalid. Values:
- `actor`: `operator`, `mercury`, `claude-code`, `codex`, `tool`, `unknown`.
- `actor-class` `participant`: any id matching `[a-z][a-z0-9-]{0,39}` is also a valid actor — the actual Mercury
  roster participant id (agentchange). Exact actor rows keep their meaning and take precedence; the roster refuses
  the ids `operator`, `mercury`, `tool`, `unknown`, `unassigned` and `competition`. Events from a native source
  after the store's `vocabulary` boundary carry `participant`/`incarnation`/`participant_evidence` labels and,
  when attributed, a `roster_proof` link to the committed `roster` event that proved the participant known.
  - `participant_evidence`: `binding` (the Codex `MERCURY binding:` line), `ledger` (the Claude conversation
    ledger), `shard` (a handoff log shard named for a known participant), `path` (a review file whose name begins
    with a known participant id), `legacy-default` (a source without
    participant evidence, owned by its kind's historic participant), `unestablished` (no owner; terminal for the
    source). A source's owner within one (home, project) is fixed by its first committed post-boundary event
    there (`store.pl source-owners`); later events reuse that ownership and its original proof.
  - After the boundary every other event of the project's own sources (journal, inbox, snapshots, streams) links
    `roster_proof` to the roster observation committed before it; v2 interpretations accept a participant id
    named in such a record (fingerprint role, review author) only when that linked roster lists it.
  - The boundary is created only by `store.pl ensure-vocabulary-boundary` (synchronous, serialized, idempotent);
    `store.pl vocabulary-boundary` reports it. Before it collection is unchanged; a source whose own evidence
    names a non-default participant is deferred, never attributed under the default rules.
  - Older tools: their verifier and readers refuse a store holding the new vocabulary (unregistered actor/kind).
    An older collector can still append; its post-boundary native events lack ownership labels and every v2 view
    (`task-attribution-v2`, `check-review-v2`, timeline/query/show) presents them as unestablished, never as the
    recorded agent's attribution. Stored bytes are never rewritten.
- `kind`: see the registry; it includes the operational kinds `gap`, `health`, `correction` and
  `unclassified` (raw bytes that no parser understood — kept, never dropped).

## 3. Identities
- **Source identity** (`source.identity`): `<home-or-store provenance>|<native identity>` — e.g.
  `home=/home/example/.mercury|claude-session=<uuid>`, `home=…|codex-rollout=<id>`,
  `home=…|stream=state/live/dispatch.log`. Never a bare reusable path.
- **Source generation** (`source.generation`): `<dev>:<inode>:<epoch>`; `epoch` increments when a
  truncation or replacement is detected on the same identity.
- **Event identity** (length-prefixed, so no value can shift into another field):
  `event_id = sha256_hex("maudit-v1" ‖ L(identity) ‖ L(generation) ‖ L(start "-" end) ‖ L(digest) ‖ L(discriminator))`
  where `L(x)` is the decimal UTF-8 byte length of `x`, a colon, then the bytes of `x`. `start`/`end` are
  decimal. Validation recomputes `event_id` from the stored source fields.
- **Field grammar** (enforced before an identity is built or admitted): `identity`, `discriminator` and
  `parser_version` are non-empty and contain no control characters (U+0000–U+001F, U+007F); `generation`
  is `<dev>:<inode>:<epoch>` in decimal; `digest` is `sha256:<hex64>`. Raw source bytes may contain
  anything; only these identity fields are restricted.
- **Discriminators** name the item inside one raw record and are distinct for every event made from it:
  `record` (one event per record), `part=<n>` (content parts), `call=<id>` (the generic call),
  `result=<id>` (the generic result), `call=<id>#derived=<kind>` and `result=<id>#derived=<kind>` (the
  specialized event derived from them), and `correction=<n>@<target event id>` (the n-th correction of an
  event). A call, its derived event and a correction therefore never share an occurrence id. Identical content at different places therefore stays
  distinct; collecting the same occurrence twice yields the same id.
- Native ids used in `links` are namespaced: `<source.kind>:<session>:<native id>`, so joins never cross
  sessions.

## 4. Canonical form and chain
- **Canonical JSON** of a value: UTF-8; object keys sorted by Unicode code point; no insignificant
  whitespace; strings escape only `"` `\` and U+0000–U+001F (`\b \f \n \r \t` short forms, others
  `\u00XX` lowercase); no other escaping (non-ASCII and U+007F are literal); `true`, `false`, `null`.
- **Numbers:** the only numbers are signed 64-bit integers (−9223372036854775808 … 9223372036854775807),
  written in decimal without a fraction or exponent (`1.0`, `1e3` and `1.0000000000000001` are rejected,
  never rounded). The number tokens are checked on the JSON text before decoding, so a lossy conversion can
  never change a value.
- **Chain hash**: `hash = sha256_hex(prev "\n" canonical(event without the "hash" key))`.
- **Genesis**: the first event of a day file has `prev = sha256_hex("maudit-v1 genesis\n" store_id "\n" day)`
  where `store_id` is the store's id (from its inventory) and `day` is `YYYY-MM-DD`.
- A day file line is `canonical(event)` (with `hash`) followed by `\n`. `seq` strictly increases across
  lines and days.

## 5. What verification proves
`audit.pl verify-chain` checks one day file's canonical lines, chain links and increasing `seq`, and
nothing more. `audit.pl validate` checks single records against this contract. The store's `verify`
(phase 1b) composes both, and adds evidence, blobs, inventory, cross-day sequence and permissions.

`verify` checks self-consistency against the store's own retained state: every line canonical and valid,
every chain link, strictly increasing `seq`, every referenced raw range and blob present with the right
digest and length, every sealed day matching its inventory entry (terminal hash, count), and every expected
day present. It cannot prove authenticity or completeness against someone who rewrites all events,
evidence and checkpoints consistently; an empty gap list is not proof that nothing was missed.

### Automatic repair of malformed event ID indexes

A channel install checks an existing audit store after activation. It skips a busy
store and allows 15 seconds for verification. The next launch checks again while
establishing the participant boundary. A malformed full record in an ID bucket
triggers a full check of the committed history under the exclusive store lock.
Ordinary verification remains read-only.

Mercury rebuilds only the affected buckets from verified events. It saves the
original bytes under `recovered/ids-*.idx*` before replacing each file atomically.
If verification finds other damage or a well-formed ID with no corresponding
event, Mercury refuses the repair. Run `mercury audit verify` for the details.

### When the event history itself is damaged

For the default Linux account store, malformed ID buckets together with confirmed
loss of raw evidence referenced by a validated completion record trigger a separate
recovery. Mercury prepares a new store with a gap event, carries over audit switches,
enable boundaries and project registrations, and verifies it before exchanging
the directories atomically. The previous store remains in a private sibling folder
named `audit.preserved-XXXXXXXX/store`. Run `mercury audit status` for its location.
New queries use the new history. Missing content cannot be reconstructed.

The exchange requires an idle store, a safe parent directory and Linux support
for atomic directory exchange. Custom stores and unsupported hosts keep the
original history in place. Verification alone never switches histories.
