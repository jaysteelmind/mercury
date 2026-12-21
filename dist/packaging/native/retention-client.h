#ifndef MERCURY_RETENTION_CLIENT_H
#define MERCURY_RETENTION_CLIENT_H

/* Disconnected frame profile. Parsed bytes are never proof of live custody. */
#if !defined(__linux__) || !defined(__x86_64__)
#error "The native development profile requires Linux x86-64"
#endif
typedef __SIZE_TYPE__ mr_size;
typedef unsigned long mr_u64;
typedef unsigned int mr_u32;
_Static_assert(sizeof(mr_u64) == 8 && sizeof(mr_u32) == 4 && sizeof(void *) == 8, "native ABI");

#define MR_FRAME_BYTES 256U
#define MR_CLIENT_NS 1000000000UL
#define MR_REQUEST_VERSION 1U
enum mr_result { MR_OK, MR_BAD_FRAME, MR_BAD_CONTEXT, MR_EXPIRED, MR_CLOCK_INVALID, MR_BAD_REPLY };
struct mr_request {
    unsigned char frame[MR_FRAME_BYTES];
    mr_u64 entered_ns;
    mr_u64 checked_ns;
    mr_u64 end_ns;
};
void *memcpy(void *destination, const void *source, mr_size length);
void *memmove(void *destination, const void *source, mr_size length);
void *memset(void *destination, int value, mr_size length);
int memcmp(const void *left, const void *right, mr_size length);
/* Stable input and full struct storage required. No partial overlap is allowed;
 * exact frame == result->frame is allowed only within a full mr_request object.
 * Reply status storage must be disjoint from both input objects. Request word12
 * is version1; replies carry version in MRCR0001 and status in word12. */
int mr_decode_request(const unsigned char *frame, mr_size length, mr_u64 entered_ns,
                      mr_u64 now_ns, struct mr_request *result);
int mr_check_reply(const struct mr_request *request, const unsigned char *frame,
                   mr_size length, mr_u64 now_ns, mr_u32 *status);
enum mr_io_outcome { MR_IO_COMPLETE, MR_IO_INPUT, MR_IO_CHANNEL, MR_IO_CLOCK,
                     MR_IO_TIMEOUT, MR_IO_TRANSPORT, MR_IO_PROTOCOL };
struct mr_io_result {
    mr_u32 outcome, attempted, frame_result, reply_status;
    mr_u64 sent_bytes, received_bytes, end_ns, clock_reads, waits, send_calls, receive_calls;
};
_Static_assert(sizeof(struct mr_io_result) == 72, "I/O record ABI");
/* Direct kernel clock; failure leaves *now untouched. */
int mr_monotonic_ns(mr_u64 *now);
/* Disconnected one-shot exchange, never admission. Caller exclusively owns a
 * connected AF_UNIX SOCK_STREAM, O_NONBLOCK and FD_CLOEXEC, and closes it after
 * this call. No reuse/retry: write half is shut down after a complete request.
 * Input must remain stable; result storage must be disjoint from input. Caller
 * supplies original entry time and real custody; shape checks establish neither.
 * attempted is set before send, including EAGAIN; counters survive later errors.
 * Exactly one reply followed by EOF is required before the original end. */
int mr_exchange(int fd, const unsigned char *frame, mr_size length, mr_u64 entered_ns,
                struct mr_io_result *result);
#endif
