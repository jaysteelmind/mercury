#ifndef MERCURY_TEST_INTEGRATION_PROFILE_H
#define MERCURY_TEST_INTEGRATION_PROFILE_H
/* Joined fixture only. Public context/shape/observations are never authority. */
#include "retention-startup-profile.h"
#include "retention-launch-profile.h"
enum {JI_BROKER_IDLE=1,JI_BROKER_ACTIVE,JI_OWNER_RECEIPTS,JI_OWNER_CLEANUP,JI_OWNER_STOP};
struct ji_job_observation {
 mr_u64 start,end,sequence,phase,action,cleanup,resources_attempted,resources_ready,offered,handle_received,closed,scrubbed,attached,registered,proceeded,request_bytes,request_eof,reply_bytes,reply_eof,exit_observed,terminal,terminal_outcome,wait_status,child_pid,handle_close_attempted,handle_closed,final_now,close_attempts,closed_fds,input_fd,server_fd,lifetime_fd;
};
struct ji_observation {mr_u64 version,phase,jobs_started,overall,cleanup,directory_acquired,sigchld_ok,finished;struct ji_job_observation jobs[2];};
_Static_assert(sizeof(struct ji_job_observation)==256 && sizeof(struct ji_observation)==576,"joined observation ABI");
static inline int ji_sigchld_default(void) {
 struct {mr_u64 handler,flags,restorer,mask;} old;
 memset(&old,0,sizeof old);
 return !lt_raw(13,17,0,(long)&old,8,0,0) && !old.handler && !(old.flags&2);
}
static inline int ji_pidfd_shape(int fd) {
 union {mr_u64 align;unsigned char bytes[120];} fs;
 memset(&fs,0,sizeof fs);
 return !lt_raw(138,fd,(long)&fs,0,0,0,0) && lt_u64(fs.bytes)==0x50494446UL && !lt_raw(424,fd,0,0,0,0,0);
}
static inline int ji_handle_packet(const unsigned char *p) {
 mr_u64 now=lt_u64(p+400);
 return lt_envelope(p,lt_u64(p+112))!=1 && lt_u32(p+384)==11 && !lt_u32(p+388) && lt_u32(p+392)>0 && lt_u32(p+392)<=2147483647U && !lt_u32(p+396) && lt_u64(p+408)==31 && now>=lt_u64(p+112) && now<lt_end(p) && !lt_nonzero(p+416,32);
}
static inline int ji_ancillary(const unsigned char *data,mr_size size,int *fds,unsigned *count) {
 mr_size off=0;int bad=0;*count=0;
 if(size>80 || (size && size<16))return 10;
 while(off+16<=size) {
  struct lt_cmsg h;mr_size i;memcpy(&h,data+off,16);
  if(h.length<16 || h.length>size-off) {bad=10;break;}
  if(h.level==1 && h.type==1) {
   if((h.length-16)%4)bad=10;
   for(i=16;i+4<=h.length;i+=4) {int fd;memcpy(&fd,data+off+i,4);if(*count>=16) {bad=10;break;}fds[(*count)++]=fd;}
  } else if(!bad)bad=1;
  off+=(h.length+7)&~7UL;
 }
 if(off<size && !bad)bad=10;
 return bad;
}
/* Pure family/phase classification; current-job equality/order remain callers' gates. */
static inline int ji_packet_check(const unsigned char *data,mr_size n,unsigned phase,unsigned *family,unsigned *wanted) {
 unsigned k=0;int bad=0;*family=0;*wanted=0;
#ifdef CI_JOB_BODY
 if(phase==6 || phase==7) {
  if(n==320 && !memcmp(data,"MRSB0001",8)) {*family=320;return phase==6 && st_packet_valid(data) && st_u32(data+256)==2 ? 0 : 1;}
  if(n!=448 || memcmp(data,"MRTL0001",8))return n==0 ? LT_EOF : 1;
  *family=448;k=lt_u32(data+384);if(!lt_packet_valid(data))return 1;
  *wanted=lt_rights[k];return (phase==6 ? k==1 || k==8 : k==4 || k==6) ? 0 : 8;
 }
#endif
   if(n==320 && !memcmp(data,"MRSB0001",8)) {
    *family=320;k=st_u32(data+256);
    if(!st_packet_valid(data) || !((phase==JI_BROKER_IDLE && k==2) || (phase==JI_OWNER_STOP && k==3)))bad=1;
   } else if(n==448 && !memcmp(data,"MRTL0001",8)) {
    *family=448;k=lt_u32(data+384);
    if(!(k==11 ? ji_handle_packet(data) : lt_packet_valid(data)))bad=1;
    else {
     *wanted=k==11 ? 1 : lt_rights[k];
     if(!((phase==JI_BROKER_IDLE && k==1) || (phase==JI_BROKER_ACTIVE && k==8) || (phase==JI_OWNER_RECEIPTS && (k==2 || k==11 || k==3 || k==10)) || (phase==JI_OWNER_CLEANUP && (k==2 || k==11 || k==3 || k==10 || k==9))))bad=8;
    }
   } else bad=n==0 ? LT_EOF : 1;
 return bad;
}
enum {JI_AGAIN=13,JI_DONE=14};
/* One nonblocking receive. Callers retain their own phase/wait budgets. */
static inline int ji_receive_once(int fd,unsigned char *out,int *fds,unsigned *count,unsigned *family,mr_u64 *last,mr_u64 end,unsigned phase) {
 unsigned char data[449];union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov={data,sizeof data};struct lt_msg msg;
 unsigned wanted=0;long n;int status,bad=0;*count=0;*family=0;
 status=lt_clock(last,end);if(status)return status;
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);
  if(n==-4)return JI_AGAIN;
  if(n==-11)return LT_EMPTY;
  if(n<0)return 4;
  bad=ji_ancillary(ancillary.bytes,msg.control_size,fds,count);
  if(msg.flags&~(0x40000000|128))bad=bad ? bad : 1;
  if(!bad)bad=ji_packet_check(data,(mr_size)n,phase,family,&wanted);
  if(!bad && *count!=wanted)bad=5;
  if(!bad)bad=lt_clock(last,end);
  if(bad) {if(!lt_dispose(fds,*count))bad=7;*count=0;return bad;}
  memcpy(out,data,(mr_size)n);return 0;
}
static inline int ji_receive(int fd,unsigned char *out,int *fds,unsigned *count,unsigned *family,mr_u64 *last,mr_u64 end,int wait,unsigned phase) {
 unsigned calls=0;int status;
 while(calls<32) {
  ++calls;status=ji_receive_once(fd,out,fds,count,family,last,end,phase);
  if(status==JI_AGAIN)continue;
  if(status!=LT_EMPTY || !wait)return status;
  status=lt_wait(fd,1,last,end,&calls);if(status)return status;
 }
 return 4;
}
static inline int ji_send_once(int fd,const unsigned char *p,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 struct lt_iov iov={(void *)p,448};struct lt_msg msg;union {mr_u64 align;unsigned char bytes[32];} ancillary;long n;int status;
 *sent=0;if(count>4)return 1;status=lt_clock(last,end);if(status)return status;
 memset(&msg,0,sizeof msg);msg.iov=&iov;msg.iov_count=1;
 if(count) {struct lt_cmsg h={16+count*4,1,1};memset(&ancillary,0,sizeof ancillary);memcpy(ancillary.bytes,&h,16);memcpy(ancillary.bytes+16,fds,count*4);msg.control=ancillary.bytes;msg.control_size=(h.length+7)&~7UL;}
 n=lt_raw(46,fd,(long)&msg,64|16384,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n!=448)return 4;
 *sent=1;return lt_clock(last,end);
}
struct ji_peer_state {unsigned char data[257],reply[256];unsigned phase,calls;mr_size total,offset;};
static inline int ji_peer_step(int fd,const unsigned char *expected,mr_u64 *last,mr_u64 end,volatile struct ji_job_observation *o,struct ji_peer_state *s) {
 union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov;struct lt_msg msg;unsigned count;int rights[16],status,bad;long n;
 status=lt_clock(last,end);if(status)return status;if(s->phase==3)return JI_DONE;
 if(s->phase==2) {if(lt_raw(48,fd,1,0,0,0,0))return 4;o->reply_eof=1;s->phase=3;status=lt_clock(last,end);return status ? status : JI_DONE;}
 if(s->calls>=32)return 4;
 ++s->calls;
 if(s->phase==0) {
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);iov.base=s->data+s->total;iov.size=sizeof s->data-s->total;msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n<0)return 4;
  bad=ji_ancillary(ancillary.bytes,msg.control_size,rights,&count);if(count || msg.flags&~0x40000000U)bad=bad ? bad : 5;if(!lt_dispose(rights,count))bad=7;if(bad)return bad;
  if(n) {s->total+=(mr_size)n;o->request_bytes=s->total;return s->total>256 ? 1 : 0;}
  o->request_eof=1;
  if(s->total!=256 || memcmp(s->data,expected,256))return 1;
#ifdef JI_PEER_DECISION
  status=JI_PEER_DECISION(expected,last,end,o);if(status)return status;
#else
  if(!o->registered)return 1;
#endif
  status=lt_clock(last,end);if(status)return status;
  memcpy(s->reply,expected,256);memcpy(s->reply,"MRCR0001",8);lt_put32(s->reply+12,0);s->phase=1;s->calls=0;return 0;
 }
 n=lt_raw(44,fd,(long)(s->reply+s->offset),256-s->offset,64|16384,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n<=0)return 4;
 s->offset+=(mr_size)n;o->reply_bytes=s->offset;if(s->offset==256)s->phase=2;return 0;
}
static inline int ji_peer(int fd,const unsigned char *expected,mr_u64 *last,mr_u64 end,volatile struct ji_job_observation *o) {
 struct ji_peer_state s;int status;memset(&s,0,sizeof s);
 for(;;) {
  status=ji_peer_step(fd,expected,last,end,o,&s);if(status==JI_DONE)return 0;if(status==JI_AGAIN || !status)continue;
  if(status!=LT_EMPTY)return status;
  status=lt_wait(fd,s.phase ? 4 : 1,last,end,&s.calls);if(status)return status;
 }
}
#endif
