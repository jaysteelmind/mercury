/* Test-only native entry. Caller supplies private disposable descriptors. */
#include "retention-broker.h"
struct config { mr_u32 mode,count;int expected[4],probe,fault;mr_u32 error,flags;long adjust,delta; };
struct result { struct mr_fd_result scan;mr_u64 start,finished;mr_u32 probe_open,scan_open,returned,reserved;mr_u64 limit; };
struct filter { unsigned short code;unsigned char yes,no;mr_u32 value; };
struct program { unsigned short length;struct filter *filter; };
_Static_assert(sizeof(struct config)==56 && sizeof(struct result)==96,"test ABI");
static long raw(long number,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d;register long r8 __asm__("r8")=e;register long r9 __asm__("r9")=f;long answer;
    __asm__ volatile("syscall" : "=a"(answer) : "a"(number),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");return answer;
}
static int fault(int number,unsigned error) {
    struct filter insns[]={{0x20,0,0,0},{0x15,0,1,(mr_u32)number},{0x06,0,0,0x50000|error},{0x06,0,0,0x7fff0000}};
    struct program p={4,insns};
    return !raw(157,38,1,0,0,0,0) && !raw(157,22,2,(long)&p,0,0,0);
}
int retention_entry(void) {
    struct config c;struct result r;mr_size offset=0;mr_u64 limits[2];
    while(offset<sizeof c) {
        long n=raw(0,0,(long)((unsigned char *)&c+offset),sizeof c-offset,0,0,0);
        if(n<=0)return 90;
        offset+=(mr_size)n;
    }
    if(raw(3,0,0,0,0,0,0) || raw(3,2,0,0,0,0,0))return 91;
    if(c.mode==1) {
        if(raw(292,c.expected[1],0,0x80000,0,0,0) || raw(3,c.expected[1],0,0,0,0,0))return 92;
        c.expected[1]=0;c.probe=0;
    }
    if(c.flags&1) {
        limits[0]=limits[1]=32;
        if(raw(160,7,(long)limits,0,0,0,0))return 93;
    }
    if(raw(97,7,(long)limits,0,0,0,0))return 94;
    memset(&r,0,sizeof r);r.limit=limits[0];
    if(mr_monotonic_ns(&r.start))return 95;
    r.start=(mr_u64)((long)r.start+c.adjust);
    if(c.fault>=0 && !fault(c.fault,c.error))return 96;
    r.returned=(mr_u32)mr_broker_check_fds(c.flags&4 ? 0 : c.expected,c.count,r.start,(mr_u64)((long)r.start+c.delta),&r.scan);
    if(c.fault!=228 && mr_monotonic_ns(&r.finished))return 97;
    r.probe_open=raw(72,c.probe,1,0,0,0,0)>=0;
    r.scan_open=r.scan.scan_fd>=0 && raw(72,r.scan.scan_fd,1,0,0,0,0)>=0;
    return raw(1,1,(long)&r,sizeof r,0,0,0)==sizeof r ? 0 : 98;
}
