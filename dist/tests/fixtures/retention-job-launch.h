#ifndef MERCURY_TEST_JOB_LAUNCH_H
#define MERCURY_TEST_JOB_LAUNCH_H
#include "retention-launch-profile.h"
static __attribute__((noreturn)) void stub(int ctl,int image,int owner,int child,const unsigned char *envelope) {
 unsigned char packet[LT_PACKET],input[LT_ENV];int fds[16],roles[4],scratch[5],old[5];unsigned count=0,i;mr_u64 last=lt_u64(envelope+112),end=lt_end(envelope);int sent,status;
 if(!lt_close(&ctl) || !lt_close(&owner))lt_exit(125);
 status=lt_message(packet,envelope,4,0,0,0,0);if(!status)status=lt_send(child,packet,0,0,&last,end,&sent);if(status)lt_exit(status==2 ? 124 : 125);
 status=lt_receive(child,packet,fds,&count,&last,end,1);
 if(status)lt_exit(status==2 ? 124 : 125);
 if(lt_u32(packet+384)!=5 || memcmp(packet,envelope,LT_ENV) || count!=4) {lt_dispose(fds,count);lt_exit(125);}
 for(i=0;i<4;++i)roles[i]=fds[i];
 if(lt_roles(roles) || lt_input(roles[0],input) || memcmp(input,envelope,LT_ENV))lt_exit(125);
 status=lt_message(packet,envelope,6,0,0,0,0);if(!status)status=lt_send(child,packet,0,0,&last,end,&sent);if(status)lt_exit(status==2 ? 124 : 125);
 status=lt_receive(child,packet,fds,&count,&last,end,1);if(status)lt_exit(status==2 ? 124 : 125);
 if(lt_u32(packet+384)!=7 || memcmp(packet,envelope,LT_ENV) || count) {lt_dispose(fds,count);lt_exit(125);}
 /* A queued duplicate is refused. Later packets cannot create a second exec. */
 status=lt_receive(child,packet,fds,&count,&last,end,0);
 if(status!=LT_EMPTY) {lt_dispose(fds,count);lt_exit(status==2 ? 124 : 125);}
 if(!lt_close(&child))lt_exit(125);
 old[0]=image;for(i=0;i<4;++i)old[i+1]=roles[i];
 for(i=0;i<5;++i) {
  status=lt_clock(&last,end);if(status)lt_exit(status==2 ? 124 : 125);
  scratch[i]=(int)lt_raw(72,old[i],1030,7,0,0,0);if(scratch[i]<0)lt_exit(125);
 }
 for(i=0;i<5;++i)if(!lt_close(old+i))lt_exit(125);
 for(i=0;i<5;++i) {
  int target=i ? (int)i+2 : 0;status=lt_clock(&last,end);if(status)lt_exit(status==2 ? 124 : 125);
  if(lt_raw(292,scratch[i],target,i ? 0 : 0x80000,0,0,0)!=target || !lt_close(scratch+i))lt_exit(125);
 }
 status=lt_clock(&last,end);if(status)lt_exit(status==2 ? 124 : 125);
 {
  char *args[]={(char *)"native-timing-fixture",0};char *env[]={0};
  lt_raw(322,0,(long)"",(long)args,(long)env,0x1000,0);
 }
 /* Failed exec leaves image0 owned here. Never write diagnostic stdio. */
 lt_exit(126);
}
static int close_local(int *fd,int *closed) {if(*fd>=0 && lt_close(fd))*closed=1;return *closed;}
static int collect(int pid,mr_u64 watchdog,int *status) {
 unsigned i;mr_u64 now;struct lt_time brief={0,1000000};long n;
 if(pid<=0)return 1;
 lt_raw(62,pid,9,0,0,0,0);
 for(i=0;i<32;++i) {
  n=lt_raw(61,pid,(long)status,1,0,0,0);if(n==pid)return 1;if(n<0 && n!=-4)return 0;
  if(mr_monotonic_ns(&now) || now>=watchdog)return 0;
  lt_raw(271,0,0,(long)&brief,0,0,0);
 }
 return 0;
}
struct lt_launch_state {int child,pair[2],handle,outcome,poison,oc,cc;mr_u64 bits;};
static int lt_launch_job(int ctl,int image,const unsigned char *saved,mr_u64 *last,struct lt_launch_state *s) {
 unsigned char reply[LT_PACKET];int original[4]={ctl,image,-1,-1},status,sent=0;mr_u64 start=lt_u64(saved+112),end=lt_end(saved);struct mr_fd_result inventory;
  if(lt_raw(53,1,5|0x80000|0x800,0,(long)s->pair,0,0)) {s->outcome=6;goto failed;}
  s->bits|=1;original[2]=s->pair[0];original[3]=s->pair[1];
  status=mr_broker_check_fds(original,4,start,end,&inventory);
  if(status) {s->outcome=status==MR_FD_TIMEOUT ? 2 : status==MR_FD_CLOCK ? 3 : status==MR_FD_CLOSE ? 7 : 5;if(status==MR_FD_CLOSE)s->poison=1;goto failed;}
  s->bits|=2;s->child=(int)lt_raw(57,0,0,0,0,0,0);
  if(s->child==0)stub(ctl,image,s->pair[0],s->pair[1],saved);
  if(s->child<0) {s->outcome=6;goto failed;}
  s->bits|=4;
#ifdef JI_JOB_BODY
  s->outcome=lt_clock(last,end);if(s->outcome)goto failed;
  s->handle=(int)lt_raw(434,s->child,0,0,0,0,0);if(s->handle<0) {s->outcome=6;goto failed;}
#endif
  if(!close_local(&s->pair[1],&s->cc)) {s->outcome=7;s->poison=1;goto failed;}
  s->outcome=lt_clock(last,end);if(s->outcome)goto failed;
  s->bits|=8;s->outcome=lt_message(reply,saved,2,0,s->child,0,s->bits);
  if(!s->outcome)s->outcome=lt_send(ctl,reply,s->pair,1,last,end,&sent);
  if(sent)s->bits|=16;
  if(s->outcome)goto failed;
#ifdef JI_JOB_BODY
  s->outcome=lt_message(reply,saved,11,0,s->child,0,s->bits);
  if(!s->outcome)s->outcome=lt_send(ctl,reply,&s->handle,1,last,end,&sent);
  if(s->outcome)goto failed;
  {int a=close_local(&s->pair[0],&s->oc),b=lt_close(&s->handle);if(!a || !b) {s->outcome=7;s->poison=1;goto failed;}}
  status=mr_broker_check_fds(original,2,start,end,&inventory);
  if(status) {s->outcome=status==MR_FD_TIMEOUT ? 2 : status==MR_FD_CLOCK ? 3 : status==MR_FD_CLOSE ? 7 : 5;s->poison=1;goto failed;}
#else
  if(!close_local(&s->pair[0],&s->oc)) {s->outcome=7;s->poison=1;goto failed;}
#endif
  s->bits|=32;s->outcome=lt_message(reply,saved,3,0,0,0,s->bits);
  if(!s->outcome)s->outcome=lt_send(ctl,reply,0,0,last,end,&sent);
  if(s->outcome)goto failed;
 return 0;
failed:
 return s->outcome;
}
static int lt_refuse_job(int ctl,const unsigned char *saved,mr_u64 *last,mr_u64 watchdog,struct lt_launch_state *s) {
 unsigned char reply[LT_PACKET];int status,sent=0;
#ifdef JI_JOB_BODY
  if(!lt_close(&s->handle)) {s->outcome=7;s->poison=1;}
#endif
  if(s->pair[0]>=0 || s->pair[1]>=0 || s->bits&1) {
   int a=close_local(&s->pair[0],&s->oc),b=close_local(&s->pair[1],&s->cc);
   if(a && b)s->bits|=32;else {s->outcome=7;s->poison=1;}
  }
  status=lt_message(reply,saved,10,(unsigned)s->outcome,0,0,s->bits&63);
  if(!status)status=lt_send(ctl,reply,0,0,last,watchdog,&sent);
  return status;
}
#endif
