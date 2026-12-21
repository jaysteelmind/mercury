#ifndef MERCURY_TEST_EXECUTOR_PROFILE_H
#define MERCURY_TEST_EXECUTOR_PROFILE_H
/* Disconnected protocol. Stable disjoint parser input/context/output buffers.
 * Public context equality is not an issuer, live-construction or custody proof. */
#include "retention-controller-profile.h"
#include "retention-preparation-commit.h"
#define XE_ORDINAL_MAX 9007199254740991UL
#define XE_PROBE_CALLS 1024U
#define XE_COLLECT_CALLS 1024U
static inline int xq_validate(const unsigned char *p,mr_size n,const unsigned char *expected,mr_u64 now,mr_u64 dev,mr_u64 ino) {
 unsigned i;mr_u64 start,horizon,end,ordinal;
 if(!p || n!=512 || memcmp(p,"MRXQ0001",8) || lt_u32(p+8)!=512 || lt_u32(p+12)!=1 || lt_u32(p+16)!=1 || lt_u32(p+20))return 8;
 ordinal=lt_u64(p+24);if(!ordinal || ordinal>XE_ORDINAL_MAX)return 8;
 for(i=32;i<384;i+=32)if(!lt_nonzero(p+i,32))return 8;
 if(!lt_nonzero(p+432,32) || !lt_nonzero(p+464,32) || lt_nonzero(p+496,16))return 8;
 if(!dev || !ino || lt_u64(p+384)!=dev || lt_u64(p+392)!=ino || lt_u64(p+424)!=512)return 8;
 start=lt_u64(p+400);horizon=lt_u64(p+408);end=lt_u64(p+416);
 if(!start || start>~0UL-10*MR_CLIENT_NS || horizon<=start || horizon>start+10*MR_CLIENT_NS || end!=(horizon<start+MR_CLIENT_NS ? horizon : start+MR_CLIENT_NS))return 8;
 if(now<start)return 3;
 if(now>=end)return 2;
 return expected && memcmp(p,expected,512) ? 8 : 0;
}
static inline int xr_validate(const unsigned char *p,mr_size n,const unsigned char *q,mr_u64 now) {
 unsigned status,bits,error;mr_u64 end,at,written,fs;
 if(!p || !q || n!=128 || memcmp(p,"MRXR0001",8) || lt_u32(p+8)!=128 || lt_u32(p+12)!=1)return 8;
 status=lt_u32(p+16);bits=lt_u32(p+20);fs=lt_u64(p+24);end=lt_u64(p+96);at=lt_u64(p+104);written=lt_u64(p+112);error=lt_u32(p+120);
 if(status>10 || bits&~127U || lt_u32(p+124) || (error && error<0xfffff001U))return 8;
 if(memcmp(p+32,q+128,32) || memcmp(p+64,q+256,32) || end!=lt_u64(q+416))return 8;
 if(written>512 || (written && !(bits&2)) || (bits&2 && !(bits&1)) || (bits&4 && (!(bits&2) || written!=512)) || (bits&8 && !(bits&4)) || (bits&16 && !(bits&8)) || (bits&32 && !(bits&2)) || (bits&64 && !(bits&32)))return 8;
 if(at<lt_u64(q+400) || now<at)return 8;
 if(!status && (bits!=127 || written!=512 || !pc_fs(fs) || error || at>=end || now>=end))return 8;
 return 0;
}
static inline int xe_validate(const unsigned char *p,mr_size n,const unsigned char *expected,unsigned kinds,unsigned *rights) {
 unsigned i,k,status;mr_u64 start,end,horizon,ordinal,bits,wait,at;*rights=0;
 if(!p || n!=512 || memcmp(p,"MRXE0001",8) || lt_u32(p+8)!=512 || lt_u32(p+12)!=1)return 8;
 k=lt_u32(p+16);status=lt_u32(p+20);
 if(k<1 || k>10 || !(kinds&CB_KIND(k)) || status>10 || (status && k!=8 && k!=10) || lt_u64(p+24)!=1)return 8;
 for(i=32;i<256;i+=32)if(!lt_nonzero(p+i,32))return 8;
 if(!lt_nonzero(p+280,32) || !lt_nonzero(p+312,32) || lt_nonzero(p+376,136))return 8;
 if(expected && memcmp(p+24,expected+24,320))return 8;
 start=lt_u64(p+256);end=lt_u64(p+264);horizon=lt_u64(p+272);
 if(!start || start>~0UL-MR_CLIENT_NS || horizon<=start || end!=(horizon<start+MR_CLIENT_NS ? horizon : start+MR_CLIENT_NS))return 8;
 ordinal=lt_u64(p+344);bits=lt_u64(p+352);wait=lt_u64(p+360);at=lt_u64(p+368);
 if(k==8 || k==10) {
  if(bits&~7UL || (at<start && !(status==3 && !at)))return 8;
  if(k==8) {if(ordinal>XE_ORDINAL_MAX || wait || (bits&2 && !(bits&1)) || (!status && bits!=3))return 8;}
  else if(ordinal || wait>0xffffffffUL || (bits&6 && !(bits&1)) || (!(bits&2) && wait) || (!status && (bits!=3 || wait)))return 8;
 } else if(ordinal || bits || wait || at)return 8;
 *rights=k==2 ? 1 : 0;return 0;
}
static inline int xj_validate(const unsigned char *p,mr_size n,const unsigned char *expected,unsigned kinds,unsigned *rights,mr_u64 now) {
 static const unsigned projection[9][2]={{32,32},{64,64},{96,96},{160,128},{192,160},{224,432},{256,256},{288,352},{320,464}};
 unsigned i,k,status;mr_u64 start,end,horizon,bits,ordinal;const unsigned char *q=p+512;*rights=0;
 if(!p || n!=1024 || memcmp(p,"MRXJ0001",8) || lt_u32(p+8)!=1024 || lt_u32(p+12)!=1)return 8;
 k=lt_u32(p+16);status=lt_u32(p+20);ordinal=lt_u64(p+24);
 if(k<1 || k>4 || !(kinds&CB_KIND(k)) || status>10 || (status && k!=4) || !ordinal || ordinal>XE_ORDINAL_MAX)return 8;
 for(i=32;i<352;i+=32)if(!lt_nonzero(p+i,32))return 8;
 if(expected && memcmp(p+24,expected+24,352))return 8;
 start=lt_u64(p+352);horizon=lt_u64(p+360);end=lt_u64(p+368);bits=lt_u64(p+376);
 if(!start || start>~0UL-10*MR_CLIENT_NS || horizon<=start || horizon>start+10*MR_CLIENT_NS || end!=(horizon<start+MR_CLIENT_NS ? horizon : start+MR_CLIENT_NS))return 8;
 if((k!=4 && lt_nonzero(p+384,128)) || (k!=1 && lt_nonzero(q,512)))return 8;
 if(k==1) {
  int bad=xq_validate(q,512,0,now,lt_u64(q+384),lt_u64(q+392));if(bits || bad)return bad ? bad : 8;
  if(lt_u64(q+24)!=ordinal || memcmp(p+352,q+400,24))return 8;
  for(i=0;i<9;++i)if(memcmp(p+projection[i][0],q+projection[i][1],32))return 8;
 } else if(k==2) {if(bits!=3)return 8;}
 else if(k==3) {if(bits)return 8;}
 else {
  if(!expected || bits&~63UL || (bits&2 && !(bits&1)) || (bits&4 && !(bits&1)) || (bits&8 && !(bits&4)) || (bits&16 && !(bits&2)) || (bits&32 && (bits!=63 || status)) || (!status && bits!=63))return 8;
  if(status!=lt_u32(p+400) || xr_validate(p+384,128,expected+512,now))return 8;
 }
 *rights=k==1 ? 1 : 0;return 0;
}
static inline void xe_context(unsigned char *p,const unsigned char *startup,mr_u64 start,mr_u64 end) {
 cb_context(p,startup,start,end);memcpy(p,"MRXE0001",8);memset(p+224,'X',32);memset(p+312,'S',32);
 lt_put64(p+264,end<st_add(start,MR_CLIENT_NS) ? end : st_add(start,MR_CLIENT_NS));lt_put64(p+272,end);
}
static inline int xe_message(unsigned char *p,const unsigned char *context,unsigned kind,unsigned status,mr_u64 ordinal,mr_u64 bits,mr_u64 wait,mr_u64 at) {
 unsigned rights;memcpy(p,context,512);lt_put32(p+16,kind);lt_put32(p+20,status);lt_put64(p+344,ordinal);lt_put64(p+352,bits);lt_put64(p+360,wait);lt_put64(p+368,at);
 return xe_validate(p,512,context,CB_KIND(kind),&rights);
}
static inline void xj_message(unsigned char *p,const unsigned char *context,unsigned kind,unsigned status,mr_u64 bits,const unsigned char *result) {
 memcpy(p,context,384);lt_put32(p+16,kind);lt_put32(p+20,status);lt_put64(p+376,bits);memset(p+384,0,640);
 if(kind==1)memcpy(p+512,context+512,512);
 if(kind==4 && result)memcpy(p+384,result,128);
}
/* Deterministic fixture issuer: supplied context, ordinal and time remain
 * external assumptions. This function is deliberately not production issuance. */
static inline void xq_fixture(unsigned char *p,const unsigned char *service,mr_u64 ordinal,mr_u64 dev,mr_u64 ino,mr_u64 start,mr_u64 horizon) {
 memset(p,0,512);memcpy(p,"MRXQ0001",8);lt_put32(p+8,512);lt_put32(p+12,1);lt_put32(p+16,1);lt_put64(p+24,ordinal);
 memcpy(p+32,service+32,96);memset(p+128,'G',32);lt_put64(p+128,ordinal);memset(p+160,'H',32);lt_put64(p+160,1);
 memcpy(p+192,service+160,64);memset(p+256,'Q',32);lt_put64(p+256,ordinal);memset(p+288,'W',32);memset(p+320,'P',32);memset(p+352,'D',32);
 lt_put64(p+384,dev);lt_put64(p+392,ino);lt_put64(p+400,start);lt_put64(p+408,horizon);lt_put64(p+416,horizon<st_add(start,MR_CLIENT_NS) ? horizon : st_add(start,MR_CLIENT_NS));lt_put64(p+424,512);
 memset(p+432,'V',32);lt_put64(p+432,ordinal);memset(p+464,'T',32);lt_put64(p+464,ordinal);
}
static inline void xj_fixture(unsigned char *p,const unsigned char *service,const unsigned char *q) {
 static const unsigned projection[9][2]={{32,32},{64,64},{96,96},{160,128},{192,160},{224,432},{256,256},{288,352},{320,464}};unsigned i;
 memset(p,0,1024);memcpy(p,"MRXJ0001",8);lt_put32(p+8,1024);lt_put32(p+12,1);lt_put32(p+16,1);lt_put64(p+24,lt_u64(q+24));
 for(i=0;i<9;++i)memcpy(p+projection[i][0],q+projection[i][1],32);
 memcpy(p+128,service+224,32);memcpy(p+352,q+400,24);memcpy(p+512,q,512);
}
struct xe_owner_job_observation {mr_u64 consumed,attach_sent,local_closed,attached,proceed_sent,result_received,status,committed,guarded,start,end,ordinal,slot_fd,root,lifetime,phase;};
struct xe_owner_observation {mr_u64 phase,consumed,completed,failed,boot_fd,slot_fd,spawn_sent,offered,closed,scrubbed,armed,ready,stop_sent,report_received,report_status,report_bits,collect_sent,terminal_received,terminal_status,wait_status,terminal_bits,finished,active,call_count,root_guard_calls,last_root,reserved[6];struct xe_owner_job_observation jobs[3];};
_Static_assert(sizeof(struct xe_owner_observation)==640,"executor owner observation ABI");
struct xe_job_observation {mr_u64 ordinal,status,local,storage,filesystem,written,create_calls,write_calls,file_sync_calls,dir_sync_calls,claim_close_attempt,claim_closed,slot_close_attempt,slot_closed,scan_status,input_valid,proceeded,committed,completion,raw_error,start,end,recv_calls,send_calls;};
struct xe_child_observation {mr_u64 phase,armed,ready,stopped,status,boot_fd,slot_fd,claim_fd,start,startup_end,service_end,last,ordinal,accepted,completed,scan_count,report_sent,result_sent,recv_calls,send_calls,close_calls,clock_reads,first_create_at,final_commit_at,reserved[8];struct xe_job_observation jobs[3];};
_Static_assert(sizeof(struct xe_child_observation)==832,"executor observation ABI");
/* Bounded ancillary parser. Every identifiable right is returned once for disposal;
 * truncation or unparseable metadata is unresolved, never a complete-close claim. */
static inline int xe_ancillary(const unsigned char *p,mr_u64 bytes,int *fds,unsigned *count) {
 mr_u64 at=0;int bad=0;*count=0;if(bytes>80)return 10;
 while(at+16<=bytes) {
  mr_u64 size=lt_u64(p+at),i;if(size<16 || size>bytes-at)return 10;
  if(lt_u32(p+at+8)!=1 || lt_u32(p+at+12)!=1 || (size-16)%4)return 10;
  for(i=at+16;i<at+size;i+=4) {unsigned v=lt_u32(p+i);if(v>0x7fffffffU || *count>=16)bad=10;else fds[(*count)++]=(int)v;}
  at+=(size+7)&~7UL;
 }
 return at<bytes ? 10 : bad;
}
static inline int xe_raw_once(int fd,unsigned char *p,unsigned capacity,unsigned *bytes,int *fds,unsigned *count,mr_u64 *last,mr_u64 end) {
 unsigned char data[1025];union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov={data,capacity+1};struct lt_msg msg;int status;long n;
 *count=0;*bytes=0;if(capacity!=512 && capacity!=1024)return 8;
 status=lt_clock(last,end);if(status)return status;
 memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=80;
 n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n<0)return 4;
 status=xe_ancillary(ancillary.bytes,msg.control_size,fds,count);
 if(msg.flags&8)status=10;
 if(!status && (n<=0 || n>(long)capacity || msg.flags&~(0x40000000U|128U)))status=8;
 if(!status)status=lt_clock(last,end);
 if(status) {if(!lt_dispose(fds,*count))status=7;*count=0;return status;}
 *bytes=(unsigned)n;memcpy(p,data,(mr_size)n);return 0;
}
static inline int xe_send_once(int fd,const unsigned char *p,unsigned bytes,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 struct lt_iov iov={(void *)p,bytes};struct lt_msg msg;union {mr_u64 align;unsigned char bytes[24];} ancillary;int status;long n;*sent=0;
 if(count>1 || (bytes!=512 && bytes!=1024))return 8;
 status=lt_clock(last,end);if(status)return status;
 memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;
 if(count) {struct lt_cmsg h={20,1,1};memcpy(ancillary.bytes,&h,16);memcpy(ancillary.bytes+16,fds,4);msg.control=ancillary.bytes;msg.control_size=24;}
 n=lt_raw(46,fd,(long)&msg,64|16384,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n!=(long)bytes)return 4;
 *sent=1;return lt_clock(last,end);
}
static inline int xe_send(int fd,const unsigned char *p,unsigned bytes,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 unsigned calls=0;int status;*sent=0;
 while(calls<32) {++calls;status=xe_send_once(fd,p,bytes,fds,count,last,end,sent);if(status==JI_AGAIN)continue;
 if(status==LT_EMPTY) {status=lt_wait(fd,4,last,end,&calls);if(status)return status;continue;}return status;}
 return 4;
}
static inline int xe_receive(int fd,unsigned char *p,const unsigned char *expected,unsigned mask,int *fds,unsigned *count,mr_u64 *last,mr_u64 end) {
 unsigned calls=0,bytes=0,wanted=0;int status;
 while(calls<32) {++calls;status=xe_raw_once(fd,p,512,&bytes,fds,count,last,end);if(status==JI_AGAIN)continue;
 if(status==LT_EMPTY) {status=lt_wait(fd,1,last,end,&calls);if(status)return status;continue;}
 if(status)return status;
 status=xe_validate(p,bytes,expected,mask,&wanted);if(!status && wanted!=*count)status=5;
 if(status) {if(!lt_dispose(fds,*count))status=7;*count=0;}return status;}
 return 4;
}
#endif
