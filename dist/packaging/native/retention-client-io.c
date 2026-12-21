#include "retention-client.h"

/* Linux x86-64 kernel ABI only. No libc, vDSO, pathname or descriptor discovery. */
enum { NR_SENDTO=44, NR_RECVMSG=47, NR_SHUTDOWN=48, NR_GETSOCKOPT=55,
       NR_FCNTL=72, NR_CLOCK_GETTIME=228, NR_PPOLL=271 };
enum { AGAIN=11, INTERRUPTED=4, F_GETFD=1, F_GETFL=3, FD_CLOEXEC=1,
       O_NONBLOCK=2048, SOL_SOCKET=1, SO_TYPE=3, SO_DOMAIN=39,
       AF_UNIX=1, SOCK_STREAM=1, MSG_CTRUNC=8, MSG_TRUNC=32,
       MSG_DONTWAIT=64, MSG_NOSIGNAL=16384, MSG_CMSG_CLOEXEC=0x40000000,
       POLLIN=1, POLLOUT=4, POLLNVAL=32 };
struct kernel_time { long seconds, nanoseconds; };
struct kernel_poll { int fd; short events, returned; };
struct kernel_iovec { void *base; mr_size length; };
struct kernel_message {
    void *name; unsigned name_length;
    struct kernel_iovec *iov; mr_size iov_length;
    void *control; mr_size control_length; unsigned flags;
};
_Static_assert(sizeof(struct kernel_time)==16 && sizeof(struct kernel_poll)==8 &&
               sizeof(struct kernel_iovec)==16 && sizeof(struct kernel_message)==56,
               "kernel structure sizes");
_Static_assert(__builtin_offsetof(struct kernel_message,flags)==48, "kernel message flags");
static long raw(long number,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d;
    register long r8 __asm__("r8")=e;
    register long r9 __asm__("r9")=f;
    long answer;
    __asm__ volatile("syscall" : "=a"(answer) : "a"(number),"D"(a),"S"(b),"d"(c),
                     "r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");
    return answer;
}
int mr_monotonic_ns(mr_u64 *now) {
    struct kernel_time time;
    mr_u64 seconds, nanos;
    if (!now || raw(NR_CLOCK_GETTIME,1,(long)&time,0,0,0,0)) return -1;
    if (time.seconds<0 || time.nanoseconds<0 || time.nanoseconds>=1000000000L) return -1;
    seconds=(mr_u64)time.seconds; nanos=(mr_u64)time.nanoseconds;
    if (seconds>(~0UL-nanos)/MR_CLIENT_NS) return -1;
    *now=seconds*MR_CLIENT_NS+nanos;
    return 0;
}
static int observe(struct mr_io_result *r,mr_u64 *last,mr_u64 *now) {
    ++r->clock_reads;
    if (mr_monotonic_ns(now) || *now<*last) return MR_IO_CLOCK;
    *last=*now;
    return *now>=r->end_ns ? MR_IO_TIMEOUT : MR_IO_COMPLETE;
}
static int wait_ready(int fd,short events,struct mr_io_result *r,mr_u64 *last) {
    for (;;) {
        mr_u64 now,left;
        struct kernel_time timeout;
        struct kernel_poll poll={fd,events,0};
        int status=observe(r,last,&now);
        long answer;
        if (status) return status;
        left=r->end_ns-now;
        timeout.seconds=(long)(left/MR_CLIENT_NS);
        timeout.nanoseconds=(long)(left%MR_CLIENT_NS);
        ++r->waits;
        answer=raw(NR_PPOLL,(long)&poll,1,(long)&timeout,0,0,0);
        if (answer==-INTERRUPTED || answer==0) continue;
        if (answer<0 || (poll.returned&POLLNVAL)) return MR_IO_TRANSPORT;
        /* HUP/ERR are also readiness: the next nonblocking call observes them. */
        return MR_IO_COMPLETE;
    }
}
static int channel_shape(int fd) {
    long flags=raw(NR_FCNTL,fd,F_GETFL,0,0,0,0);
    int value; unsigned length=sizeof value;
    if (flags<0 || !(flags&O_NONBLOCK)) return 0;
    flags=raw(NR_FCNTL,fd,F_GETFD,0,0,0,0);
    if (flags<0 || !(flags&FD_CLOEXEC)) return 0;
    if (raw(NR_GETSOCKOPT,fd,SOL_SOCKET,SO_TYPE,(long)&value,(long)&length,0) ||
        length!=sizeof value || value!=SOCK_STREAM) return 0;
    length=sizeof value;
    return !raw(NR_GETSOCKOPT,fd,SOL_SOCKET,SO_DOMAIN,(long)&value,(long)&length,0) &&
           length==sizeof value && value==AF_UNIX;
}
int mr_exchange(int fd,const unsigned char *frame,mr_size length,mr_u64 entered_ns,
                struct mr_io_result *result) {
    struct mr_request request;
    unsigned char reply[MR_FRAME_BYTES+1];
    mr_u64 now,last=entered_ns;
    mr_u32 reply_status;
    int status=MR_IO_INPUT,decoded;
    long amount;
    if (!result) return MR_IO_INPUT;
    memset(result,0,sizeof *result);
    result->frame_result=~0U; result->reply_status=~0U;
    ++result->clock_reads;
    if (mr_monotonic_ns(&now)) { status=MR_IO_CLOCK; goto done; }
    decoded=mr_decode_request(frame,length,entered_ns,now,&request);
    result->frame_result=(mr_u32)decoded;
    if (decoded!=MR_OK) {
        status=decoded==MR_EXPIRED ? MR_IO_TIMEOUT :
               decoded==MR_CLOCK_INVALID ? MR_IO_CLOCK : MR_IO_INPUT;
        goto done;
    }
    last=now; result->end_ns=request.end_ns;
    if (!channel_shape(fd)) { status=MR_IO_CHANNEL; goto done; }
    while (result->sent_bytes<MR_FRAME_BYTES) {
        status=observe(result,&last,&now); if (status) goto done;
        result->attempted=1; ++result->send_calls;
        amount=raw(NR_SENDTO,fd,(long)(request.frame+result->sent_bytes),
                   MR_FRAME_BYTES-result->sent_bytes,MSG_DONTWAIT|MSG_NOSIGNAL,0,0);
        if (amount==-INTERRUPTED) continue;
        if (amount==-AGAIN) {
            status=wait_ready(fd,POLLOUT,result,&last); if (status) goto done;
            continue;
        }
        if (amount<=0 || (mr_u64)amount>MR_FRAME_BYTES-result->sent_bytes) {
            status=MR_IO_TRANSPORT; goto done;
        }
        result->sent_bytes+=(mr_u64)amount;
    }
    do {
        status=observe(result,&last,&now); if (status) goto done;
        amount=raw(NR_SHUTDOWN,fd,1,0,0,0,0);
    } while (amount==-INTERRUPTED);
    if (amount) { status=MR_IO_TRANSPORT; goto done; }
    for (;;) {
        struct kernel_iovec iov={reply+result->received_bytes,sizeof reply-result->received_bytes};
        struct kernel_message message;
        status=observe(result,&last,&now); if (status) goto done;
        memset(&message,0,sizeof message); message.iov=&iov; message.iov_length=1;
        ++result->receive_calls;
        amount=raw(NR_RECVMSG,fd,(long)&message,MSG_DONTWAIT|MSG_CMSG_CLOEXEC,0,0,0);
        if (amount==-INTERRUPTED) continue;
        if (amount==-AGAIN) {
            status=wait_ready(fd,POLLIN,result,&last); if (status) goto done;
            continue;
        }
        if (amount<0 || (mr_u64)amount>iov.length) { status=MR_IO_TRANSPORT; goto done; }
        result->received_bytes+=(mr_u64)amount;
        if ((message.flags&(MSG_TRUNC|MSG_CTRUNC)) || result->received_bytes>MR_FRAME_BYTES) {
            status=MR_IO_PROTOCOL; goto done;
        }
        if (amount==0) break;
    }
    if (result->received_bytes!=MR_FRAME_BYTES) { status=MR_IO_PROTOCOL; goto done; }
    status=observe(result,&last,&now); if (status) goto done;
    decoded=mr_check_reply(&request,reply,result->received_bytes,now,&reply_status);
    result->frame_result=(mr_u32)decoded;
    if (decoded!=MR_OK) {
        status=decoded==MR_EXPIRED ? MR_IO_TIMEOUT :
               decoded==MR_CLOCK_INVALID ? MR_IO_CLOCK : MR_IO_PROTOCOL;
        goto done;
    }
    /* Check immediately before reporting completion; never refresh the end. */
    status=observe(result,&last,&now); if (status) goto done;
    result->reply_status=reply_status;
done:
    result->outcome=(mr_u32)status;
    return status;
}
