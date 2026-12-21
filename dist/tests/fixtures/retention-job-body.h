#ifndef MERCURY_TEST_JOB_BODY_H
#define MERCURY_TEST_JOB_BODY_H
#include "retention-job-launch.h"
#ifndef CI_JOB_BODY
static int lt_broker_run(int ctl,int image,const unsigned char *generation,const unsigned char *digest,mr_u64 watchdog,mr_u64 last
#ifdef JI_JOB_BODY
 ,const unsigned char *startup_context,mr_u64 minimum
#endif
) {
 unsigned char packet[LT_PACKET],saved[LT_ENV],reply[LT_PACKET];int fds[16],status=0,active=0,sent=0;unsigned count=0;mr_u64 next=1,end=0;
 struct lt_launch_state launch={.child=-1,.pair={-1,-1},.handle=-1};
 for(;;) {
  int received;unsigned kind;
#ifdef JI_JOB_BODY
  unsigned family=0;received=ji_receive(ctl,packet,fds,&count,&family,&last,watchdog,1,active ? JI_BROKER_ACTIVE : JI_BROKER_IDLE);
  if(!received && family==320) {
   if(active || memcmp(packet,startup_context,256) || st_u32(packet+256)!=2) {launch.outcome=8;break;}
   startup_broker_observation.stop_received=1;startup_broker_observation.stage=5;
   received=ji_receive(ctl,packet,fds,&count,&family,&last,watchdog,0,JI_BROKER_IDLE);
   if(received!=LT_EMPTY) {lt_dispose(fds,count);launch.outcome=received ? received : 8;}
   break;
  }
#else
  received=lt_receive(ctl,packet,fds,&count,&last,watchdog,1);
#endif
  if(received) {
#ifdef JI_JOB_BODY
   launch.outcome=received==LT_EOF ? 4 : received;
#else
   if(received!=LT_EOF)launch.outcome=received;
#endif
   break;}
  kind=lt_u32(packet+384);
  if(kind==8 && active && !memcmp(packet,saved,LT_ENV)) {
   int reaped=collect(launch.child,watchdog,&status);int term=launch.outcome;
   if(reaped && launch.child>0)launch.bits|=64;
   if(!reaped)term=10;
   else if(!term && status)term=(status==124*256 ? 2 : 9);
   if(!term && lt_clock(&last,end))term=2;
   if(lt_message(reply,saved,9,(unsigned)term,launch.child>0 ? launch.child : 0,reaped && launch.child>0 ? (unsigned)status : 0,launch.bits) || lt_send(ctl,reply,0,0,&last,watchdog,&sent))launch.poison=1;
   if(reaped)launch.child=-1;
   /* An unresolved terminal leaves the old slot occupied. No further receive,
    * sequence consumption or spawn is permitted; cleanup then process exit. */
   if(!reaped || launch.poison) {if(launch.child>0)collect(launch.child,watchdog,&status);return term==10 ? 100 : 0;}
#ifdef JI_JOB_BODY
   minimum=lt_u64(reply+400);
#endif
   active=0;launch.outcome=0;launch.bits=0;continue;
  }
  if(kind!=1 || active || launch.poison || !next || lt_u64(packet+120)!=next || memcmp(packet+16,generation,32) || memcmp(packet+80,digest,32)) {
   if(active) {launch.outcome=8;launch.poison=1;if(!lt_message(reply,saved,10,8,0,0,launch.bits&63))lt_send(ctl,reply,0,0,&last,watchdog,&sent);continue;}
   launch.outcome=8;break;
  }
  memcpy(saved,packet,LT_ENV);active=1;++next;launch.bits=0;launch.oc=launch.cc=0;launch.pair[0]=launch.pair[1]=-1;end=lt_end(saved);
  if(mr_monotonic_ns(&last))launch.outcome=3;else launch.outcome=lt_envelope(saved,last);
#ifdef JI_JOB_BODY
  if(!launch.outcome && (lt_u64(saved+112)<minimum || lt_u64(saved+368)>watchdog || end>watchdog))launch.outcome=1;
#endif
  if(launch.outcome)goto refused;
  launch.outcome=lt_launch_job(ctl,image,saved,&last,&launch);
  if(launch.outcome)goto refused;
  continue;
refused:
  lt_refuse_job(ctl,saved,&last,watchdog,&launch);
 }
#ifdef JI_JOB_BODY
 if(!lt_close(&launch.handle))launch.outcome=7;
#endif
 if(launch.child>0 && !collect(launch.child,watchdog,&status))return 100;
 return launch.outcome ? 90+launch.outcome : 0;
}
#endif
#endif
