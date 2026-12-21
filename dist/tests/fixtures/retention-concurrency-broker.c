/* Fixed three-record/two-child-slot native experiment; no production grants. */
#include "retention-concurrency-profile.h"
#include "retention-startup-body.h"
#define JI_JOB_BODY 1
#include "retention-job-body.h"
volatile struct ci_broker_observation concurrency_broker_observation;
struct ci_record {unsigned char envelope[384];struct lt_launch_state launch;int used,slot,terminal;};
static struct ci_record records[3];
static int slots[2]={-1,-1};
static void ci_sync(unsigned i) {
 volatile struct ci_broker_record *o=&concurrency_broker_observation.jobs[i];struct ci_record *r=records+i;
 o->sequence=i+1;o->slot=(unsigned)(r->slot+1);if(r->launch.child>0)o->child=(unsigned)r->launch.child;o->outcome=(unsigned)r->launch.outcome;o->effects=r->launch.bits;
}
static void ci_cleanup(mr_u64 horizon) {
 unsigned i;for(i=0;i<3;++i)if(records[i].used && records[i].launch.child>0) {
  int status=0,pid=records[i].launch.child;
  if(collect(pid,horizon,&status)) {records[i].launch.child=-1;records[i].launch.bits|=64;concurrency_broker_observation.jobs[i].collected=1;concurrency_broker_observation.jobs[i].wait_status=(unsigned)status;}
  else {records[i].launch.outcome=10;concurrency_broker_observation.poison=1;}
  ci_sync(i);
 }
}
static int ci_run(const unsigned char *context,mr_u64 last) {
 volatile struct ci_broker_observation *o=&concurrency_broker_observation;unsigned char packet[448],reply[448];int fds[16],status=0;unsigned count=0,family=0,next=1,i;mr_u64 minimum=st_ready_time,horizon=st_u64(context+160);
 o->version=1;
 for(;;) {
  unsigned k;int sent=0;status=ji_receive(3,packet,fds,&count,&family,&last,horizon,1,6);if(status)break;
  if(family==320) {
   if(memcmp(packet,context,256) || st_u32(packet+256)!=2 || o->poison) {status=8;break;}
   for(i=0;i<3;++i)if(records[i].used && !records[i].terminal)break;
   if(i!=3) {status=8;break;}
   startup_broker_observation.stop_received=1;startup_broker_observation.stage=5;o->stopped=1;
   status=ji_receive(3,packet,fds,&count,&family,&last,horizon,0,6);
   if(status==LT_EMPTY)status=0;else {lt_dispose(fds,count);if(!status)status=8;}
   break;
  }
  k=lt_u32(packet+384);
  if(k==1) {
   struct ci_record *r;mr_u64 start=lt_u64(packet+112),end=lt_end(packet);int slot=-1;
   if(o->poison || next>3 || lt_u64(packet+120)!=next || memcmp(packet+16,context+16,32) || memcmp(packet+80,context+112,32)) {status=8;break;}
   for(i=0;i<next-1;++i)if(!memcmp(packet+48,records[i].envelope+48,32))break;
   if(i!=next-1) {status=8;break;}
   r=records+next-1;r->used=1;r->slot=-1;r->launch.child=-1;r->launch.pair[0]=r->launch.pair[1]=r->launch.handle=-1;memcpy(r->envelope,packet,384);++o->consumed;++next;
   if(mr_monotonic_ns(&last))r->launch.outcome=3;else r->launch.outcome=lt_envelope(packet,last);
   if(!r->launch.outcome && (start<minimum || start>last || lt_u64(packet+368)>horizon || end>horizon))r->launch.outcome=1;
   minimum=start;
   if(!r->launch.outcome) {
    struct mr_fd_result inventory;int expected[2]={3,4};
    for(i=0;i<2;++i)if(slots[i]<0) {slot=(int)i;break;}
    if(slot<0)r->launch.outcome=6;
    else {
     r->slot=slot;slots[slot]=(int)(next-2);++o->live;if(o->live>o->peak_live)o->peak_live=o->live;
     status=mr_broker_check_fds(expected,2,start,end,&inventory);
     if(status) {r->launch.outcome=status==MR_FD_TIMEOUT ? 2 : status==MR_FD_CLOCK ? 3 : status==MR_FD_CLOSE ? 7 : 5;r->launch.poison=1;}
     else r->launch.outcome=lt_launch_job(3,4,r->envelope,&last,&r->launch);
     if(r->launch.child>0)++o->forks;
    }
   }
   if(r->launch.outcome && lt_refuse_job(3,r->envelope,&last,horizon,&r->launch))r->launch.poison=1;
   ci_sync(next-2);
   if(r->launch.poison) {status=r->launch.outcome ? r->launch.outcome : 10;o->poison=1;break;}
   continue;
  }
  if(k==8) {
   struct ci_record *r;int pid,reaped,wait_status=0,term;
   for(i=0;i<3;++i)if(records[i].used && !memcmp(packet,records[i].envelope,384))break;
   if(i==3 || records[i].terminal) {status=8;break;}
   r=records+i;pid=r->launch.child;reaped=collect(pid,horizon,&wait_status);term=r->launch.outcome;
   if(reaped && pid>0) {r->launch.bits|=64;r->launch.child=-1;o->jobs[i].collected=1;o->jobs[i].wait_status=(unsigned)wait_status;}
   if(!reaped) {term=10;o->poison=1;ci_cleanup(horizon);}
   else if(!term && wait_status)term=wait_status==124*256 ? 2 : 9;
   if(!term)term=lt_clock(&last,lt_end(r->envelope));
   r->launch.outcome=term;status=lt_message(reply,r->envelope,9,(unsigned)term,pid>0 ? pid : 0,reaped && pid>0 ? (unsigned)wait_status : 0,r->launch.bits);
   if(!status)status=lt_send(3,reply,0,0,&last,horizon,&sent);
   if(sent)o->jobs[i].terminal_sent=1;
   ci_sync(i);
   if(status || !reaped) {o->poison=1;if(!status)status=10;break;}
   r->terminal=1;
   if(r->slot>=0) {slots[r->slot]=-1;--o->live;}
   continue;
  }
  status=8;break;
 }
 if(status) {o->poison=1;ci_cleanup(horizon);}o->finished=1;
 return status==LT_EOF ? 4 : status;
}
int startup_entry(const mr_u64 *stack) {
 unsigned char context[256];mr_u64 last=0;int status,reportable=0;
 if(!ji_sigchld_default())return 65;
 status=st_broker_begin(stack,context,&last,&reportable);if(status) {if(!reportable)return status;return st_broker_report(context,&last);}
 status=ci_run(context,last);if(status)startup_broker_observation.outcome=(unsigned)(status<=10 ? status : 10);
 return st_broker_report(context,&last);
}
