/* Fixed two-job native fixture. Its decisions/identities are test oracles. */
#include "retention-integration-profile.h"
#define ST_OWNER_BODY 1
#include "retention-startup-body.h"
volatile struct ji_observation integration_observation;
volatile mr_u64 integration_registration[2]={1,1};
static int keepers[2]={-1,-1},directory=-1;
#include "retention-owner-job.h"
static int ji_job(unsigned index,int *unresolved) {
 volatile struct ji_job_observation *o=&integration_observation.jobs[index];unsigned char e[384],p[448];int f[8]={-1,-1,-1,-1,-1,-1,-1,-1},got[16],sent=0,status=0,spawned=0;unsigned count=0,family=0,k,i;mr_u64 last,horizon=startup_owner_observation.cleanup_end;
 const char *leaf=index ? "job-2.lock" : "job-1.lock";
 integration_observation.jobs_started=index+1;o->sequence=index+1;o->phase=1;
 if(mr_monotonic_ns(&last)) {o->action=3;return 3;}o->start=last;ji_envelope(e,index,last,horizon);o->end=lt_end(e);
 status=lt_clock(&last,o->end);if(status)goto cleanup;
 status=ji_prepare(directory,leaf,keepers+index,f,e,&last,o);if(status)goto cleanup;o->resources_ready=1;o->phase=2;
 status=lt_message(p,e,1,0,0,0,0);if(!status) {spawned=1;status=lt_send(pair[0],p,0,0,&last,o->end,&sent);}if(status)goto cleanup;
 for(i=0;i<3;++i) {
  status=ji_receive(pair[0],p,got,&count,&family,&last,o->end,1,JI_OWNER_RECEIPTS);if(status)goto cleanup;
  if(family!=448 || memcmp(p,e,384)) {lt_dispose(got,count);status=8;goto cleanup;}
  k=lt_u32(p+384);if(k==10) {status=(int)lt_u32(p+388);goto cleanup;}
  if((i==0 && k!=2) || (i==1 && k!=11) || (i==2 && k!=3)) {lt_dispose(got,count);status=8;goto cleanup;}
  if(i==0) {f[4]=got[0];o->offered=1;o->child_pid=lt_u32(p+392);}
  else if(i==1) {
   f[7]=got[0];o->handle_received=1;
   if(lt_u32(p+392)!=o->child_pid || !ji_pidfd_shape(f[7])) {status=5;goto cleanup;}
  } else o->closed=1;
 }
 status=lt_receive(f[4],p,got,&count,&last,o->end,1);if(status)goto cleanup;
 if(lt_u32(p+384)!=4 || memcmp(p,e,384) || count) {lt_dispose(got,count);status=8;goto cleanup;}o->scrubbed=1;o->phase=3;
 status=lt_message(p,e,5,0,0,0,0);if(!status)status=lt_send(f[4],p,f,4,&last,o->end,&sent);
 if(sent)o->attached=1;
 {int good=1;for(i=0;i<4;++i)if(f[i]>=0) {o->close_attempts|=1UL<<i;if(lt_close(f+i))o->closed_fds|=1UL<<i;else good=0;}if(!good)status=7;}
 if(status)goto cleanup;
 status=lt_receive(f[4],p,got,&count,&last,o->end,1);if(status)goto cleanup;
 if(lt_u32(p+384)!=6 || memcmp(p,e,384) || count) {lt_dispose(got,count);status=8;goto cleanup;}
 if(!integration_registration[index]) {status=8;goto cleanup;}o->registered=1;
 status=lt_message(p,e,7,0,0,0,0);if(!status)status=lt_send(f[4],p,0,0,&last,o->end,&sent);if(sent)o->proceeded=1;if(status)goto cleanup;o->phase=4;
 status=ji_peer(f[5],e+128,&last,o->end,o);if(status)goto cleanup;
 {
  struct lt_poll poll={f[7],1,0};struct lt_time timeout;unsigned calls=0;long n;
  while(calls++<32) {
   mr_u64 left;status=lt_clock(&last,o->end);if(status)break;left=o->end-last;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);poll.returned=0;
   n=lt_raw(271,(long)&poll,1,(long)&timeout,0,0,0);if(n==-4)continue;
   if(n<0 || poll.returned&(8|32) || (poll.returned&16 && !(poll.returned&1))) {status=4;break;}
   if(n>0 && poll.returned&1) {o->exit_observed=1;status=lt_clock(&last,o->end);break;}
  }
  if(!status && !o->exit_observed)status=4;
 }
cleanup:
 o->action=(unsigned)status;o->phase=5;
 if(status==10) {*unresolved=1;o->cleanup=10;}
 else if(spawned) {
  unsigned rounds=0;int terminal=0;status=lt_message(p,e,8,0,0,0,0);if(!status)status=lt_send(pair[0],p,0,0,&last,horizon,&sent);
  while(!status && rounds++<32) {
   status=ji_receive(pair[0],p,got,&count,&family,&last,horizon,1,JI_OWNER_CLEANUP);if(status)break;
   if(family!=448 || memcmp(p,e,384)) {lt_dispose(got,count);status=8;break;}
   if(!lt_dispose(got,count)) {status=7;break;}
   k=lt_u32(p+384);
   if(k==9) {
    terminal=1;o->terminal=1;o->terminal_outcome=lt_u32(p+388);o->wait_status=lt_u32(p+396);
    if(o->child_pid && lt_u32(p+392)!=o->child_pid) {status=8;break;}
    if(!o->action)o->action=o->terminal_outcome;
    if(o->terminal_outcome==10)status=10;
    break;
   }
  }
  if(status || !terminal) {o->cleanup=status ? (unsigned)status : 10;*unresolved=1;}
 }
 /* EOF is a separate observation after an actual TERMINAL, never collection. */
 if(o->terminal && o->terminal_outcome!=10 && f[6]>=0) {
  unsigned char byte;long n;
  if(f[3]>=0) {o->close_attempts|=8;if(lt_close(f+3))o->closed_fds|=8;else o->cleanup=7;}
  status=lt_clock(&last,horizon);
  if(!status) {n=lt_raw(0,f[6],(long)&byte,1,0,0,0);status=n==0 ? lt_clock(&last,horizon) : 4;}
  if(status) {o->cleanup=(unsigned)status;*unresolved=1;}
 }
 ji_close_job(f,o);
 if(!o->action && !o->cleanup) {
  status=ji_receive(pair[0],p,got,&count,&family,&last,o->end,0,JI_OWNER_CLEANUP);
  if(status!=LT_EMPTY) {lt_dispose(got,count);o->action=(unsigned)(status ? status : 8);}
 }
 if(mr_monotonic_ns(&last)) {if(!o->action)o->action=3;}else {o->final_now=last;if(last>=o->end && !o->action)o->action=2;}
 /* Keep the earlier phase error, but expiry governs the overall job result. */
 if(o->final_now>=o->end && o->end)return 2;
 return o->action ? (int)o->action : o->cleanup ? (int)o->cleanup : 0;
}
int startup_entry(const mr_u64 *stack) {
 volatile struct owner_observation *s=&startup_owner_observation;volatile struct ji_observation *o=&integration_observation;unsigned i;int result=0,unresolved=0,finish;
 o->version=1;o->phase=1;s->owner_inventory=s->broker_inventory=ST_UNKNOWN;s->child_pid=s->owner_ctl=s->broker_ctl=-1;
 if(!st_stack(stack,1,"mercury-pristine-owner",sizeof "mercury-pristine-owner"-1) || !ji_sigchld_default()) {o->overall=1;return 65;}o->sigchld_ok=1;
 s->action_outcome=(unsigned)startup_once();if(s->action_outcome) {o->overall=s->action_outcome;goto finish;}
 o->phase=2;directory=(int)lt_raw(257,-100,(long)".",0xb0000,0,0,0);
 if(directory<0 || !st_type(directory,0x4000)) {o->overall=6;goto finish;}o->directory_acquired=1;
 for(i=0;i<2;++i) {result=ji_job(i,&unresolved);if(result) {o->overall=(unsigned)result;break;}}
finish:
 if(startup_once()==8)s->reentry_refused=1;
 if(unresolved)s->cleanup_outcome=10;
 finish=st_owner_finish(-1,!unresolved);
 o->cleanup=s->cleanup_outcome;
 for(i=0;i<2;++i)if(!lt_close(keepers+i))o->cleanup=7;
 if(!lt_close(&directory))o->cleanup=7;
 o->phase=3;o->finished=1;
 return o->overall==2 ? 124 : o->overall || o->cleanup || finish ? 65 : 0;
}
