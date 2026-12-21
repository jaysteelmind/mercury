#ifndef MERCURY_TEST_CONTROLLER_PROFILE_H
#define MERCURY_TEST_CONTROLLER_PROFILE_H
/* Disconnected construction profile. Context and grants remain fixture inputs. */
#include "retention-registration-profile.h"
#define CB_BYTES 512U
#define CB_KIND(k) (1U<<(k))
#define CB_PROBE_CALLS 1024U
#define CB_COLLECT_CALLS 1024U
struct cb_owner_observation {mr_u64 consumed,spawn_sent,offered,closed,scrubbed,attached,local_closed,proceed_sent,result_received,collect_sent,terminal_received,wait_status,terminal_bits,bootstrap_fd,rpc_fd,team_dev,team_ino,start,end,horizon,proceed_at,rpc_margin,outcome,finished,result_bits,result_status,reserved[6];};
struct cb_broker_observation {mr_u64 consumed,fork_attempted,fork_created,pid,owner_closed,child_closed,offer_sent,closed_sent,steady_checked,collect_received,reaped,wait_status,forced,wait_calls,wait_start,wait_last,wait_elapsed,outcome,phase,finished,wait_horizon,probe_calls,collect_calls,budget_exhausted,reserved[8];};
struct cb_child_observation {mr_u64 phase,start,end,horizon,scrubbed,attached,proceeded,request_sent,reply_bytes,reply_eof,ack,closing,ex_attempts,ex_refused,ex_acquired,ex_timely,ex_closed,first_ex_at,acquired_at,final_now,result_sent,outcome,boot_fd,rpc_fd,team_fd,proceed_at,margin,io_calls,request_bytes,reserved[3];};
_Static_assert(sizeof(struct cb_owner_observation)==256 && sizeof(struct cb_broker_observation)==256 && sizeof(struct cb_child_observation)==256,"controller observation ABI");
static inline void cb_context(unsigned char *p,const unsigned char *startup,mr_u64 start,mr_u64 horizon) {
 unsigned i;memset(p,0,512);memcpy(p,"MRCB0001",8);lt_put32(p+8,512);lt_put32(p+12,1);lt_put64(p+24,1);
 for(i=32;i<256;i+=32)memset(p+i,(int)(i/32)+40,32);
 memcpy(p+64,startup+16,32);memcpy(p+96,startup+48,32);memcpy(p+280,startup+80,32);memset(p+312,'C',32);
 lt_put64(p+256,start);lt_put64(p+264,horizon);lt_put64(p+272,horizon<st_add(start,MR_CLIENT_NS) ? horizon : st_add(start,MR_CLIENT_NS));
}
static inline int cb_validate(const unsigned char *p,mr_size bytes,const unsigned char *expected,unsigned kinds,unsigned *rights) {
 unsigned i,k,out;mr_u64 bits,start,end,horizon,when;*rights=0;
 if(bytes!=512 || memcmp(p,"MRCB0001",8) || lt_u32(p+8)!=512 || lt_u32(p+12)!=1)return 8;
 k=lt_u32(p+16);out=lt_u32(p+20);if(k<1 || k>10 || !(kinds&CB_KIND(k)) || out>10 || lt_u64(p+24)!=1)return 8;
 if(out && k!=8 && k!=10)return 8;
 for(i=32;i<256;i+=32)if(!lt_nonzero(p+i,32))return 8;
 if(!lt_nonzero(p+280,32) || !lt_nonzero(p+312,32) || lt_nonzero(p+384,128))return 8;
 if(expected && memcmp(p+24,expected+24,320))return 8;
 start=lt_u64(p+256);horizon=lt_u64(p+264);end=lt_u64(p+272);
 if(!start || horizon<=start || end!=(horizon<st_add(start,MR_CLIENT_NS) ? horizon : st_add(start,MR_CLIENT_NS)))return 8;
 if(k>=5 && k<=8) {
  if(!lt_u64(p+352))return 8;
  if(k!=5 && expected && memcmp(p+344,expected+344,16))return 8;
 } else if(lt_nonzero(p+344,16))return 8;
 bits=lt_u64(p+360);when=lt_u64(p+376);
 if(k==8) {
  if(bits&~63UL || lt_u64(p+368) || when<start || (!out && bits!=63))return 8;
  if((bits&2 && !(bits&1)) || (bits&4 && !(bits&2)) || (bits&8 && !(bits&4)) || (bits&16 && !(bits&8)) || (bits&32 && !(bits&8)))return 8;
 } else if(k==10) {
  if(bits&~7UL || lt_u64(p+368)>0xffffffffUL || when<start || (bits&6 && !(bits&1)) || (!(bits&2) && lt_u64(p+368)) || (!out && (bits!=3 || lt_u64(p+368))))return 8;
 } else if(bits || lt_u64(p+368) || when)return 8;
 *rights=k==2 ? 1 : k==5 ? 2 : 0;return 0;
}
static inline int cb_message(unsigned char *p,const unsigned char *context,unsigned kind,unsigned outcome,mr_u64 bits,mr_u64 wait_status,mr_u64 when) {
 unsigned rights;memcpy(p,context,512);lt_put32(p+16,kind);lt_put32(p+20,outcome);lt_put64(p+360,bits);lt_put64(p+368,wait_status);lt_put64(p+376,when);
 if(kind<5 || kind>8)memset(p+344,0,16);
 return cb_validate(p,512,context,CB_KIND(kind),&rights);
}
static inline int cb_send_once(int fd,const unsigned char *p,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 struct lt_iov iov={(void *)p,512};struct lt_msg msg;union {mr_u64 align;unsigned char bytes[24];} ancillary;int status;long n;*sent=0;
 if(count>2)return 1;
 status=lt_clock(last,end);
 if(status)return status;
 memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;
 if(count) {struct lt_cmsg h={16+4*count,1,1};
 memcpy(ancillary.bytes,&h,16);
 memcpy(ancillary.bytes+16,fds,4*count);
 msg.control=ancillary.bytes;
 msg.control_size=(h.length+7)&~7UL;
 }
 n=lt_raw(46,fd,(long)&msg,64|16384,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n!=512)return 4;*sent=1;return lt_clock(last,end);
}
/* One raw receive supports explicit new-profile dispatch, never old parser widening. */
static inline int cb_raw_once(int fd,unsigned char *p,unsigned *bytes,int *fds,unsigned *count,mr_u64 *last,mr_u64 end) {
 unsigned char data[513];union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov={data,sizeof data};struct lt_msg msg;long n;int status;*count=0;*bytes=0;
 status=lt_clock(last,end);if(status)return status;
 memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
 n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);if(n==-4)return JI_AGAIN;if(n==-11)return LT_EMPTY;if(n<0)return 4;
 status=ji_ancillary(ancillary.bytes,msg.control_size,fds,count);
 if(n<=0 || n>512 || msg.flags&~(0x40000000U|128U))status=status ? status : 8;
 if(!status)status=lt_clock(last,end);
 if(status) {if(!lt_dispose(fds,*count))status=7;
 *count=0;
 return status;
 }
 *bytes=(unsigned)n;memcpy(p,data,(mr_size)n);return 0;
}
static inline int cb_receive(int fd,unsigned char *p,const unsigned char *expected,unsigned mask,int *fds,unsigned *count,mr_u64 *last,mr_u64 end) {
 unsigned calls=0,bytes=0,wanted=0;int status;
 while(calls<32) {
  ++calls;status=cb_raw_once(fd,p,&bytes,fds,count,last,end);
  if(status==JI_AGAIN)continue;
  if(status==LT_EMPTY) {status=lt_wait(fd,1,last,end,&calls);
  if(status)return status;
  continue;
  }
  if(status)return status;
  status=cb_validate(p,bytes,expected,mask,&wanted);if(!status && wanted!=*count)status=5;
  if(status) {if(!lt_dispose(fds,*count))status=7;
  *count=0;
  }
  return status;
 }
 return 4;
}
static inline int cb_send(int fd,const unsigned char *p,const int *fds,unsigned count,mr_u64 *last,mr_u64 end,int *sent) {
 unsigned calls=0;int status;*sent=0;
 while(calls<32) {
  ++calls;status=cb_send_once(fd,p,fds,count,last,end,sent);if(status==JI_AGAIN)continue;
  if(status==LT_EMPTY) {status=lt_wait(fd,4,last,end,&calls);
  if(status)return status;
  continue;
  }return status;
 }
 return 4;
}
static inline int cb_socket(int fd,int type) {
 int value=0;unsigned size=4;long flags=lt_raw(72,fd,3,0,0,0,0),clo=lt_raw(72,fd,1,0,0,0,0);
 if(flags<0 || !(flags&0x800) || clo<0 || !(clo&1))return 0;
 if(lt_raw(55,fd,1,39,(long)&value,(long)&size,0) || value!=1 || size!=4)return 0;
 size=4;return !lt_raw(55,fd,1,3,(long)&value,(long)&size,0) && value==type && size==4;
}
static inline int cb_team(int fd,const unsigned char *context) {
 union {mr_u64 align;unsigned char bytes[144];} st;long flags=lt_raw(72,fd,3,0,0,0,0),clo=lt_raw(72,fd,1,0,0,0,0);
 memset(&st,0,sizeof st);return flags>=0 && (flags&3)==2 && clo>=0 && (clo&1) && !lt_raw(5,fd,(long)&st,0,0,0,0) && (lt_u32(st.bytes+24)&0xf000)==0x8000 && lt_u64(st.bytes)==lt_u64(context+344) && lt_u64(st.bytes+8)==lt_u64(context+352);
}
#endif
