#ifndef MERCURY_TEST_STARTUP_PROFILE_H
#define MERCURY_TEST_STARTUP_PROFILE_H
/* Public, forgeable fixture metadata. No production entry or authority API. */
#include "retention-broker.h"
#include "startup-table.h"
#define ST_RECORD 256U
#define ST_PACKET 320U
#define ST_EOF 11
#define ST_EMPTY 12
#define ST_UNKNOWN 0xffffffffU
struct st_iov {void *base;mr_size size;};
struct st_msg {void *name;unsigned name_len;struct st_iov *iov;mr_size iov_count;void *control;mr_size control_size;int flags;};
struct st_cmsg {mr_size length;int level,type;};
struct st_time {long sec,nsec;};
struct st_poll {int fd;short events,returned;};
_Static_assert(sizeof(struct st_msg)==56 && sizeof(struct st_cmsg)==16,"fixture socket ABI");
static inline long st_raw(long n,long a,long b,long c,long d,long e,long f) {
 register long r10 __asm__("r10")=d;register long r8 __asm__("r8")=e;register long r9 __asm__("r9")=f;long answer;
 __asm__ volatile("syscall" : "=a"(answer) : "a"(n),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory");return answer;
}
static inline __attribute__((noreturn)) void st_exit(int code) {st_raw(231,code,0,0,0,0,0);__builtin_unreachable();}
static inline mr_u32 st_u32(const unsigned char *p) {mr_u32 v=0;unsigned i;for(i=0;i<4;++i)v|=(mr_u32)p[i]<<(i*8);return v;}
static inline mr_u64 st_u64(const unsigned char *p) {mr_u64 v=0;unsigned i;for(i=0;i<8;++i)v|=(mr_u64)p[i]<<(i*8);return v;}
static inline void st_put32(unsigned char *p,mr_u32 v) {unsigned i;for(i=0;i<4;++i)p[i]=(unsigned char)(v>>(i*8));}
static inline void st_put64(unsigned char *p,mr_u64 v) {unsigned i;for(i=0;i<8;++i)p[i]=(unsigned char)(v>>(i*8));}
static inline int st_nonzero(const unsigned char *p,mr_size n) {unsigned v=0;mr_size i;for(i=0;i<n;++i)v|=p[i];return v!=0;}
static inline int st_close(int *fd) {int old=*fd;if(old<0)return 1;*fd=-1;return st_raw(3,old,0,0,0,0,0)==0;}
static inline int st_dispose(int *fds,unsigned n) {unsigned i;int good=1;for(i=0;i<n;++i)if(!st_close(fds+i))good=0;return good;}
static inline int st_clock(mr_u64 *last,mr_u64 end) {mr_u64 now;if(mr_monotonic_ns(&now) || now<*last)return 3;*last=now;return now>=end ? 2 : 0;}
static inline mr_u64 st_add(mr_u64 a,mr_u64 b) {return a>~0UL-b ? ~0UL : a+b;}
static inline int st_equal_text(const char *s,const char *expected,mr_size n) {mr_size i;for(i=0;i<n;++i)if(!s[i] || s[i]!=expected[i])return 0;return !s[n];}
static inline int st_stack(const mr_u64 *stack,unsigned argc,const char *name,mr_size size) {
 const char *const *args=(const char *const *)(stack+1);
 return stack[0]==argc && args[argc]==0 && args[argc+1]==0 && st_equal_text(args[0],name,size);
}
static inline int st_record_valid(const unsigned char *p) {
 mr_u64 start=st_u64(p+144);
 return !memcmp(p,"MRSB0001",8) && st_u32(p+8)==ST_RECORD && st_u32(p+12)==1 && st_nonzero(p+16,32) && st_nonzero(p+48,32) && st_nonzero(p+80,32) && st_nonzero(p+112,32) && start && st_u64(p+152)==st_add(start,MR_CLIENT_NS) && st_u64(p+160)==st_add(start,10*MR_CLIENT_NS) && !st_nonzero(p+168,88);
}
static inline int st_record_clock(const unsigned char *p,mr_u64 entered,mr_u64 now) {
 if(!st_record_valid(p))return 1;
 if(entered<st_u64(p+144) || now<entered)return 3;
 return now>=st_u64(p+152) ? 2 : 0;
}
static inline int st_decode(const char *text,unsigned char *out) {
 unsigned i;for(i=0;i<512;++i) {unsigned v=(unsigned char)text[i];if(v>='0' && v<='9')v-='0';else if(v>='a' && v<='f')v=v-'a'+10;else return 1;if(!(i&1))out[i/2]=(unsigned char)(v<<4);else out[i/2]|=(unsigned char)v;}
 return text[512]!=0;
}
static inline void st_encode(const unsigned char *p,char *out) {unsigned i;const char *hex="0123456789abcdef";for(i=0;i<256;++i){out[2*i]=hex[p[i]>>4];out[2*i+1]=hex[p[i]&15];}out[512]=0;}
static inline int st_packet_valid(const unsigned char *p) {
 unsigned k=st_u32(p+256),stage=st_u32(p+260),out=st_u32(p+264),inventory=st_u32(p+268);mr_u64 bits=st_u64(p+272),now=st_u64(p+280);
 if(!st_record_valid(p) || k<1 || k>3 || stage>5 || out>10 || (inventory>9 && inventory!=ST_UNKNOWN) || st_nonzero(p+288,32) || bits&~127UL)return 0;
 if((bits&2 && !(bits&1)) || (bits&4 && !(bits&2)) || (bits&8 && !(bits&4)) || (bits&16 && !(bits&8)) || (bits&32 && !(bits&16)) || (bits&64 && !(bits&16)))return 0;
 if(k==1)return stage==4 && !out && !inventory && bits==127 && now>=st_u64(p+144) && now<st_u64(p+152);
 if(k==2)return !stage && !out && inventory==ST_UNKNOWN && !bits;
 if(!stage || bits&~(mr_u64)st_stage_masks[stage] || (bits&st_stage_required[stage])!=st_stage_required[stage])return 0;
 if(stage==1 && inventory!=ST_UNKNOWN)return 0;
 if(stage==2 && inventory>9)return 0;
 if(stage>=3 && inventory)return 0;
 if((inventory==0)!=(!!(bits&16)))return 0;
 if(inventory==8 && (!(bits&4) || bits&8))return 0;
 if(!out && (stage!=5 || inventory || bits!=127))return 0;
 return now || out==3;
}
static inline int st_message(unsigned char *p,const unsigned char *record,unsigned kind,unsigned stage,unsigned outcome,unsigned inventory,mr_u64 effects) {
 mr_u64 now;if(mr_monotonic_ns(&now))return 3;
 memcpy(p,record,ST_RECORD);memset(p+ST_RECORD,0,64);st_put32(p+256,kind);st_put32(p+260,stage);st_put32(p+264,outcome);st_put32(p+268,inventory);st_put64(p+272,effects);st_put64(p+280,now);return 0;
}
static inline int st_wait(int fd,short events,mr_u64 *last,mr_u64 end,unsigned *calls) {
 struct st_poll poll={fd,events,0};struct st_time timeout;mr_u64 left;int status=st_clock(last,end);long n;
 if(status)return status;
 if(*calls>=32)return 4;
 left=end-*last;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);++*calls;
 n=st_raw(271,(long)&poll,1,(long)&timeout,0,0,0);return n>=0 || n==-4 ? 0 : 4;
}
static inline int st_send(int fd,const unsigned char *p,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 struct st_iov iov={(void *)p,ST_PACKET};struct st_msg msg;union {mr_u64 align;unsigned char bytes[32];} ancillary;
 unsigned calls=0;long n;int status;*sent=0;if(count>4)return 1;
 memset(&msg,0,sizeof msg);msg.iov=&iov;msg.iov_count=1;
 if(count) {struct st_cmsg h={16+count*4,1,1};memset(&ancillary,0,sizeof ancillary);memcpy(ancillary.bytes,&h,16);memcpy(ancillary.bytes+16,fds,count*4);msg.control=ancillary.bytes;msg.control_size=(h.length+7)&~7UL;}
 while(calls<32) {
  status=st_clock(last,end);if(status)return status;++calls;n=st_raw(46,fd,(long)&msg,64|16384,0,0,0);
  if(n==-4)continue;
  if(n==-11) {status=st_wait(fd,4,last,end,&calls);if(status)return status;continue;}
  if(n!=ST_PACKET)return 4; /* A positive short result is defensive/fault-only. */
  *sent=1;return st_clock(last,end);
 }
 return 4;
}
static inline int st_receive(int fd,unsigned char *out,int *fds,unsigned *count,mr_u64 *last,mr_u64 end,int wait) {
 unsigned char data[321];union {mr_u64 align;unsigned char bytes[80];} ancillary;
 struct st_iov iov={data,sizeof data};struct st_msg msg;unsigned calls=0;long n;int status,bad=0;mr_size off;*count=0;
 while(calls<32) {
  status=st_clock(last,end);if(status)return status;
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  ++calls;n=st_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);
  if(n==-4)continue;
  if(n==-11) {if(!wait)return ST_EMPTY;status=st_wait(fd,1,last,end,&calls);if(status)return status;continue;}
  if(n<0)return 4;
  if(msg.control_size>sizeof ancillary || (msg.control_size && msg.control_size<16))return 10;
  off=0;
  while(off+16<=msg.control_size) {
   struct st_cmsg h;mr_size i;memcpy(&h,ancillary.bytes+off,16);
   if(h.length<16 || h.length>msg.control_size-off) {bad=10;break;}
   if(h.level==1 && h.type==1) {
    if((h.length-16)%4)bad=10;
    for(i=16;i+4<=h.length;i+=4) {int got;memcpy(&got,ancillary.bytes+off+i,4);if(*count>=16) {bad=10;break;}fds[(*count)++]=got;}
   } else bad=1;
   off+=(h.length+7)&~7UL;
  }
  if(off<msg.control_size && !bad)bad=10;
  if(n!=ST_PACKET || msg.flags&~(0x40000000|128))bad=bad ? bad : (n==0 ? ST_EOF : 1);
  if(!bad && !st_packet_valid(data))bad=1;
  if(!bad && *count!=0)bad=5;
  if(!bad)bad=st_clock(last,end);
  if(bad) {if(!st_dispose(fds,*count))bad=7;*count=0;return bad;}
  memcpy(out,data,ST_PACKET);return 0;
 }
 return 4;
}
static inline int st_type(int fd,unsigned type) {
 union {mr_u64 align;unsigned char bytes[144];} st;memset(&st,0,sizeof st);
 return !st_raw(5,fd,(long)&st,0,0,0,0) && (st_u32(st.bytes+24)&0xf000)==type;
}
static inline int st_image(int fd) {long seals=st_raw(72,fd,1034,0,0,0,0);return st_type(fd,0x8000) && seals>=0 && (seals&47)==47;}
static inline int st_channel(int fd) {
 int domain=0,type=0;unsigned size=4;long flags=st_raw(72,fd,3,0,0,0,0);
 if(flags<0 || !(flags&0x800) || st_raw(55,fd,1,39,(long)&domain,(long)&size,0) || size!=4 || domain!=1)return 0;
 size=4;return !st_raw(55,fd,1,3,(long)&type,(long)&size,0) && size==4 && type==5;
}
static inline int st_inventory_outcome(int status) {return status==MR_FD_TIMEOUT ? 2 : status==MR_FD_CLOCK ? 3 : status==MR_FD_CLOSE ? 7 : 5;}
#endif
