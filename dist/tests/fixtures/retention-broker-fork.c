/* Test-only native broker/stub mechanisms. No live owner, grant or wire API.
 * Single-threaded; no opener/signal-handler threads and every close is once.
 * Config/commands and the deliberately weak mode exist only in this fixture. */
#include "retention-broker.h"
struct iov { void *base; mr_size length; };
struct message {
    void *name; unsigned name_length; struct iov *iov; mr_size iov_length;
    void *control; mr_size control_length; int flags;
};
struct header { mr_size length; int level,type; };
struct pollfd { int fd; short events,returned; };
struct event { mr_u32 kind,pid,a,b; mr_u64 mask,extra; };
struct received { int byte; unsigned rights,flags,good; mr_u64 after; };
_Static_assert(sizeof(struct message)==56 && sizeof(struct header)==16 && sizeof(struct event)==32,"fixture ABI");
static long raw(long n,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d;
    register long r8 __asm__("r8")=e;
    register long r9 __asm__("r9")=f;
    long answer;
    __asm__ volatile("syscall" : "=a"(answer) : "a"(n),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");
    return answer;
}
static __attribute__((noreturn)) void leave(int code) {
    raw(231,code,0,0,0,0,0);__builtin_unreachable();
}
static int close_once(int fd) { return raw(3,fd,0,0,0,0,0)==0; }
static mr_u64 fd_mask(void) {
    mr_u64 mask=0;unsigned i;
    /* Low-bit event diagnostics only. Acceptance uses complete enumeration. */
    for(i=0;i<64;++i)if(raw(72,i,1,0,0,0,0)>=0)mask|=1UL<<i;
    return mask;
}
static int send_event(int fd,unsigned kind,int pid,unsigned a,unsigned b,mr_u64 mask,mr_u64 extra,int passed_fd) {
    struct event event={kind,(mr_u32)pid,a,b,mask,extra};
    struct iov iov={&event,sizeof event};struct message msg;
    union { mr_u64 align; unsigned char bytes[24]; } control;
    memset(&msg,0,sizeof msg);msg.iov=&iov;msg.iov_length=1;
    if(passed_fd>=0) {
        struct header header={20,1,1};memset(&control,0,sizeof control);
        memcpy(control.bytes,&header,sizeof header);memcpy(control.bytes+16,&passed_fd,4);
        msg.control=control.bytes;msg.control_length=sizeof control;
    }
    return raw(46,fd,(long)&msg,64|16384,0,0,0)==sizeof event;
}
static struct received receive_control(int fd) {
    struct received result={-1,0,0,1,0};unsigned char byte=0;
    struct iov iov={&byte,1};struct message msg;
    union { mr_u64 align; unsigned char bytes[80]; } control;
    long amount;unsigned tries;
    for(tries=0;tries<8;++tries) {
        memset(&msg,0,sizeof msg);memset(&control,0,sizeof control);
        msg.iov=&iov;msg.iov_length=1;msg.control=control.bytes;msg.control_length=sizeof control;
        amount=raw(47,fd,(long)&msg,64|0x40000000,0,0,0);
        if(amount==-4)continue;
        if(amount==-11) {
            struct pollfd poll={fd,1,0};
            /* Fixture watchdog only; not a production request deadline. */
            if(raw(7,(long)&poll,1,2000,0,0,0)<=0)return result;
            continue;
        }
        if(amount!=1)return result;
        result.byte=byte;result.flags=(unsigned)msg.flags;
        if(msg.control_length>sizeof control)return result;
        {
            mr_size offset=0;
            while(offset+sizeof(struct header)<=msg.control_length) {
                struct header header;mr_size data,i;
                memcpy(&header,control.bytes+offset,sizeof header);
                if(header.length<sizeof header || header.length>msg.control_length-offset) {result.good=0;break;}
                data=header.length-sizeof header;
                if(header.level==1 && header.type==1) {
                    if(data%4)result.good=0;
                    for(i=0;i+4<=data;i+=4) {
                        int received_fd;long flags;
                        memcpy(&received_fd,control.bytes+offset+sizeof header+i,4);
                        flags=raw(72,received_fd,1,0,0,0,0);
                        if(flags<0 || !(flags&1))result.good=0;
                        ++result.rights;
                        if(!close_once(received_fd))result.good=0;
                    }
                } else result.good=0;
                offset+=(header.length+7)&~7UL;
            }
        }
        result.after=fd_mask();return result;
    }
    return result;
}
static int wait_child(int pid,int options,int *status) {
    long result;
    do {result=raw(61,pid,(long)status,options,0,0,0);} while(result==-4);
    return result==pid;
}
static void stop_self(void) {if(raw(62,raw(39,0,0,0,0,0,0),19,0,0,0,0))leave(92);}
static int stopped(int pid) {
    int status=0;return wait_child(pid,2,&status) && (status&255)==127 && (status>>8)==19;
}
static __attribute__((noreturn)) void child_a(int ctl,int image,int owner,int child,int mode) {
    struct received received;
    if(mode==3)stop_self(); /* Independent observer sees the inherited set. */
    if(!close_once(ctl) || !close_once(owner))leave(93);
    if(!send_event(child,2,(int)raw(39,0,0,0,0,0,0),0,0,fd_mask(),0,-1))leave(94);
    stop_self();received=receive_control(child);
    if(received.byte!='A' || !send_event(child,8,0,received.rights,received.flags,received.after,received.good,-1))leave(95);
    if(!close_once(child) || !close_once(image))leave(96);
    leave(0);
}
static __attribute__((noreturn)) void child_b(int ctl,int image,int owner,int child) {
    unsigned char magic[4];char *argv[]={(char *)"native-fixture-client",0};char *env[]={0};
    stop_self();
    if(!close_once(ctl) || !close_once(owner))leave(93);
    /* B_IMAGE shares an OFD. No flock/OFD lock, read/lseek or offset reliance. */
    if(raw(17,image,(long)magic,4,0,0,0)!=4 || memcmp(magic,"\177ELF",4))leave(94);
    if(!close_once(child))leave(95);
    raw(322,image,(long)"",(long)argv,(long)env,0x1000,0);
    leave(96);
}
int retention_entry(void) {
    mr_u32 config[4];mr_size offset=0;int ctl,image,mode,a=-1,b=-1,held_a=-1,code=90;int pair[2],status;
    mr_u64 before,start,end;int expected[4];struct mr_fd_result inventory;
    while(offset<sizeof config) {
        long n=raw(0,0,(long)((unsigned char *)config+offset),sizeof config-offset,0,0,0);
        if(n<=0)return 90;
        offset+=(mr_size)n;
    }
    ctl=(int)config[0];image=(int)config[1];mode=(int)config[2];
    if(ctl<3 || image<3 || ctl>=64 || image>=64 || ctl==image)return 90;
    if(!close_once(0) || !close_once(1) || !close_once(2))return 90;
    if(raw(72,ctl,2,1,0,0,0) || raw(72,image,2,1,0,0,0))return 90;
    if(mr_monotonic_ns(&start) || start>~0UL-MR_CLIENT_NS)return 90;
    end=start+MR_CLIENT_NS;expected[0]=ctl;expected[1]=image;
    if(mr_broker_check_fds(expected,2,start,end,&inventory)) {
        send_event(ctl,10,0,1,inventory.outcome,fd_mask(),(mr_u64)inventory.unexpected_fd,-1);return 2;
    }
    if(raw(53,1,1|0x80000,0,(long)pair,0,0))goto cleanup;
    before=fd_mask();expected[2]=pair[0];expected[3]=pair[1];
    if(mr_broker_check_fds(expected,4,start,end,&inventory)) {
        close_once(pair[0]);close_once(pair[1]);
        send_event(ctl,10,0,3,inventory.outcome,fd_mask(),(mr_u64)inventory.unexpected_fd,-1);code=2;goto cleanup;
    }
    a=(int)raw(57,0,0,0,0,0,0);
    if(a==0)child_a(ctl,image,pair[0],pair[1],mode);
    if(a<0) {close_once(pair[0]);close_once(pair[1]);goto cleanup;}
    if(!stopped(a)) {close_once(pair[0]);close_once(pair[1]);goto cleanup;}
    if(mode==1 || mode==2)held_a=pair[1];else if(!close_once(pair[1])) {close_once(pair[0]);goto cleanup;}
    if(!send_event(ctl,1,a,(unsigned)pair[0],(unsigned)pair[1],before,0,pair[0])) {close_once(pair[0]);goto cleanup;}
    if(!close_once(pair[0]) || !send_event(ctl,3,a,0,0,fd_mask(),mode==1 || mode==2,-1))goto cleanup;
    for(;;) {
        struct received received=receive_control(ctl);
        if(received.byte<0)goto cleanup;
        if(received.rights || received.flags&8 || !received.good) {
            if(!send_event(ctl,6,0,received.rights,received.flags,received.after,received.good,-1))goto cleanup;
            continue; /* All received rights closed; command is refused. */
        }
        if(received.byte=='b') {
            if(b>0 || raw(53,1,1|0x80000,0,(long)pair,0,0))goto cleanup;
            before=fd_mask();
            expected[2]=pair[0];expected[3]=pair[1];
            /* Mode1 is the explicit weak inheritance control, never a guard. */
            if(mode!=1 && mr_broker_check_fds(expected,4,start,end,&inventory)) {
                close_once(pair[0]);close_once(pair[1]);
                if(!send_event(ctl,10,0,2,inventory.outcome,before,(mr_u64)inventory.unexpected_fd,-1))goto cleanup;
                continue;
            }
            b=(int)raw(57,0,0,0,0,0,0);
            if(b==0)child_b(ctl,image,pair[0],pair[1]);
            if(b<0 || !stopped(b)) {close_once(pair[0]);close_once(pair[1]);goto cleanup;}
            if(!close_once(pair[1])) {close_once(pair[0]);goto cleanup;}
            if(!send_event(ctl,4,b,(unsigned)pair[0],(unsigned)pair[1],before,0,pair[0])) {close_once(pair[0]);goto cleanup;}
            if(!close_once(pair[0]))goto cleanup;
            if(held_a>=0) {int old=held_a;held_a=-1;if(!close_once(old))goto cleanup;}
            if(!send_event(ctl,5,b,0,0,fd_mask(),0,-1))goto cleanup;
        } else if(received.byte=='a') {
            if(a<=0 || !wait_child(a,0,&status))goto cleanup;
            a=-1;if(!send_event(ctl,7,0,(unsigned)status,0,fd_mask(),0,-1))goto cleanup;
        } else if(received.byte=='k') {
            if(b<=0 || !wait_child(b,0,&status))goto cleanup;
            b=-1;if(!send_event(ctl,9,0,(unsigned)status,0,fd_mask(),0,-1))goto cleanup;
        } else if(received.byte=='c') {
            if(a>0 || b<=0 || !send_event(ctl,11,0,0,0,fd_mask(),0,-1))goto cleanup;
            stop_self();if(!close_once(ctl))goto cleanup;ctl=-1;
            if(!wait_child(b,0,&status))goto cleanup;
            b=-1;if(status!=9)goto cleanup;
            code=0;break;
        } else if(received.byte=='q') {code=0;break;}
        else goto cleanup;
    }
cleanup:
    if(a>0) {raw(62,a,9,0,0,0,0);if(!wait_child(a,0,&status))code=91;}
    if(b>0) {raw(62,b,9,0,0,0,0);if(!wait_child(b,0,&status))code=91;}
    if(held_a>=0 && !close_once(held_a))code=91;
    return code;
}
