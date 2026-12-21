# Native retention development slice

This is a disconnected Linux x86-64 client foundation. It is not installed or
called by Mercury's launcher, swap controller or live service. The normal entry
silently exits **2 (unavailable)** for every invocation. It reads no arguments,
environment, input stream or service response. There is no test/authorization
switch that can enable it. Silence avoids blocking on unknown inherited streams.

The linked core provides bounded, in-memory request/reply decoding, a direct
kernel monotonic clock and a disconnected one-shot stream exchange. A parsed
frame is data, not authenticated owner custody,
registration authority or permission to perform an operation. The normal entry
does not call these functions until a real owned channel/receiver adapter exists.

## Explicit development build

From the source root, choose an absent output directory outside the source tree:

```
python3 packaging/native/build-retention-client.py --output /tmp/mercury-native-build
bash tests/mercury-retention-native.test.sh
bash tests/mercury-retention-native-io.test.sh
```

The recipe requires an existing GNU x86-64 Linux compiler and binutils; it never
installs or downloads tools. It links no libc, startup library or interpreter.
The four freestanding memory primitives are provided locally. Builtin calls,
stack-protector insertion and loop-to-library substitution are disabled; both
the ELF symbol table and `nm -u` must have no undefined symbols.

Two builds use separate copies of the same frozen source bytes. Their complete
images must be byte-identical. `manifest.json` records relative source hashes,
recipe hash, compiler/internal compiler/assembler/linker/nm identities and
versions, effective flags, target, image hashes and structural results. This is
development evidence, not publisher identity, a qualified runtime or a package
capability declaration. Existing output is never overwritten. Failed build
directories remain available for diagnosis; they are not completed artifacts.

The output profile is a directly executable ELF64 little-endian x86-64 image,
at most64KiB with at most1MiB of load-segment memory. Its entry is in executable
file bytes. Runtime interpreter/dynamic/TLS headers, runtime relocation and
initialization sections, external symbols, writable executable segments and an
executable stack are refused. These checks describe a narrow build profile,
not a general ELF verifier or a proof that arbitrary static code is safe.

Build output stays outside the source/installed tree. The current package
pipeline copies classified files; it does not build or install this artifact.
Do not copy generated binaries or build caches under the broad shipped prefixes.
A future reviewed pipeline must select and inventory the exact native payload.
Launch, update, status and swap commands never compile or fetch this client.

## Disconnected frame profile 1

All numeric fields are unsigned little-endian. Each complete frame is exactly
256bytes; no trailing bytes, alternate encoding or extension fields are accepted.
The C API requires stable caller-owned memory and a request produced by the
decoder. Decoder output must be a full valid `struct mr_request`; it must not
partly overlap the input. Exact input equality with `result->frame` is supported
only when the caller allocated the full struct. Reply-status storage must be
disjoint from both input objects; exchange-result storage must be disjoint from
its input. Failed frame decoding preserves output. These are caller contracts,
not pointer-range validation. This is not an externally reachable wire endpoint.

| Offset | Length | Request | Reply |
| --- | --- | --- | --- |
| 0 | 8 | `MRCV0001` | `MRCR0001` |
| 8 | 4 | Declared length256 | Declared length256 |
| 12 | 4 | Version1, fixed existing-validation family | Status0: valid;2: refused;3: unavailable |
| 16 | 32 | Request identifier | Exact echo |
| 48 | 32 | Registration identifier | Exact echo |
| 80 | 32 | Owner incarnation | Exact echo |
| 112 | 32 | Physical-project context identifier | Exact echo |
| 144 | 32 | Root context identifier | Exact echo |
| 176 | 32 | Authority context identifier | Exact echo |
| 208 | 32 | C2 context identifier | Exact echo |
| 240 | 8 | Original monotonic end, nanoseconds | Exact echo |
| 248 | 8 | Requested monotonic end, nanoseconds | Exact echo |

Each opaque context identifier must contain a nonzero byte; that check supplies
no provenance or authentication. Frame status values are not process exit codes.
Even a matching status0 reply cannot enable the normal unavailable entry.
Requests and replies encode version differently: the request also has a numeric
version at offset12; the reply's version is in `MRCR0001`, while offset12 contains
status. Earlier documentation called the request word operation1; the bytes are
unchanged, and no other command selector or operation is implemented.

The selected end is min(original end, requested end, entered+1second), with
saturating addition. Equality with the end is expired. Clock observations before
entry or before the request's last checked timestamp refuse. Reply validation
preserves the selected end and requires every context/end byte to match. Failed
decoding leaves the output record/status untouched. These are pure arithmetic
and framing checks; peer/receiver identity, original-end provenance and descriptor
custody are not supplied by them.

## Disconnected clock and exchange

`mr_monotonic_ns` uses the Linux x86-64 `clock_gettime` system call directly with
`CLOCK_MONOTONIC`. It never discovers or calls the vDSO. Invalid signed fields,
nanoseconds outside their range and conversion overflow refuse without changing
the output. The clock measures elapsed time; it does not establish grant origin.

`mr_exchange` requires an exclusively owned, connected, dedicated one-shot
`AF_UNIX` `SOCK_STREAM` with `O_NONBLOCK` and `FD_CLOEXEC`. Flag/type/domain checks
establish shape only. The caller must establish custody before calling and close
the descriptor afterwards. The helper opens, connects and closes no descriptors.
It neither registers nor reserves, releases, locks, retries a new request or
settles authority. No input/environment entry point invokes it in normal builds.

After copying and validating the request it sends up to256 bytes with
`MSG_DONTWAIT|MSG_NOSIGNAL`, looping over partial writes, interruptions and
backpressure. A full request is followed by `shutdown(SHUT_WR)`. The reply uses
`recvmsg` into at most257 bytes with no ancillary buffer; truncation/ancillary
flags refuse, as do extra bytes, short EOF and invalid echoes/status. A complete
256-byte reply alone is insufficient: peer EOF must also arrive before the end.
Do not reuse the channel. On Linux, rights that cannot fit the absent control
buffer are closed by the kernel; tests exercise actual `SCM_RIGHTS` truncation.

Each loop checks the raw clock against the last observation and the same selected
end. `ppoll` gets only the remaining interval, recomputed after interruptions or
wakeups. A final clock check occurs immediately before reporting completion.
This bounds userspace retries/waits, not kernel scheduling or arbitrary kernel
stalls. One second is a cap on the exchange, never a new original grant.

The result distinguishes COMPLETE0, INPUT1, CHANNEL2, CLOCK3, TIMEOUT4,
TRANSPORT5 and PROTOCOL6. COMPLETE means only a framed exchange. `attempted` is
set before the first send, even if it returns EAGAIN without sending any bytes.
Actual sent/received byte counts survive later refusal/expiry. The selected end
and clock/wait/send/receive counters support observation; `frame_result` reports
the last parser result, not the overall exchange. Unreached parser and reply
status fields start at UINT32_MAX. Reply status is published only at completion.
No post-send failure proves the request had no effect; only the future real
owner/service can reconcile an uncertain validation exchange.

The test-only native driver links the same core with a different test entry; the
normal recipe never accepts an alternate entry source. Tests exercise malformed
frames, exact context echoes, expiry/overflow/clock regression, memory primitives,
ELF refusals and build reproducibility. An owned-child syscall trace checks that
the actual normal entry only exits after kernel exec. That observation does not
qualify a future transport/service path or an unsupported platform.

I/O tests use separate native fixture entries, owned socketpair peers, actual
clock syscalls, process-local denied-clock and repeated-EINTR filters,
backpressure, fragmented replies, missing EOF and descriptor/ancillary refusals.
The four EINTR fault schedules cover send, receive, ppoll and shutdown retaining
the original end; they do not reproduce every asynchronous signal schedule.
These tests do not qualify
service custody, prove partial sends when the kernel sends the whole small frame,
or establish all interruption/failure schedules.

Real service/preparer/keeper/receiver custody, fixed resources and accounting,
integration cleanup, caller/root integration and native payload delivery remain
required. This source slice does not enable swaps or persistent denial writers.

## Broker inheritance mechanism fixtures

`bash tests/mercury-retention-broker-fork.test.sh` compiles a separate freestanding
native fixture. It exercises actual fork, stopped child stubs, queued SCM_RIGHTS,
pipe EOF, flock release and descriptor-based execution of the unavailable client.
Its command bytes, owner inputs and deliberately weak mode are test-only; the
normal build never links the fixture and has no broker/launch entry point.

The corrected fixture closes both broker copies of job A's bootstrap pair before
forking B. When A dies, its queued writer and SH release while B stays stopped.
The weak control keeps A's receiving endpoint across B's fork and reproduces the
hold even with CLOEXEC set. A separate guard refuses the extra endpoint before
fork; its own known reference stays accounted until cleanup.

A byte-only control protocol is sender discipline. Linux can still queue rights
on that stream. The fixture receives with MSG_CMSG_CLOEXEC, closes every installed
descriptor once, then refuses the command; a truncated batch also exercises
kernel disposal of excess rights. If the broker closes without receiving, a
stopped stub holding its control endpoint can keep the queued writer and SH alive
until the stub is gone. Closing the broker's copy alone does not settle that state.

The fixture is single-threaded, including descriptor creation and close-once
bookkeeping. Its shared sealed image description uses pread and execveat without
offset dependence or flock/OFD locking. An independent observer checks the shared
offset and absence of a retained image lock. CLOEXEC is future-exec hygiene; it
does not prevent fork inheritance or prove custody.

The Python harness supplies isolated owner/image oracles, bounded low-numbered
input FDs and an independent complete /proc/PID/fd observation. The fixture's
64-bit FD mask is not a general startup guard. Its outer watchdogs are test
cleanup bounds, not the production one-second launch deadline. No live owner,
strict bootstrap/result schema, funded accounting, initial broker origin,
replacement/recovery route or complete per-role syscall trace is qualified here.

## Bounded broker descriptor inventory

`retention-broker-fds.c` and `retention-broker.h` provide a disconnected broker
primitive. They are excluded from the normal client's fixed build list; that
image still answers unavailable. The fork fixture now uses this primitive for
startup and both fork checks. Its low64 mask is diagnostic only. The deliberately
weak control still bypasses the B guard to demonstrate the inheritance hazard.

`mr_broker_check_fds` accepts exactly two or four distinct nonnegative expected
FDs. It first checks their existence, then opens only `/proc/self/fd` with
DIRECTORY, CLOEXEC and NOFOLLOW, checks procfs type, and enumerates with raw
getdents64 into a fixed1024-byte buffer. It checks record bounds, alignment, NUL
termination, canonical numeric names, entry types and duplicate/missing entries.
The scanner's own FD is accounted separately. Unexpected descriptors, including
high FDs surviving a reduced RLIMIT_NOFILE, refuse without being closed. There
is no sweep tied to the descriptor limit, alternate path, helper or fallback.

The caller must provide a trusted correct proc view and exclusive control of a
single-thread descriptor table, with no concurrent signal handler, thread or
CLONE_FILES sharer changing it. A procfs magic value establishes filesystem type,
not those prerequisites. Set equality proves neither the identity of the open
descriptions nor role binding, origin, custody, authority or an admission grant.
There must be no FD mutation between a successful check and the intended fork.
Role descriptors may occupy0/1/2; the broker/stub ABI must use explicit roles and
must never send diagnostics to presumed stdout/stderr descriptors.

The original operation's start/end are passed through unchanged. Direct kernel
clock reads enforce min(original end, original start+1second), including a final
check after enumeration and scanner close, before reporting success. There are
at most eight getdents attempts, including EINTR, and a bounded number of records.
Expiry never cancels cleanup. The scanner is closed once on every acquired path;
close failure refuses and retains its number and uncertainty for caller cleanup
or process exit. It must not be retried after possible FD reuse. No unexpected
or caller-owned descriptor is repaired or closed by this helper.

The56-byte result records final outcome, inspection outcome, entry/expected
counts, unexpected/scanner FD numbers, close-attempt/success flags, selected end
and clock/read counts. Outcomes0..9 are OK, INPUT, UNAVAILABLE, UNEXPECTED,
MISSING, TIMEOUT, CLOCK, VIEW, CLOSE and LIMIT. Inspection success can coexist
with final timeout or close failure; only final OK passes the set check. The
scanner number remains recorded after a successful close. Stable expected input
and full writable result storage must be disjoint. Bounds on work do not bound
kernel stalls or scheduling delay; a late return still refuses before any fork.

The FD suite uses actual high FDs, per-child limit changes, process-local syscall
faults and owned-child trace injection of malformed directory records. It also
pauses at open, EOF and close boundaries beyond the original end, proving late
completion refuses with cleanup. The fork suite independently observes a stopped
A before scrubbing as well as B, and retains the queued-rights strong/weak tests.
These are mechanism tests. Correct production proc view, initial clean origin,
real owner/custody/resource/wire/recovery integration and the entire per-job
one-second launch timing remain unqualified. Fixture watchdogs are cleanup bounds.

## Original-clock launch timing fixture

`bash tests/mercury-retention-launch-timing.test.sh` builds separate test-only
broker/stub, final-client and codec-probe entries. The normal native build list,
entry and image remain unchanged/unavailable. The Python owner, registration,
image-identity and funding inputs are fixture oracles, never a live service or
an authority bypass. The new profile and generated native tables belong only
to these test builds in disposable storage.

Each job carries one immutable384-byte envelope: fixture generation/job/image
identifiers, original monotonic start, sequence and the existing256-byte request.
A448-byte SEQPACKET profile carries bounded typed bootstrap/control records;
validation retains the separate STREAM request/reply/EOF contract. The original
min(enclosing end, requested end, start+1second) follows allocation, fork,
scrub/closure barriers, four-role attachment, proceed, exec, exchange and final
owner observation. A broker older than one second can process separately recorded
new jobs. Accepted-job replay or a changed original clock does not renew a job.

The owner sends attachments only after the exact endpoint, broker CLOSED and
child SCRUBBED records. The transferred roles are sealed input, validation socket,
worker SH and lifetime writer; the private keeper never enters the broker/child.
The stub normalizes known roles through bounded CLOEXEC scratch descriptors.
At exec it has image0 (CLOEXEC) and roles3/4/5/6; the final test entry has only
3/4/5/6 and restores CLOEXEC before bounded input/exchange work. External observed
sets are fixture evidence; the production entry/custody audit remains required.
Failed exec exits without writing diagnostics to presumed standard streams.

The fixture JSON defines per-kind rights/effect masks and implications. OFFER
cannot claim its own completed send and implies that the broker's child endpoint
has closed. That close failing prevents OFFER. A received-right close failure or
uninterpretable ancillary buffer terminates the owning fixture process; it does
not guess descriptors or permit a later allocation/fork. Known installed rights
are closed once. An unresolved TERMINAL keeps its old slot occupied, stops control
receives and later sequence consumption, then terminates after owned cleanup.
COLLECT is the sole exact-job post-expiry cleanup command, under the pre-existing
whole-experiment watchdog; it cannot renew action or create a replacement.

Owned-child syscall traces check actual fork/exec sets and distinct broker/stub/
client call domains. Fault schedules pause at launch/transfer/exec/exchange/terminal
boundaries, inject selected syscall errors and exercise missing acknowledgements.
A non-full positive SEQPACKET send and corrupted kernel control metadata are
explicit fault-only schedules. Earlier effects survive late refusal: a valid
reply queued while the client is stopped still cannot extend its end, and an
otherwise completed exchange observed late remains an overall timeout. A clock
check and a later syscall are not atomic against descheduling.

Untraced ordinary timings are reported separately from instrumentation. First
execution of the selected sealed fixture image is not a universal cold-cache or
worst-case latency claim. No host caches, namespaces, mounts or policy are changed.
The harness reports cleanup of its own processes, queues and descriptors, keeps
its private keeper through worker cleanup, and includes an unrelated SH control.
These results do not settle production grants or prove global quiescence.
Real clean startup/trusted proc view, owner/service/wire/custody/funding/recovery,
root/controller integration, native payload delivery, full live launch timing
and activation remain open. Swaps and persistent denial writers stay disabled.

### Client entry inventory in the timing fixture

The separate timing-test client now checks its own exact descriptor set3/4/5/6
with the existing bounded inventory helper. Bounded role/input reads recover the
original envelope first; the audit then uses that same original start/end before
CLOEXEC changes or validation exchange. Extra descriptors, unavailable inspection
and uncertain scanner close refuse. Unexpected descriptors are never repaired or
closed by the audit; process exit releases the fixture's remaining references.
Its trace domain consequently includes openat, fstatfs, getdents64 and close.
The correct proc view and exclusive single-thread table remain prerequisites;
this check establishes neither descriptor identity nor custody or funding.

Direct-entry tests independently supply exact roles, stray SH descriptors at
0/1/2/7/100 (including100 above a lowered soft limit), expired input, inspection
and scanner-close failures, and pauses across the original deadline. They check
refusal before any validation request and release of owned references. Normal
launch-pipeline traces retain the external entry-set observations as well.
Exit codes remain coarse outcomes:65 and67 can describe failures from more than
one stage, so an owner cannot infer the failed stage from the code alone.

COLLECT forcibly sends SIGKILL and attempts to reap the owned child; it is not a
polite wait. Evidence of a child's own exit must be observed before sending it.
Timing observations remain per-run and fixture-only. The normal client image is
unchanged/unavailable; production entry integration and the other live runtime
gates remain open. Swaps and persistent denial writers stay disabled.

### Disconnected pristine startup fixture

`bash tests/mercury-retention-startup.test.sh` builds separate freestanding owner
and broker entries. A disposable harness supplies the selected sealed images and
a clean entry table; these are test oracles, not a production origin adapter.
The owner consumes its one-use startup latch before allocation, audits its two
image descriptors, creates an empty control pair and audits the exact four-role
fork table. It closes all three parent copies before accepting READY. A later
call cannot allocate another pair or fork, including after acquiring a keeper or
losing the broker. The child scrubs and normalizes B_EXEC0/CLOEXEC, B_CTL3 and
B_IMAGE4; successful exec leaves exactly3/4. The separate broker audits those
two descriptors before restoring CLOEXEC and sending READY. External observations
also check the owner's single control descriptor before READY and the child's
three descriptors just before exec.

A fixed256-byte little-endian startup record travels as exactly512 lowercase
hex characters in argv, with no environment. This public, forgeable metadata is
readable through ordinary process inspection; it contains no secret, authority,
nonce or proof of generation/identity. It preserves the original one-second
startup end and ten-second cleanup end across exec, independently of later job
budgets. The test watchdog is twelve seconds. The dedicated320-byte READY/STOP/
REPORT profile in `tests/fixtures/retention-startup-profile.json` specifies all
stages, effect implications, inventory outcomes and reserved bytes. Each message
permits zero rights. Known unexpected rights close once; unknown control layout
ends the fixture unresolved. Queued erroneous rights can retain a pipe or lock
while a receiver is stopped, until reception/disposal or process lifetime ends.

Startup failure preserves actual pair/fork, close, inventory and collection
effects. A denied exec is a created child exiting126 without READY/REPORT. A
wait error remains unresolved, and one uncertain close cannot skip other known
closes. READY does not prove lasting liveness; a REPORT is not a process-exit
receipt. The harness distinguishes native collection from its outer subreaper
cleanup. Timing traces and injected faults are observation tools; delays never
renew native deadlines. A final clock check cannot make fork/exec atomic against
descheduling. The clean proc view, single-thread descriptor table and approved
images remain prerequisites. Buffer encoding/decoding uses separate input/output
storage; partially overlapping buffers are unsupported.

This fixture stops after startup and STOP/REPORT; it does not dispatch jobs or
connect to the installed command. Real origin, identity/custody, resource funding,
service/wire/recovery and controller integration remain open. The normal native
entry and its build recipe remain unchanged and return unavailable. No image is
installed; the qualified set is empty and swaps remain disabled.

After a successful REPORT and actual collection, the owner checks the control
tail for EOF under the original cleanup end. In this closed fixture the collected
broker held the sole peer endpoint. A duplicate queued REPORT therefore refuses;
checking for an empty queue before collection would miss a later duplicate.
This EOF check supplements collection and is not a substitute for it. Owner-death
tests record the outer harness's orphan collection separately from native cleanup.

### Disconnected native startup and jobs

`bash tests/mercury-retention-integration.test.sh` joins the startup and job
mechanisms through shared test-only bodies. One native owner starts one native
broker, prepares two sequential jobs, serves the fixed validation request/reply
protocol and reconciles each job before STOP/REPORT and broker collection. The
old startup and timing entries retain their existing formats and observation
ABIs. Python supplies selected images, a disposable origin and fault schedules;
registration and public identities remain explicit fixture oracles.

After READY the owner acquires one directory descriptor. All keeper/worker opens
use fixed leaves relative to it, including after a rename or cwd change. Each
job samples its original start before allocation and retains that one-second
cap through preparation, transfer, exec, exchange, exit observation and final
job result. Exact-job cleanup uses the unchanged ten-second experiment horizon.
Both private keepers survive through final reconciliation. EOF is observed
separately after TERMINAL and cannot substitute for actual collection.

Joined-only CHILD_HANDLE(kind11) follows the unchanged one-right OFFER. The
broker opens a pidfd for its own unreaped child, sends that handle separately,
closes both local outgoing references and audits exactly two descriptors before
CLOSED. Both new entries query SIGCHLD disposition natively and refuse a handler
or SA_NOCLDWAIT. The owner requires PIDFS shape and signal-zero at receipt before
COLLECT, then polls the received handle for ordinary exit. Unsupported required
facilities refuse without a numeric-PID fallback. A valid foreign pidfd can pass
shape checks: these checks do not establish job identity or custody. Only the
broker collects its child; outer orphan recovery is separately recorded.

The joined receiver uses exact320/448-byte families, a449-byte data buffer and
80-byte ancillary buffer, phase/kind checks and at most16 parsed rights. It
closes known rights once on rejection; unknown ancillary layout stops dispatch
unresolved. OFFER, HANDLE, CLOSED and SCRUBBED must precede attachment. The
native peer requires the exact256-byte retained request, EOF, no ancillary data
and the fixture registration decision before replying. Matching reply bytes
alone do not prove that a peer read a request. A late result preserves earlier
status/effects while expiry governs the overall result.

This fixed two-job experiment neither qualifies a runtime nor adds a service,
concurrent capacity, durable funding, root authority or an installed adapter.
Real origin/custody, registration serialization, recovery and controller gates
remain open. Normal entry still returns unavailable; no image is installed and
swaps and persistent denial writers remain disabled.


The disconnected concurrency fixture in `tests/mercury-retention-concurrency.test.sh`
adds a fixed native owner scheduler with three immutable attempt records and two
reusable child slots. A/B overlap; ordinary C starts after A's actual collection,
TERMINAL, local closes, lifetime EOF and final check before A's original end.
A full table consumes C without a child or attachment allocation, returns
`child_capacity_full` (wire outcome6), and retains the no-child record through
COLLECT/TERMINAL. A freed child slot never refunds an attempt or erases history.
These finite limits describe the experiment, not production capacity policy.

Both wrappers share the launch, preparation, raw receiver and peer steps.
The concurrent wrapper prepares only after OFFER/HANDLE/CLOSED/SCRUB, using
its original start sampled before SPAWN. Its owner forks only at startup;
the broker checks exactly two descriptors before every launch and exactly four
at each fork. Private keepers remain across slot reuse. Registration is explicitly
`fixture_oracle` in per-role evidence; public identifiers and handle shape do
not establish authority. MRSB320/MRTL448 and the old sequential phase rules
remain unchanged; concurrent command phases are selected by compiled code.

The native loop uses at most seven poll roles, one control receipt and one
bounded step per ready job per turn, rotating jobs. Per-phase calls are capped
at32 and total turns at1024; separate no-action counts expose spurious wakeups.
Observed exit handles and completed EOF roles are removed from subsequent poll
sets. Cleanup-only jobs do not contribute expired action deadlines. Every job
retains its own one-second maximum within the unchanged ten-second experiment
cleanup horizon. A malformed/crossed control receipt, uncertain close/audit or
collection poisons further dispatch; known local job failures can leave another
already admitted job able to finish within its own end.

The harness measures startup and simultaneous cleanup/preparation descriptor
peaks, including received unexpected rights. Conservative limits are owner37,
broker18, job stub18 and client20; these are tested ceilings, not a funding proof.
The unchanged startup stub briefly holds six descriptors while duplicating its
three roles; the owner startup scanner peak is five. The two peaks are distinct.
After TERMINAL, a nonblocking lifetime read returning EAGAIN is unresolved
outcome4: a writer reference may survive. Neither EOF nor successful collection
settles a grant. Outer tracer/subreaper recovery is recorded separately from
native collection. Test mutations and registration decisions remain oracles.

This fixture adds no runtime service, durable grant/custody authority, registration
serialization, restart reconciliation or controller adapter. It does not itself
resolve production history retention. The normal 9,280-byte client is unchanged,
returns unavailable, and has no qualified runtime. Nothing is installed;
agent swaps and persistent denial writers remain disabled.


Concurrency case records and per-role call records explicitly name
`schedule_authority: fixture_oracle` and `schedule_mode`. The tracer selects the
`capacity_full` mode to keep both slots reserved when C arrives; the other cases
select `ordinary`. Delays and fault substitutions remain separately labelled in
the trace. This controlled schedule is experimental input, not evidence of a
production scheduling policy.

The broker reserves a slot before the per-launch inventory and fork. A launch
refused before fork retains that reservation through its matching
COLLECT/TERMINAL. An occupied slot therefore records a pending obligation and
may have no live child. Actual descriptor measurements separately cover
simultaneous preparation and unexpected received rights; the combination of
peak preparation with16 unexpected rights has not been exercised.

## Disconnected registration and closing fixture

`tests/mercury-retention-registration.test.sh` exercises a separate native owner
with two reservation cells and an irreversible closing decision. Reservation
consumes one fixture entitlement before SPAWN/allocation; registration converts
that same cell after ATTACHED. Closing first refuses registration even when the
caller already holds SH. Existing registered validation remains available within
its original end. Records are retained and neither cleanup nor resource retirement
refunds the consumed attempt. The third audit probe never launches a worker.

Registry decisions use one native event-loop thread and a fixed 32-record journal.
A direct kernel clock check precedes each transition; socket I/O, preparation,
flock and child collection occur outside it. Journal count, high water and overflow
are observable. The native state probe exercises actual 32-record saturation;
process cases retain their separately measured high water. This is a single-writer
serialization test, not a literal OS-mutex contention test or a production service.
A future mutex-based adapter still needs its own SH/mutex/EX barrier.

After pristine startup READY, the owner creates one nonblocking AF_UNIX STREAM
listener in the disposable directory. Its one accepted connection carries exactly
320 MRTC0001 bytes and STREAM EOF before CLOSE, followed by one MRTD0001 reply and
EOF. Both families put numeric version1 at offset12. This channel is separate from
MRSB/MRTL bootstrap control and MRCV/MRCR existing-only validation. A 321-byte data
buffer and 80-byte ancillary buffer bound reception; no rights are accepted and
up to 16 identifiable unexpected rights are independently disposed. Unknown layout
or uncertain close poisons new dispatch while retaining performed state and known
cleanup obligations. A later timeout or lost ACK cannot undo a committed close.

The controller is an independently launched Python test fixture. It performs real
LOCK_EX|LOCK_NB attempts, bounded by the original enclosing end, and never performs
a root operation. Acknowledgement alone is not exclusivity. Tests require actual
EX refusal while B holds SH awaiting registration, A validation while EX waits,
and eventual EX while the native owner is still alive. Each private keeper retires
only after known child collection, its own lifetime EOF and independent job closes.
EAGAIN remains unresolved outcome4 and keeps the private keeper. A never-created
keeper is a vacuous resource case, not an observed close. An independent SH holder,
including a queued SCM_RIGHTS reference, still prevents EX after cooperative
native retirement. Process exit releasing a keeper is not successful retirement.

This one-use listener has an explicit liveness limitation: a same-uid interloper
can connect first and consume the only opportunity. The fixture refuses it, closes
the listener, leaves known existing registrations usable, and the queued legitimate
controller reports unavailable without attempting EX. No authentication, reconnect,
rebind, pathname repair or production capacity guarantee is supplied by backlog1.

Origin, grant provenance, project/root/C2 authority, controller identity, funding
and schedules remain fixture oracles; native registry decisions are not externally
supplied result bits. Every case/call identifies that provenance. Test scheduling
gates can hold individual phases but never replace a registry predicate. The new
combined preparation/16-rights case has its own observed descriptor peak; it does
not retroactively qualify the older concurrency fixture's untested combination.
All call/descriptor ceilings are finite test limits, not funded production limits.

The client and broker images are reused. A compile-time fixed peer-decision hook
selects the new registry only in this owner variant; existing wrappers keep their
previous semantics. The normal native entry/builder remains unavailable and the
qualified set remains empty. No service, persistent denial writer, installation,
root adapter, history-capacity solution or swap activation is introduced.

## Disconnected native controller fixture

`tests/mercury-retention-controller.test.sh` builds separate owner and broker
variants. The broker creates one controller child running a fixed C body in its
own image; no packet selects executable code. A distinct, consumed controller
record is kept alongside the two worker slots. The owner still forks only its
pristine startup child. The earlier registration fixture and its listener retain
their own contracts.

Controller bootstrap uses the test-only `MRCB0001` family: exactly 512 bytes,
numeric version1 at offset12, fixed phase kinds and bounded rights counts. Its
field layout and bounds are in `tests/fixtures/retention-controller-profile.json`.
Context comparisons require disjoint stable input and output buffers. They bind
messages to retained fixture context; public identifiers are not credentials.

The controller fork has exactly four roles: broker control, selected image and
the two bootstrap endpoints. The child closes broker control and the owner's
endpoint, audits the two remaining roles with the existing inventory scanner,
then closes its image before sending SCRUB with only its bootstrap endpoint.
The broker independently closes its child endpoint, transfers and closes the
owner endpoint, audits its exact two-role table and sends CLOSED. The fixed
`/proc/self/fd` inventory scan is the child's only pathname acquisition; it
never opens a project root or target. Unknown inventory or closure stops dispatch.

Only after both CLOSED and SCRUB does the owner create a private STREAM pair and
independently open the existing team file without acquiring SH. ATTACH transfers
the child RPC endpoint and that independently opened description; the owner
closes both copies before proceeding. Shape and inode checks cannot distinguish
an independent open from a duplicate of an SH description. The construction
path supplies that provenance. A separately labelled negative fixture deliberately
duplicates an SH description and refuses it before attachment. This is not a
receiver authentication mechanism or protection against arbitrary tracer changes.

The one-second RPC end is sampled before controller SPAWN and before either
worker exists. Controller launch, scans, attachment, worker preparation and the
native MRTC/MRTD exchange all use that same end. Ordinary PROCEED waits for both
registrations; a controlled closing-first schedule holds B before registration.
Missing the condition never permits a late PROCEED. After an exact reply and
STREAM EOF, the controller attempts actual nonblocking EX against the original
ten-second enclosing end. It performs no root operation. A late successful lock
is recorded as acquired but untimely, and its independent close is recorded
separately. A lost reply cannot undo the registry's closing decision.

Controller collection waits for natural exit within the original horizon,
using only the exact owned child PID. It does not use the older worker helper's
kill-first path. Reaped or lost child ownership is never signalled; lost custody
prevents new worker launches. RESULT effects, actual wait status and known closure
remain distinct. Final collection rejects additional nonempty RESULT data or
rights after actual child collection. A zero-length SEQPACKET receive alone is
never proof of child death or an empty queue. Pausing the child before scrub
still retains a broker-control copy and can mask broker-death EOF.

Opportunistic child probes and final collection have separate lifetime budgets
of 1,024 wait calls each. Probe traffic cannot consume collection's attempts.
The observation retains both counters and their total (at most 2,048), and
`budget_exhausted` identifies probe exhaustion (mask 1), collection exhaustion
(mask 2), or both. Exhausted collection remains unresolved; it never fabricates
an exit status. Neither counter resets on cleanup or creates another deadline.
The wait interval starts at the first collection attempt and is retained through
later cleanup, so diagnostics preserve the actual time spent waiting.

Tests use disposable homes, explicit initial authority and schedule oracles,
and finite process/descriptor/call budgets. Tracer fault substitutions and outer
orphan cleanup are separate from native decisions and collection. The new private
pair removes the registration fixture's first-connection race within this
construction; it does not authenticate the initial owner or grant root authority.
No installed command, production controller, durable custody/history policy or
activation is supplied. The normal 9,280-byte client remains unchanged and
unavailable; the qualified set is empty and swaps remain disabled.

## Exclusive preparation record experiment

`tests/mercury-retention-preparation-commit.test.sh` exercises a separate,
freestanding test entry. It creates only the literal `claim` leaf in an already
supplied per-grant directory with exclusive creation and no symlink following.
Any existing leaf, including an empty or partial file, symlink or directory,
refuses. There is no overwrite, truncate, unlink, alternate name, grant issue,
root publication, release, child launch or installed entry.

The experiment copies one sealed 512-byte `MRPC0001` record, closes that input,
and checks the remaining exact two descriptors before creation. The initial
three roles and the known input closure are independently traced. The result
endpoint has no input operation: one bounded receive probe rejects queued data,
zero-length messages and known or unexpected rights before creation, disposing
each identifiable received descriptor once. An empty queue describes only that
instant; the owned output peer and initial slot/funding context remain test
oracles, not authentication against an arbitrary sender.

The private observation records the receive flags. `MSG_CTRUNC` means the
ancillary record was truncated: the helper closes identifiable returned rights
and reports unresolved status10 (or close-uncertain status7 if closing fails).
It does not equate that known-right count with complete disposal evidence.
Tests cover1,16,17 and32 queued rights around the16-right receive capacity;
an independent lifetime pipe checks disposal of both delivered and excess rights.

Writes have a cumulative 32-call limit. File fsync precedes directory fsync; each
is attempted at most once. The first sync error is terminal uncertainty even if
a later sync could return success: the helper never retries or treats matching
content as persistence evidence. Close uncertainty prevents success. Actual
creation, written bytes and successful syscall returns remain visible after
timeout, error or lost output. Cleanup never deletes the retained record.

The 128-byte `MRPO0001` result binds the grant, request and unchanged deadline.
It separates status, monotone effect bits, bytes written and negative kernel
errno. Word24 carries the slot filesystem type; zero means unknown. The layouts
and bounds are in `tests/fixtures/retention-preparation-commit-profile.json` and
the fixture header. Input and result version words are both numeric1. Result
validation requires disjoint stable buffers and a fresh receiver clock; a late
success-shaped packet is not an accepted result. A failed or regressing native
clock produces no timestamped result. Result-channel delivery and exact process
completion remain separate observations, and neither authorizes an operation.

The original one-second preparation end covers input, creation, writes and
barriers. Blocking filesystem calls may return after it; they are reported as
performed but late. This is not a hard return-time guarantee. The helper is not
inserted into the cooperative owner loop, a registration serializer, or the
three-second admission inspection. A future integration must choose an explicitly
funded storage execution path without stalling established validations or
changing the pristine broker fork inventory.

Every run records native statfs type and the harness's independent mount data.
tmpfs/ramfs observations are labeled **no device barrier**. The helper permits
the tested ext-family, tmpfs and ramfs experiment types and refuses other types,
including network filesystems, before creating a claim. Ext-family magic alone
does not identify ext4. The harness requires an ext4 mount for its block-storage
cases and still does not claim machine-crash or power-loss qualification.
`--block-parent DIRECTORY`, or `MERCURY_TEST_BLOCK_PARENT` when running the
aggregate, selects where a fresh owned disposable test directory is created.
The default is the source tree's parent. Unsupported storage fails the required
check; it is not a passing skip. No existing project directory is used as a slot.

Tests cover simultaneous claims, live/dangling symlinks and hardlinks, retained
directory identity across pathname replacement, partial writes, sticky sync
errors, late operations, queued rights, original clock limits and process death.
An overwrite variant must fail the retained-record predicate. Separate
constructed persistence states are labeled model evidence. A missing leaf can
still be created by the bare primitive: it has no knowledge of a former owner
generation. That weak control is intentional. The future issuer must refuse old
grants independently; this helper is not an at-most-once preparation service.

Issuer authority, slot custody and funding remain fixture inputs. Record bytes,
filesystem block observations, consumed attempts and unused resource promises
are distinct accounting domains. A successful result is only storage evidence.
Root/allocator integration, physical funding, restart reconciliation and retained
history capacity remain open. No installed behavior or qualification changes;
the normal client remains unavailable and swaps remain disabled.

## Disconnected persistent storage executor fixture

`tests/mercury-retention-executor.test.sh` exercises a separate native owner and
broker variant. The broker constructs the existing controller, then one fixed
storage child, before any worker. It audits exactly four descriptors before each
fork, closes both transferred endpoint copies, and returns to its two-descriptor
steady state. The storage child closes inherited broker roles, audits its image
and endpoint, closes the image, and reports SCRUB. The owner waits for SCRUB and
broker CLOSED before ARM. Slots go directly from owner to storage; neither slot
nor storage endpoint enters a later worker fork.

The four exact wire families are documented in
`tests/fixtures/retention-executor-profile.json`: `MRXE0001` service messages,
`MRXJ0001` job messages, copied `MRXQ0001` claim records and `MRXR0001` results.
Their version fields are numeric1. The old sealed-input MRPC/MRPO helper and its
parsers remain unchanged. All parser buffers must remain stable and disjoint;
output must not partly overlap input. The selected fixture origin, three grant
records and their shared current head H1 are explicit test inputs. They provide
no production issuer, root resolver, live construction identity or custody proof.

Only one storage job is active. The owner consumes its fixture grant before slot
opening, rechecks the selected head and local openness before ATTACH and PROCEED,
and closes its transferred directory copy once. Storage requires ATTACHED and
PROCEED before its one literal exclusive `claim` create. It performs at most32
write calls and one file and directory sync, then attempts both known closes.
Every receive/send phase has one combined32-call limit including polling and
interruptions. Truncated ancillary data is unresolved after known rights are
closed, with close uncertainty taking priority. No positive short transfer is
retried. No helper restart, alternate slot, deletion or repair follows failure.

Local completion is committed only after known closes and a timely direct kernel
clock sample. `next_job_ready` means those known closes succeeded; it does not
claim a one-descriptor audit. Every next ATTACH audits the two known descriptors
before creating anything. Tests inject an extra descriptor between successful
jobs and require that next audit to refuse. Queued-right controls demonstrate why
selected sender custody remains an assumption even when local closes succeeded.

A result never grants worker preparation by itself. The owner must have sent the
same consumed job, receive it before the original end, and recheck its current
fixture head, live-construction oracle and local openness in its short serializer.
It checks again before SPAWN, preparation and registration. A known controller
RPC failure also stops new work. Existing registered validation remains separate:
while storage is held in create, write or either sync, the owner can validate an
existing worker and the controller can finish its real exclusive-lock wait.

The third successful claim demonstrates persistent storage reuse only; it does
not reopen either of the two worker registration cells. The controller's original
one-second RPC deadline includes executor construction and storage work, and is
never reset. Ordinary per-run margins are recorded; expiry refuses without a
controller PROCEED or CLOSE. Blocking filesystem calls may outlast a deadline,
and already performed effects remain visible. This is not a hard return-time or
power-loss guarantee. tmpfs and ramfs syncs provide no device-barrier evidence.

Final process collection follows workers, controller, storage, then broker. Only
actual pid-specific waits establish collection; REPORT, EOF and kill requests do
not. Storage and controller each retain independent1024-call probe and collection
budgets. Before a forced cleanup signal, both recheck the original deadline after
the child wait returns; a delayed wait cannot reuse an earlier clock sample. An exhausted probe budget does not consume the collection budget.

The tests build each fixture image twice, compare the bytes, and keep native
traces, deadline margins and explicit failure outcomes when an evidence directory
is supplied. Set `TMPDIR` to an owned directory on ext4 to replay the complete
suite there; it creates disposable children. A deliberately weakened pre-send
root guard must permit a forbidden claim. A separate counterfeit-origin restart
can recreate a fixture-lost leaf using old public context: the bare native body
cannot prove continuity of live authority. Those are negative controls, not
qualification. Physical funding, live issuer/root integration, retained-history
capacity recovery and activation remain open. The normal9,280-byte client still
returns unavailable; nothing is installed and swaps remain disabled.
