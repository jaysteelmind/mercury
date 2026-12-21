/* Test-only native driver. Never linked into the normal client artifact. */
#include "retention-client.h"

static long call3(long n, long a, long b, long c) {
    long result;
    __asm__ volatile("syscall" : "=a"(result) : "a"(n), "D"(a), "S"(b), "d"(c) : "rcx", "r11", "memory");
    return result;
}
static mr_u32 get32(const unsigned char *p) {
    mr_u32 n = 0;
    unsigned i;
    for (i = 0; i < 4; ++i) n |= (mr_u32)p[i] << (8 * i);
    return n;
}
static mr_u64 get64(const unsigned char *p) {
    mr_u64 n = 0;
    unsigned i;
    for (i = 0; i < 8; ++i) n |= (mr_u64)p[i] << (8 * i);
    return n;
}
static void put64(unsigned char *p, mr_u64 n, unsigned bytes) {
    unsigned i;
    for (i = 0; i < bytes; ++i) p[i] = (unsigned char)(n >> (8 * i));
}
static unsigned memory_checks(void) {
    unsigned char a[64], b[64];
    unsigned i, mask = 0, ok = 1;
    memset(b, 0xa5, sizeof b);
    if (memset(b + 3, 0x12, 17) != b + 3) ok = 0;
    for (i = 0; i < 64; ++i) if (b[i] != (i >= 3 && i < 20 ? 0x12 : 0xa5)) ok = 0;
    if (ok) mask |= 1;
    for (i = 0; i < 64; ++i) a[i] = (unsigned char)i;
    memset(b, 0xa5, sizeof b); ok = 1;
    if (memcpy(b + 1, a + 2, 31) != b + 1) ok = 0;
    for (i = 0; i < 64; ++i) if (b[i] != (i >= 1 && i < 32 ? i + 1 : 0xa5)) ok = 0;
    if (ok) mask |= 2;
    ok = 1; memcpy(b, a, 64);
    if (memmove(b + 3, b, 40) != b + 3) ok = 0;
    for (i = 0; i < 64; ++i) if (b[i] != (i >= 3 && i < 43 ? i - 3 : i)) ok = 0;
    memcpy(b, a, 64);
    if (memmove(b, b + 3, 40) != b) ok = 0;
    for (i = 0; i < 64; ++i) if (b[i] != (i < 40 ? i + 3 : i)) ok = 0;
    if (memmove(b, b, 64) != b || memmove(0, 0, 0) != 0) ok = 0;
    if (ok) mask |= 4;
    memcpy(b, a, 64); ok = memcmp(a, b, 64) == 0 && memcmp(0, 0, 0) == 0;
    b[63] = 255;
    if (memcmp(a, b, 64) >= 0 || memcmp(b, a, 64) <= 0) ok = 0;
    b[0] = 255;
    if (memcmp(a, b, 1) >= 0 || memcmp(b, a, 1) <= 0) ok = 0;
    if (ok) mask |= 8;
    return mask;
}
int retention_entry(void) {
    unsigned char in[554], out[32], old[sizeof(struct mr_request)];
    struct mr_request request;
    mr_size count = 0;
    mr_u32 status = 0xffffffffU;
    int decoded, replied = 0xffff;
    while (count < sizeof in) {
        long n = call3(0, 0, (long)(in + count), (long)(sizeof in - count));
        if (n <= 0) return 90;
        count += (mr_size)n;
    }
    memset(&request, 0xa5, sizeof request);
    memcpy(old, &request, sizeof request);
    decoded = mr_decode_request(in + 40, get32(in + 4), get64(in + 16), get64(in + 24), &request);
    if (decoded == MR_OK && get32(in) == 2)
        replied = mr_check_reply(&request, in + 297, get32(in + 8), get64(in + 32), &status);
    memset(out, 0, sizeof out);
    put64(out, (mr_u32)decoded, 4);
    put64(out + 4, (mr_u32)replied, 4);
    put64(out + 8, status, 4);
    put64(out + 12, memcmp(old, &request, sizeof request) == 0, 4);
    put64(out + 16, decoded == MR_OK ? request.end_ns : 0, 8);
    put64(out + 24, memory_checks(), 4);
    /* Bytes28..31 remain zero: this driver never grants runtime admission. */
    return call3(1, 1, (long)out, sizeof out) == sizeof out ? 0 : 91;
}
