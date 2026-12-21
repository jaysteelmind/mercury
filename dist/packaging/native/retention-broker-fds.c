#include "retention-broker.h"

/* Linux x86-64 kernel ABI; no libc, path choice or descriptor-limit sweep. */
struct fd_filesystem {
    long kind, block_size;
    mr_u64 blocks, free_blocks, available_blocks, files, free_files;
    int identifier[2];
    long name_length, fragment_size, flags, spare[4];
};
_Static_assert(sizeof(struct fd_filesystem)==120, "statfs ABI");
static long raw(long number,long a,long b,long c,long d) {
    register long r10 __asm__("r10")=d;
    long answer;
    __asm__ volatile("syscall" : "=a"(answer) : "a"(number),"D"(a),"S"(b),"d"(c),"r"(r10) : "rcx","r11","memory");
    return answer;
}
static int observe(struct mr_fd_result *r,mr_u64 *last) {
    mr_u64 now;
    ++r->clock_reads;
    if(mr_monotonic_ns(&now) || now<*last)return MR_FD_CLOCK;
    *last=now;
    return now>=r->end_ns ? MR_FD_TIMEOUT : MR_FD_OK;
}
/* Kernel names are canonical decimal FDs; require a bounded NUL and reject
 * trailing garbage before it. Padding after the NUL has no defined contents. */
static int number(const unsigned char *name,mr_size length,int *fd) {
    mr_size i=0;mr_u32 value=0;
    while(i<length && name[i]) {
        unsigned digit=(unsigned)name[i]-'0';
        if(i>=10 || digit>9 || (i && name[0]=='0') || value>(2147483647U-digit)/10U)return 0;
        value=value*10+digit;++i;
    }
    if(!i || i==length)return 0;
    *fd=(int)value;return 1;
}
int mr_broker_check_fds(const int *expected,mr_size count,mr_u64 start,mr_u64 end,
                        struct mr_fd_result *r) {
    unsigned char buffer[1024];struct fd_filesystem filesystem;
    mr_u64 last=start,cap;
    mr_size i,j;unsigned seen=0,dots=0,own=0;
    int status=MR_FD_INPUT,scanner=-1;
    long answer;
    if(!r)return MR_FD_INPUT;
    memset(r,0,sizeof *r);r->unexpected_fd=-1;r->scan_fd=-1;
    if(!expected || (count!=2 && count!=4) || end<start)goto finish;
    for(i=0;i<count;++i) {
        if(expected[i]<0)goto finish;
        for(j=0;j<i;++j)if(expected[j]==expected[i])goto finish;
    }
    cap=start>~0UL-MR_CLIENT_NS ? ~0UL : start+MR_CLIENT_NS;
    r->end_ns=end<cap ? end : cap;
    /* Check existence before opening the scanner, which could otherwise fill
     * a hole in the expected set and appear to validate a missing role. */
    for(i=0;i<count;++i) {
        status=observe(r,&last);if(status)goto finish;
        answer=raw(72,expected[i],1,0,0);
        if(answer<0) {status=answer==-9 ? MR_FD_MISSING : MR_FD_UNAVAILABLE;goto finish;}
    }
    status=observe(r,&last);if(status)goto finish;
    answer=raw(257,-100,(long)"/proc/self/fd",65536|524288|131072,0);
    if(answer<0) {status=MR_FD_UNAVAILABLE;goto finish;}
    scanner=(int)answer;r->scan_fd=scanner;
    for(i=0;i<count;++i)if(scanner==expected[i]) {status=MR_FD_VIEW;goto finish;}
    status=observe(r,&last);if(status)goto finish;
    memset(&filesystem,0,sizeof filesystem);
    if(raw(138,scanner,(long)&filesystem,0,0)) {status=MR_FD_UNAVAILABLE;goto finish;}
    if(filesystem.kind!=0x9fa0) {status=MR_FD_VIEW;goto finish;}
    while(r->read_calls<8) {
        mr_size offset=0;
        status=observe(r,&last);if(status)goto finish;
        ++r->read_calls;answer=raw(217,scanner,(long)buffer,sizeof buffer,0);
        if(answer==-4)continue;
        if(answer<0) {status=MR_FD_UNAVAILABLE;goto finish;}
        if(answer>(long)sizeof buffer) {status=MR_FD_VIEW;goto finish;}
        if(!answer) {
            status=(!own || dots!=3) ? MR_FD_VIEW :
                   seen!=((1U<<count)-1) ? MR_FD_MISSING : MR_FD_OK;
            goto finish;
        }
        while(offset<(mr_size)answer) {
            const unsigned char *record=buffer+offset,*name;
            mr_size remaining=(mr_size)answer-offset,length;
            int fd=-1;unsigned bit=0;
            status=observe(r,&last);if(status)goto finish;
            if(remaining<24) {status=MR_FD_VIEW;goto finish;}
            name=record+19;
            length=(mr_size)record[16]|((mr_size)record[17]<<8);
            if(length<24 || length>remaining || length%8) {status=MR_FD_VIEW;goto finish;}
            if(name[0]=='.' && !name[1])bit=1;
            else if(name[0]=='.' && name[1]=='.' && !name[2])bit=2;
            if(bit) {
                if(record[18]!=4 || (dots&bit)) {status=MR_FD_VIEW;goto finish;}
                dots|=bit;
            } else {
                if(record[18]!=10 || !number(name,length-19,&fd)) {status=MR_FD_VIEW;goto finish;}
                if(fd==scanner) {
                    if(own) {status=MR_FD_VIEW;goto finish;}
                    own=1;
                } else {
                    for(i=0;i<count && expected[i]!=fd;++i){}
                    if(i==count) {r->unexpected_fd=fd;status=MR_FD_UNEXPECTED;goto finish;}
                    if(seen&(1U<<i)) {status=MR_FD_VIEW;goto finish;}
                    seen|=1U<<i;++r->seen_expected;
                }
            }
            ++r->entries;
            if(r->entries>count+3) {status=MR_FD_VIEW;goto finish;}
            offset+=length;
        }
    }
    status=MR_FD_LIMIT;
finish:
    r->inspection_outcome=(mr_u32)status;
    if(scanner>=0) {
        /* Cleanup is owed even after the deadline. Never retry an uncertain
         * close: the descriptor number could have been reused. */
        r->close_attempted=1;
        if(raw(3,scanner,0,0,0))status=MR_FD_CLOSE;
        else r->closed=1;
    }
    if(status==MR_FD_OK)status=observe(r,&last);
    r->outcome=(mr_u32)status;
    return status;
}
