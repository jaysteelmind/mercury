#ifndef MERCURY_TEST_LAUNCH_PROFILE_H
#define MERCURY_TEST_LAUNCH_PROFILE_H
/* Disconnected test profile. No authority or normal-client entry. */
#include "retention-broker.h"
#include "retention-launch-table.h"
#define LT_ENV 384U
#define LT_PACKET 448U
#define LT_EOF 11
#define LT_EMPTY 12
struct lt_iov {void *base;mr_size size;};
struct lt_msg {void *name;unsigned name_len;struct lt_iov *iov;mr_size iov_count;void *control;mr_size control_size;int flags;};
struct lt_cmsg {mr_size length;int level,type;};
struct lt_time {long sec,nsec;};
struct lt_poll {int fd;short events,returned;};
_Static_assert(sizeof(struct lt_msg)==56 && sizeof(struct lt_cmsg)==16,"fixture socket ABI");
static inline long lt_raw(long n,long a,long b,long c,long d,long e,long f) {
 register long r10 __asm__("r10")=d;register long r8 __asm__("r8")=e;register long r9 __asm__("r9")=f;long answer;
 __asm__ volatile("syscall" : "=a"(answer) : "a"(n),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");return answer;
}
static inline __attribute__((noreturn)) void lt_exit(int code) {lt_raw(231,code,0,0,0,0,0);__builtin_unreachable();}
static inline mr_u32 lt_u32(const unsigned char *p) {mr_u32 v=0;unsigned i;for(i=0;i<4;++i)v|=(mr_u32)p[i]<<(i*8);return v;}
static inline mr_u64 lt_u64(const unsigned char *p) {mr_u64 v=0;unsigned i;for(i=0;i<8;++i)v|=(mr_u64)p[i]<<(i*8);return v;}
static inline void lt_put32(unsigned char *p,mr_u32 v) {unsigned i;for(i=0;i<4;++i)p[i]=(unsigned char)(v>>(i*8));}
static inline void lt_put64(unsigned char *p,mr_u64 v) {unsigned i;for(i=0;i<8;++i)p[i]=(unsigned char)(v>>(i*8));}
static inline int lt_nonzero(const unsigned char *p,mr_size n) {unsigned v=0;mr_size i;for(i=0;i<n;++i)v|=p[i];return v!=0;}
static inline int lt_close(int *fd) {int old=*fd;if(old<0)return 1;*fd=-1;return lt_raw(3,old,0,0,0,0,0)==0;}
static inline int lt_dispose(int *fds,unsigned n) {unsigned i;int good=1;for(i=0;i<n;++i)if(!lt_close(fds+i))good=0;return good;}
static inline int lt_clock(mr_u64 *last,mr_u64 end) {mr_u64 now;if(mr_monotonic_ns(&now) || now<*last)return 3;*last=now;return now>=end ? 2 : 0;}
static inline mr_u64 lt_end(const unsigned char *e) {
 mr_u64 s=lt_u64(e+112),a=lt_u64(e+368),b=lt_u64(e+376),cap=s>~0UL-MR_CLIENT_NS ? ~0UL : s+MR_CLIENT_NS;
 if(b<a)a=b;
 return cap<a ? cap : a;
}
static inline int lt_envelope(const unsigned char *e,mr_u64 now) {
 struct mr_request decoded;int result;
 if(memcmp(e,"MRTL0001",8) || lt_u32(e+8)!=LT_ENV || lt_u32(e+12)!=1 || !lt_u64(e+120) || !lt_nonzero(e+16,32) || !lt_nonzero(e+48,32) || !lt_nonzero(e+80,32))return 1;
 result=mr_decode_request(e+128,256,lt_u64(e+112),now,&decoded);
 return result==MR_OK ? 0 : result==MR_EXPIRED ? 2 : result==MR_CLOCK_INVALID ? 3 : 1;
}
static inline int lt_packet_valid(const unsigned char *p) {
 unsigned k=lt_u32(p+384),out=lt_u32(p+388),pid=lt_u32(p+392),status=lt_u32(p+396);mr_u64 bits=lt_u64(p+408);
 if(lt_envelope(p,lt_u64(p+112))==1 || k<1 || k>10 || out>10 || lt_nonzero(p+416,32))return 0;
 if(bits&~(mr_u64)lt_masks[k] || (lt_exact[k]>=0 && bits!=(unsigned)lt_exact[k]))return 0;
 if((bits&2 && !(bits&1)) || (bits&4 && !(bits&2)) || (bits&8 && !(bits&4)) || (bits&16 && !(bits&8)) || (bits&32 && !(bits&1)) || (bits&64 && !(bits&4)))return 0;
 if(k!=9 && k!=10 && out)return 0;
 if(k==10 && !out)return 0;
 if(pid>2147483647U || (k==2 && !pid))return 0;
 if(k!=2 && k!=9 && pid)return 0;
 if(k!=9 && status)return 0;
 if(k==9 && ((bits&64 && !pid) || (!(bits&64) && status) || (!out && (bits!=127 || status))))return 0;
 return 1;
}
static inline int lt_message(unsigned char *p,const unsigned char *e,unsigned kind,unsigned outcome,int pid,unsigned status,mr_u64 bits) {
 mr_u64 now;if(mr_monotonic_ns(&now))return 3;
 memcpy(p,e,LT_ENV);memset(p+LT_ENV,0,64);lt_put32(p+384,kind);lt_put32(p+388,outcome);lt_put32(p+392,(mr_u32)pid);lt_put32(p+396,status);lt_put64(p+400,now);lt_put64(p+408,bits);return 0;
}
static inline int lt_wait(int fd,short events,mr_u64 *last,mr_u64 end,unsigned *calls) {
 struct lt_poll poll={fd,events,0};struct lt_time timeout;mr_u64 left;int status=lt_clock(last,end);long n;
 if(status)return status;
 if(*calls>=32)return 4;
 left=end-*last;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);++*calls;
 n=lt_raw(271,(long)&poll,1,(long)&timeout,0,0,0);return n>=0 || n==-4 ? 0 : 4;
}
static inline int lt_send(int fd,const unsigned char *p,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 struct lt_iov iov={(void *)p,LT_PACKET};struct lt_msg msg;union {mr_u64 align;unsigned char bytes[32];} ancillary;
 unsigned calls=0;long n;int status;*sent=0;if(count>4)return 1;
 memset(&msg,0,sizeof msg);msg.iov=&iov;msg.iov_count=1;
 if(count) {struct lt_cmsg h={16+count*4,1,1};memset(&ancillary,0,sizeof ancillary);memcpy(ancillary.bytes,&h,16);memcpy(ancillary.bytes+16,fds,count*4);msg.control=ancillary.bytes;msg.control_size=(h.length+7)&~7UL;}
 while(calls<32) {
  status=lt_clock(last,end);if(status)return status;++calls;n=lt_raw(46,fd,(long)&msg,64|16384,0,0,0);
  if(n==-4)continue;
  if(n==-11) {status=lt_wait(fd,4,last,end,&calls);if(status)return status;continue;}
  if(n!=LT_PACKET)return 4; /* A positive short result is defensive/fault-only. */
  *sent=1;return lt_clock(last,end);
 }
 return 4;
}
static inline int lt_receive(int fd,unsigned char *out,int *fds,unsigned *count,mr_u64 *last,mr_u64 end,int wait) {
 unsigned char data[449];union {mr_u64 align;unsigned char bytes[80];} ancillary;
 struct lt_iov iov={data,sizeof data};struct lt_msg msg;unsigned calls=0;long n;int status,bad=0;mr_size off;*count=0;
 while(calls<32) {
  status=lt_clock(last,end);if(status)return status;
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  ++calls;n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);
  if(n==-4)continue;
  if(n==-11) {if(!wait)return LT_EMPTY;status=lt_wait(fd,1,last,end,&calls);if(status)return status;continue;}
  if(n<0)return 4;
  if(msg.control_size>sizeof ancillary || (msg.control_size && msg.control_size<16))return 10;
  off=0;
  while(off+16<=msg.control_size) {
   struct lt_cmsg h;mr_size i;memcpy(&h,ancillary.bytes+off,16);
   if(h.length<16 || h.length>msg.control_size-off) {bad=10;break;}
   if(h.level==1 && h.type==1) {
    if((h.length-16)%4)bad=10;
    for(i=16;i+4<=h.length;i+=4) {int got;memcpy(&got,ancillary.bytes+off+i,4);if(*count>=16) {bad=10;break;}fds[(*count)++]=got;}
   } else bad=1;
   off+=(h.length+7)&~7UL;
  }
  if(off<msg.control_size && !bad)bad=10;
  if(n!=LT_PACKET || msg.flags&~(0x40000000|128))bad=bad ? bad : (n==0 ? LT_EOF : 1);
  if(!bad && !lt_packet_valid(data))bad=1;
  if(!bad && *count!=lt_rights[lt_u32(data+384)])bad=5;
  if(!bad)bad=lt_clock(last,end);
  if(bad) {if(!lt_dispose(fds,*count))bad=7;*count=0;return bad;}
  memcpy(out,data,LT_PACKET);return 0;
 }
 return 4;
}
static inline int lt_input(int fd,unsigned char *e) {
 unsigned char b[385];long seals=lt_raw(72,fd,1034,0,0,0,0),n;
 if(seals<0 || (seals&15)!=15)return 1;
 n=lt_raw(17,fd,(long)b,sizeof b,0,0,0);if(n!=LT_ENV)return 1;
 memcpy(e,b,LT_ENV);return 0;
}
static inline int lt_type(int fd,unsigned type) {
 union {mr_u64 align;unsigned char bytes[144];} st;
 memset(&st,0,sizeof st);return !lt_raw(5,fd,(long)&st,0,0,0,0) && (lt_u32(st.bytes+24)&0xf000)==type;
}
static inline int lt_roles(const int *fds) {
 long flags=lt_raw(72,fds[3],3,0,0,0,0);int domain=0,type=0;unsigned size=4;
 if(!lt_type(fds[0],0x8000) || !lt_type(fds[2],0x8000) || !lt_type(fds[3],0x1000) || flags<0 || (flags&3)!=1)return 1;
 if(lt_raw(55,fds[1],1,39,(long)&domain,(long)&size,0) || size!=4 || domain!=1)return 1;
 size=4;if(lt_raw(55,fds[1],1,3,(long)&type,(long)&size,0) || size!=4 || type!=1)return 1;
 return 0;
}
#endif
