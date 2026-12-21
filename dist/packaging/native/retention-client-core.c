#include "retention-client.h"

/* Volatile byte accesses keep the four freestanding primitives self-contained. */
void *memcpy(void *destination, const void *source, mr_size length) {
    volatile unsigned char *d = destination;
    const volatile unsigned char *s = source;
    mr_size i;
    for (i = 0; i < length; ++i) d[i] = s[i];
    return destination;
}
void *memmove(void *destination, const void *source, mr_size length) {
    volatile unsigned char *d = destination;
    const volatile unsigned char *s = source;
    mr_size i;
    if ((mr_size)destination < (mr_size)source) {
        for (i = 0; i < length; ++i) d[i] = s[i];
    } else {
        for (i = length; i != 0; --i) d[i - 1] = s[i - 1];
    }
    return destination;
}
void *memset(void *destination, int value, mr_size length) {
    volatile unsigned char *d = destination;
    mr_size i;
    for (i = 0; i < length; ++i) d[i] = (unsigned char)value;
    return destination;
}
int memcmp(const void *left, const void *right, mr_size length) {
    const volatile unsigned char *a = left, *b = right;
    mr_size i;
    for (i = 0; i < length; ++i) {
        if (a[i] < b[i]) return -1;
        if (a[i] > b[i]) return 1;
    }
    return 0;
}
static mr_u32 read32(const unsigned char *p) {
    mr_u32 n = 0;
    unsigned i;
    for (i = 0; i < 4; ++i) n |= (mr_u32)p[i] << (8 * i);
    return n;
}
static mr_u64 read64(const unsigned char *p) {
    mr_u64 n = 0;
    unsigned i;
    for (i = 0; i < 8; ++i) n |= (mr_u64)p[i] << (8 * i);
    return n;
}
int mr_decode_request(const unsigned char *frame, mr_size length, mr_u64 entered_ns,
                      mr_u64 now_ns, struct mr_request *result) {
    mr_u64 original, requested, end, cap;
    unsigned field, i;
    if (!frame || !result || length != MR_FRAME_BYTES) return MR_BAD_FRAME;
    if (memcmp(frame, "MRCV0001", 8) || read32(frame + 8) != MR_FRAME_BYTES || read32(frame + 12) != MR_REQUEST_VERSION)
        return MR_BAD_FRAME;
    for (field = 0; field < 7; ++field) {
        unsigned nonzero = 0;
        for (i = 0; i < 32; ++i) nonzero |= frame[16 + 32 * field + i];
        if (!nonzero) return MR_BAD_CONTEXT;
    }
    if (now_ns < entered_ns) return MR_CLOCK_INVALID;
    original = read64(frame + 240); requested = read64(frame + 248);
    cap = entered_ns > ~0UL - MR_CLIENT_NS ? ~0UL : entered_ns + MR_CLIENT_NS;
    end = original < requested ? original : requested;
    if (cap < end) end = cap;
    if (now_ns >= end) return MR_EXPIRED;
    /* No output is changed on refusal. The caller must supply stable memory. */
    memcpy(result->frame, frame, MR_FRAME_BYTES);
    result->entered_ns = entered_ns;
    result->checked_ns = now_ns;
    result->end_ns = end;
    return MR_OK;
}
int mr_check_reply(const struct mr_request *request, const unsigned char *frame,
                   mr_size length, mr_u64 now_ns, mr_u32 *status) {
    mr_u32 value;
    if (!request || !frame || !status || length != MR_FRAME_BYTES) return MR_BAD_REPLY;
    if (now_ns < request->entered_ns || now_ns < request->checked_ns) return MR_CLOCK_INVALID;
    if (now_ns >= request->end_ns) return MR_EXPIRED;
    if (memcmp(frame, "MRCR0001", 8) || read32(frame + 8) != MR_FRAME_BYTES) return MR_BAD_REPLY;
    value = read32(frame + 12);
    if (value != 0 && value != 2 && value != 3) return MR_BAD_REPLY;
    if (memcmp(frame + 16, request->frame + 16, MR_FRAME_BYTES - 16)) return MR_BAD_CONTEXT;
    *status = value;
    return MR_OK;
}
