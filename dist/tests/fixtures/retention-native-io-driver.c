/* Test-only entry. No fixture option is linked into the normal native entry. */
#include "retention-client.h"
static long raw(long n,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d;
    register long r8 __asm__("r8")=e;
    register long r9 __asm__("r9")=f;
    long answer;
    __asm__ volatile("syscall" : "=a"(answer) : "a"(n),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");
    return answer;
}
#if !defined(CLOCK_PROBE_ONLY) || defined(DENY_CLOCK)
static int deny_syscall(mr_u32 number,mr_u32 error) {
    struct filter { unsigned short code; unsigned char jt,jf; mr_u32 k; } filter[] = {
        {0x20,0,0,0},{0x15,0,1,number},{0x06,0,0,0x00050000|error},{0x06,0,0,0x7fff0000}
    };
    struct program { unsigned short length; void *filter; } program={4,filter};
    return raw(157,38,1,0,0,0,0) || raw(317,1,0,(long)&program,0,0,0);
}
#endif
#ifdef CLOCK_PROBE_ONLY
int retention_entry(void) {
    mr_u64 a=12345,b=0;
#ifdef DENY_CLOCK
    if (deny_syscall(228,1)) return 95;
    (void)b;
    return mr_monotonic_ns(&a)!=0 && a==12345 ? 0 : 96;
#else
    /* Keep the test syscall primitive used with the strict warning recipe. */
    (void)&raw;
    return mr_monotonic_ns(&a)==0 && mr_monotonic_ns(&b)==0 && a>0 && b>=a ? 0 : 97;
#endif
}
#else
static mr_u32 get32(const unsigned char *p) {
    mr_u32 n=0;unsigned i;for(i=0;i<4;++i)n|=(mr_u32)p[i]<<(8*i);return n;
}
static mr_u64 get64(const unsigned char *p) {
    mr_u64 n=0;unsigned i;for(i=0;i<8;++i)n|=(mr_u64)p[i]<<(8*i);return n;
}
static void put(unsigned char *p,mr_u64 n,unsigned bytes) {
    unsigned i;for(i=0;i<bytes;++i)p[i]=(unsigned char)(n>>(8*i));
}
static unsigned fd_count(void) {
    unsigned i,n=0;for(i=0;i<128;++i)if(raw(72,i,1,0,0,0,0)>=0)++n;return n;
}
int retention_entry(void) {
    unsigned char in[280],out[128];
    struct mr_io_result result;
    mr_u64 entered=0,finished=0;mr_size n=0;unsigned before,after;int fd,code;
    if(mr_monotonic_ns(&entered))return 98;
    while(n<sizeof in){long amount=raw(0,0,(long)(in+n),(long)(sizeof in-n),0,0,0);if(amount<=0)return 90;n+=(mr_size)amount;}
    fd=(int)get32(in);
    if(get64(in+16))entered=get64(in+16);
    if(get32(in+4)!=1){long flags=raw(72,fd,1,0,0,0,0);if(flags>=0)raw(72,fd,2,flags|1,0,0,0);}
    /* Kernel-returned EINTR fault schedules, only in this fixture process. */
    if(get32(in+4)>=2 && get32(in+4)<=5) {
        const mr_u32 numbers[]={44,47,271,48};
        if(deny_syscall(numbers[get32(in+4)-2],4))return 95;
    }
    before=fd_count();code=mr_exchange(fd,in+24,get32(in+8),entered,&result);after=fd_count();
    if(mr_monotonic_ns(&finished))return 98;
    memset(out,0,sizeof out);memcpy(out,&result,sizeof result);
    put(out+72,entered,8);put(out+80,finished,8);put(out+88,before,4);put(out+92,after,4);put(out+96,(mr_u32)code,4);
    /* The trailing zero words are never an admission grant. */
    if(fd>=0)raw(3,fd,0,0,0,0,0);
    return raw(1,1,(long)out,sizeof out,0,0,0)==sizeof out ? 0 : 91;
}
#endif
