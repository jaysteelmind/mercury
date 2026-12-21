#ifndef MERCURY_RETENTION_BROKER_H
#define MERCURY_RETENTION_BROKER_H
#include "retention-client.h"

/* Disconnected broker primitive; never linked into the normal client image. */
enum mr_fd_outcome { MR_FD_OK, MR_FD_INPUT, MR_FD_UNAVAILABLE, MR_FD_UNEXPECTED,
                     MR_FD_MISSING, MR_FD_TIMEOUT, MR_FD_CLOCK, MR_FD_VIEW,
                     MR_FD_CLOSE, MR_FD_LIMIT };
struct mr_fd_result {
    mr_u32 outcome, inspection_outcome, entries, seen_expected;
    int unexpected_fd, scan_fd;
    mr_u32 close_attempted, closed;
    mr_u64 end_ns, clock_reads, read_calls;
};
_Static_assert(sizeof(struct mr_fd_result)==56, "FD inventory record ABI");
/* Caller prerequisites: a trusted correct /proc/self/fd procfs view and an
 * exclusively owned single-thread FD table, with no concurrent signal handler,
 * thread or CLONE_FILES sharer changing it. Procfs magic does not prove these.
 * Expected contains exactly two or four distinct nonnegative descriptors.
 * Stable input and writable full result storage must be disjoint. This checks
 * a descriptor set, never descriptor identity, role binding, custody or grants.
 * The only temporary descriptor is recorded even after a successful close.
 * A close failure refuses and retains uncertainty; do not retry close after
 * possible reuse. Unexpected descriptors are never closed or repaired here.
 * original_start/end refer to the same original operation, never a fresh guard
 * budget. The cap is min(original_end, original_start + one second). No success
 * permits intervening FD allocations/mutations before the intended fork.
 * Fixed buffers and eight read attempts bound work, not kernel/scheduler stalls.
 */
int mr_broker_check_fds(const int *expected, mr_size count, mr_u64 original_start_ns,
                        mr_u64 original_end_ns, struct mr_fd_result *result);
#endif
