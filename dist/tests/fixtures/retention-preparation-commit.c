/* Disconnected storage experiment. No issuer, grant, root or dispatch API. */
#include "retention-preparation-commit.h"
#include "retention-broker.h"
struct pc_observed {
    mr_u64 phase,status,effects,filesystem,written,create_calls,write_calls,
        file_sync_calls,dir_sync_calls,close_calls,input_closed,dir_closed,
        claim_closed,sent,send_calls,entered,end,last,clock_reads,
        scan_status,claim_fd,transport_status,input_valid,incoming_flags;
};
_Static_assert(sizeof(struct pc_observed)==192,"private observation ABI");
volatile struct pc_observed pc_observation;
static unsigned char input[512];
static int input_fd=4,directory_fd=3,result_fd=5,claim_fd=-1;
static long observed_error;
static long pc_raw(long number,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d;
    register long r8 __asm__("r8")=e;
    register long r9 __asm__("r9")=f;
    long answer;
    __asm__ volatile("syscall":"=a"(answer):"a"(number),"D"(a),"S"(b),"d"(c),
                     "r"(r10),"r"(r8),"r"(r9):"rcx","r11","memory");
    return answer;
}
static unsigned pc_clock(void) {
    mr_u64 now;volatile struct pc_observed *o=&pc_observation;
    ++o->clock_reads;
    if(mr_monotonic_ns(&now) || now<o->last)return 3;
    o->last=now;return now>=o->end ? 2 : 0;
}
static int pc_close(int *fd,unsigned role) {
    long answer;int old=*fd;volatile struct pc_observed *o=&pc_observation;
    if(old<0)return 1;
    *fd=-1;++o->close_calls;if(role==2)o->effects|=32;
    answer=pc_raw(3,old,0,0,0,0,0);
    if(answer) {observed_error=answer;o->status=7;return 0;}
    if(role==0)o->input_closed=1;
    if(role==1)o->dir_closed=1;
    if(role==2) {o->claim_closed=1;o->effects|=64;}
    return 1;
}
static int pc_socket(void) {
    unsigned size=sizeof(int);int value;long flags=pc_raw(72,5,3,0,0,0,0);
    if(flags<0 || !(flags&2048))return 0;
    if(pc_raw(55,5,1,3,(long)&value,(long)&size,0) || size!=sizeof(int) || value!=5)return 0;
    size=sizeof(int);return !pc_raw(55,5,1,39,(long)&value,(long)&size,0) && size==sizeof(int) && value==1;
}
static unsigned pc_no_input(void) {
    struct iovec {void *base;mr_u64 length;};
    struct message {void *name;mr_u32 name_length;struct iovec *iov;mr_u64 iov_count;
        void *control;mr_u64 control_size;mr_u32 flags;};
    union {mr_u64 align;unsigned char bytes[80];} ancillary;
    unsigned char data;struct iovec iov={&data,1};struct message msg;
    mr_u64 offset=0;long n;unsigned status=pc_clock();int uncertain=0;
    _Static_assert(sizeof(struct message)==56,"recvmsg ABI");
    if(status)return status;
    memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);
    msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
    n=pc_raw(47,5,(long)&msg,64|0x40000000,0,0,0);
    pc_observation.incoming_flags=msg.flags;
    if(n==-11)return pc_clock();
    if(n<0)return 4;
    /* This endpoint has no input operation. Dispose every identifiable returned
     * right once and refuse even zero-length records; never infer peer death.
     * An empty queue only describes this instant, not future peer behavior. */
    if(msg.control_size>sizeof ancillary)return 10;
    while(offset+16<=msg.control_size) {
        mr_u64 size=pc_u64(ancillary.bytes+offset),at;
        if(size<16 || size>msg.control_size-offset)return 10;
        if(pc_u32(ancillary.bytes+offset+8)!=1 || pc_u32(ancillary.bytes+offset+12)!=1 || (size-16)%4)return 10;
        for(at=offset+16;at<offset+size;at+=4) {
            mr_u32 number=pc_u32(ancillary.bytes+at);int fd;
            if(number>0x7fffffffU) {uncertain=1;continue;}
            fd=(int)number;if(!pc_close(&fd,3))status=7;
        }
        offset+=(size+7)&~7UL;
    }
    if(status==7)return 7;
    /* MSG_CTRUNC means not all ancillary data was returned. Known rights were
     * closed above; do not report their count as complete disposal evidence. */
    if((msg.flags&8) || uncertain || offset<msg.control_size)return 10;
    return 8;
}
static unsigned pc_prepare(void) {
    union {mr_u64 align;unsigned char bytes[144];} directory,input_stat;
    union {mr_u64 align;unsigned char bytes[120];} fs;
    volatile struct pc_observed *o=&pc_observation;
    mr_u64 dev,ino;long n;unsigned calls=0,used=0,i,status;unsigned char excess;
    int expected[2]={3,5};struct mr_fd_result inspection;
    memset(&fs,0,sizeof fs);
    n=pc_raw(138,3,(long)&fs,0,0,0,0);
    if(n) {observed_error=n;return 5;}o->filesystem=pc_u64(fs.bytes);
    for(i=3;i<=5;++i)if(pc_raw(72,i,2,1,0,0,0))return 5;
    if(!pc_socket())return 5;
    memset(&directory,0,sizeof directory);memset(&input_stat,0,sizeof input_stat);
    if(pc_raw(5,3,(long)&directory,0,0,0,0) || (pc_u32(directory.bytes+24)&0xf000)!=0x4000)return 5;
    dev=pc_u64(directory.bytes);ino=pc_u64(directory.bytes+8);
    if(pc_raw(5,4,(long)&input_stat,0,0,0,0) || (pc_u32(input_stat.bytes+24)&0xf000)!=0x8000 || pc_u64(input_stat.bytes+48)!=512)return 5;
    n=pc_raw(72,4,1034,0,0,0,0);if(n<0 || (n&15)!=15)return 5;
    while(used<512 && calls++<32) {
        status=pc_clock();if(status)return status;
        n=pc_raw(17,4,(long)(input+used),512-used,used,0,0);
        if(n==-4)continue;
        if(n<=0 || n>(long)(512-used))return 8;
        used+=(unsigned)n;
    }
    if(used!=512)return 8;
    status=pc_clock();if(status)return status;
    n=pc_raw(17,4,(long)&excess,1,512,0,0);if(n)return 8;
    if(!pc_close(&input_fd,0))return 7;
    status=pc_input(input,512,o->entered,o->last,dev,ino);if(status)return status;
    o->input_valid=1;o->end=pc_u64(input+416);
    if(!pc_fs(o->filesystem))return 4;
    o->phase=2;
    status=(unsigned)mr_broker_check_fds(expected,2,pc_u64(input+400),o->end,&inspection);
    o->scan_status=status;
    if(status==MR_FD_CLOSE)return 7;
    if(status==MR_FD_TIMEOUT)return 2;
    if(status==MR_FD_CLOCK)return 3;
    return status ? 5 : pc_no_input();
}
static unsigned pc_claim(void) {
    volatile struct pc_observed *o=&pc_observation;long n;unsigned status;
    o->phase=3;status=pc_clock();if(status)return status;
    o->effects|=1;++o->create_calls;
    n=pc_raw(257,3,(long)"claim",PC_CREATE_FLAGS,0600,0,0);
    if(n<0) {observed_error=n;return n==-17 ? 9 : n==-4 ? 10 : 6;}
    claim_fd=(int)n;o->claim_fd=(mr_u64)n;o->effects|=2;
    status=pc_clock();if(status)return status;
    o->phase=4;
    while(o->written<512 && o->write_calls<32) {
        status=pc_clock();if(status)return status;
        ++o->write_calls;n=pc_raw(1,claim_fd,(long)(input+o->written),512-o->written,0,0,0);
        if(n==-4)continue;
        if(n<=0 || n>(long)(512-o->written)) {observed_error=n<0 ? n : 0;return 8;}
        o->written+=(mr_u64)n;
        if(o->written==512)o->effects|=4;
        status=pc_clock();if(status)return status;
    }
    if(o->written!=512)return 8;
    o->phase=5;status=pc_clock();if(status)return status;
    ++o->file_sync_calls;n=pc_raw(74,claim_fd,0,0,0,0,0);
    /* A first fsync error is sticky uncertainty: a later fsync cannot repair
     * its evidence. Never retry it or infer persistence from a matching leaf. */
    if(n) {observed_error=n;return 10;}o->effects|=8;
    status=pc_clock();if(status)return status;
    o->phase=6;status=pc_clock();if(status)return status;
    ++o->dir_sync_calls;n=pc_raw(74,3,0,0,0,0,0);
    if(n) {observed_error=n;return 10;}o->effects|=16;
    return pc_clock();
}
static void pc_emit(void) {
    unsigned char b[128];unsigned status;long n;volatile struct pc_observed *o=&pc_observation;
    if(!o->input_valid || result_fd<0)return;
    o->phase=8;status=pc_clock();if(status && o->status!=7 && o->status!=10)o->status=status;
    /* A failed/regressing clock cannot timestamp an interpretable result. */
    if(status==3 || o->status==3)return;
    memset(b,0,sizeof b);memcpy(b,"MRPO0001",8);pc_put32(b+8,128);pc_put32(b+12,1);
    pc_put32(b+16,(mr_u32)o->status);pc_put32(b+20,(mr_u32)o->effects);pc_put64(b+24,o->filesystem);
    memcpy(b+32,input+160,32);memcpy(b+64,input+224,32);pc_put64(b+96,o->end);
    pc_put64(b+104,o->last);pc_put64(b+112,o->written);pc_put32(b+120,(mr_u32)observed_error);
    /* One best-effort nonblocking observation, including terminal errors after
     * expiry. A successful-shaped late packet still requires receiver cutoff
     * and exact process completion; this result never grants dispatch. */
    ++o->send_calls;n=pc_raw(44,5,(long)b,128,64|16384,0,0);
    if(n==128)o->sent=1;else o->transport_status=8;
    status=pc_clock();if(status && o->status!=7 && o->status!=10)o->status=status;
}
int pc_entry(const mr_u64 *stack) {
    volatile struct pc_observed *o=&pc_observation;mr_u64 now;
    const char *name;unsigned i;
    o->phase=1;o->claim_fd=~0UL;o->scan_status=~0UL;
    if(!stack || stack[0]!=1 || stack[2] || stack[3]) {o->status=1;goto finish;}
    name=(const char *)stack[1];
    for(i=0;i<sizeof "mercury-preparation-fixture";++i)
        if(name[i]!="mercury-preparation-fixture"[i]) {o->status=1;goto finish;}
    ++o->clock_reads;
    if(mr_monotonic_ns(&now) || now>~0UL-MR_CLIENT_NS) {o->status=3;goto finish;}
    o->entered=o->last=now;o->end=now+MR_CLIENT_NS;
    o->status=pc_prepare();if(!o->status)o->status=pc_claim();
finish:
    o->phase=7;
    pc_close(&claim_fd,2);pc_close(&input_fd,0);pc_close(&directory_fd,1);
    pc_emit();
    if(result_fd>=0) {int fd=result_fd;result_fd=-1;if(pc_raw(3,fd,0,0,0,0,0))o->transport_status=7;}
    o->phase=9;
    return o->status==2 ? 124 : o->status || o->transport_status ? 65 : 0;
}
