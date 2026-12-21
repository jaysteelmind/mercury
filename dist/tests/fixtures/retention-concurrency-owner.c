/* Fixed disconnected scheduler. The three registrations are explicit test oracles. */
#include "retention-concurrency-profile.h"
#define ST_OWNER_BODY 1
#include "retention-startup-body.h"
volatile struct ci_observation concurrency_observation;
volatile mr_u64 concurrency_registration_oracle[3]={1,1,1};
volatile mr_u64 concurrency_schedule_oracle;
static int keepers[3]={-1,-1,-1},directory=-1;
#include "retention-owner-job.h"
struct ci_job {unsigned char envelope[384];int f[8],spawned;unsigned state,calls,receipt;mr_u64 last;struct ji_preparation preparation;struct ji_peer_state peer;};
static struct ci_job jobs[3];
static mr_u64 horizon,control_last;
static int unsafe_control;
static void ci_state(unsigned i,unsigned state) {jobs[i].state=state;jobs[i].calls=0;concurrency_observation.jobs[i].state=state;}
static void ci_poison(unsigned status,int unsafe) {
 unsigned i;concurrency_observation.poison=1;concurrency_observation.stop_new=1;
 if(!concurrency_observation.overall)concurrency_observation.overall=status;
 if(unsafe)unsafe_control=1;
 for(i=0;i<concurrency_observation.jobs_started;++i)if(jobs[i].state<CI_COLLECT) {
  if(!concurrency_observation.jobs[i].base.action)concurrency_observation.jobs[i].base.action=status;
  ci_state(i,jobs[i].spawned ? CI_COLLECT : CI_FINISH);
 }
}
static void ci_fail(unsigned i,int status) {
 volatile struct ji_job_observation *o=&concurrency_observation.jobs[i].base;
 if(!o->action)o->action=(unsigned)status;
 concurrency_observation.stop_new=1;
 ci_state(i,jobs[i].spawned ? CI_COLLECT : CI_FINISH);
 if(status==7 || status==10)ci_poison((unsigned)status,status==10);
}
static int ci_start(unsigned i) {
 struct ci_job *j=jobs+i;volatile struct ci_job_observation *v=&concurrency_observation.jobs[i];unsigned n;
 for(n=0;n<8;++n)j->f[n]=-1;
 concurrency_observation.jobs_started=i+1;v->base.sequence=i+1;v->base.phase=1;v->oracle=1;
 if(mr_monotonic_ns(&j->last)) {ci_fail(i,3);return 3;}
 v->base.start=j->last;ji_envelope(j->envelope,i,j->last,horizon);v->base.end=lt_end(j->envelope);ci_state(i,CI_SPAWN);return 0;
}
static int ci_control(void) {
 unsigned char p[448];int f[16],status;unsigned count=0,family=0,i,k;struct ci_job *j;volatile struct ji_job_observation *o;
 status=ji_receive_once(pair[0],p,f,&count,&family,&control_last,horizon,JI_OWNER_CLEANUP);
 if(status==LT_EMPTY || status==JI_AGAIN)return 0;
 if(status) {ci_poison((unsigned)(status==LT_EOF ? 4 : status),1);return 1;}
 for(i=0;i<concurrency_observation.jobs_started;++i)if(!memcmp(p,jobs[i].envelope,384))break;
 if(family!=448 || i==concurrency_observation.jobs_started) {lt_dispose(f,count);ci_poison(8,1);return 1;}
 j=jobs+i;o=&concurrency_observation.jobs[i].base;k=lt_u32(p+384);++concurrency_observation.jobs[i].control_calls;
 if(!j->spawned || j->state>=CI_FINISH || concurrency_observation.jobs[i].control_calls>32)goto invalid;
 if(k==9) {
  if(j->state!=CI_TERMINAL || !concurrency_observation.jobs[i].collect_sent || o->terminal || (o->child_pid && lt_u32(p+392)!=o->child_pid))goto invalid;
  o->terminal=1;o->terminal_outcome=lt_u32(p+388);o->wait_status=lt_u32(p+396);
  if(!o->action)o->action=o->terminal_outcome;
  if(o->terminal_outcome)concurrency_observation.stop_new=1;
  ci_state(i,CI_FINISH);
  if(o->terminal_outcome==10)ci_poison(10,1);
  return 1;
 }
 if(k==10) {
  if(j->receipt>=4 || o->terminal)goto invalid;
  j->receipt=4;
  if(lt_u32(p+388)==6 && !lt_u64(p+408) && !o->offered)++concurrency_observation.capacity_refusals;
  ci_fail(i,(int)lt_u32(p+388));if(lt_u32(p+388)==5)ci_poison(5,0);return 1;
 }
 if(j->receipt>=3 || k!=(j->receipt==0 ? 2U : j->receipt==1 ? 11U : 3U))goto invalid;
 if(k==2) {j->f[4]=f[0];o->offered=1;o->child_pid=lt_u32(p+392);}
 else if(k==11) {
  j->f[7]=f[0];o->handle_received=1;
  if(lt_u32(p+392)!=o->child_pid || !ji_pidfd_shape(j->f[7])) {ci_poison(5,0);return 1;}
 } else o->closed=1;
 ++j->receipt;return 1;
invalid:
 if(!lt_dispose(f,count))ci_poison(7,1);else ci_poison(8,1);
 return 1;
}
static int ci_finish(unsigned i) {
 struct ci_job *j=jobs+i;volatile struct ci_job_observation *v=&concurrency_observation.jobs[i];volatile struct ji_job_observation *o=&v->base;int status;long n;unsigned char byte;
 if(o->terminal && o->terminal_outcome!=10 && j->f[6]>=0) {
  if(j->f[3]>=0) {o->close_attempts|=8;if(lt_close(j->f+3))o->closed_fds|=8;else o->cleanup=7;}
  status=lt_clock(&j->last,horizon);
  if(!status) {n=lt_raw(0,j->f[6],(long)&byte,1,0,0,0);status=n==0 ? lt_clock(&j->last,horizon) : 4;if(!status)v->lifetime_eof=1;}
  if(status)o->cleanup=(unsigned)status;
 }
 ji_close_job(j->f,o);
 if(mr_monotonic_ns(&j->last)) {if(!o->action)o->action=3;}
 else {o->final_now=j->last;if(j->last>=o->end && !o->action)o->action=2;}
 status=o->end && o->final_now>=o->end ? 2 : o->action ? (int)o->action : (int)o->cleanup;
 if(status) {if(!concurrency_observation.overall || status==2)concurrency_observation.overall=(unsigned)status;concurrency_observation.stop_new=1;}
 ci_state(i,CI_DONE);o->phase=5;
 if(o->cleanup)ci_poison((unsigned)o->cleanup,0);
 return 1;
}
/* One bounded step per ready record; readiness is rebuilt after every turn. */
static int ci_step(unsigned i,int ready) {
 struct ci_job *j=jobs+i;volatile struct ci_job_observation *v=&concurrency_observation.jobs[i];volatile struct ji_job_observation *o=&v->base;
 unsigned char p[448];int f[16],status=0,sent=0;unsigned count=0,family=0,n;
 if(j->state==CI_DONE)return 0;
 if(j->state<CI_COLLECT) {status=lt_clock(&j->last,o->end);if(status) {ci_fail(i,status);return 1;}}
 if(j->state==CI_SPAWN || j->state==CI_COLLECT) {
  if(j->state==CI_COLLECT && concurrency_schedule_oracle && i<2 && !concurrency_observation.capacity_refusals && !concurrency_observation.stop_new)return 0;
  if(j->calls>=32) {ci_poison(4,1);return 1;}++j->calls;
  status=lt_message(p,j->envelope,j->state==CI_SPAWN ? 1 : 8,0,0,0,0);
  if(!status)status=ji_send_once(pair[0],p,0,0,&j->last,j->state==CI_SPAWN ? o->end : horizon,&sent);
  if(sent) {
   if(j->state==CI_SPAWN) {j->spawned=1;++concurrency_observation.consumed_records;ci_state(i,CI_RECEIPTS);}
   else {v->collect_sent=1;ci_state(i,CI_TERMINAL);}
  }
  if(status==LT_EMPTY || status==JI_AGAIN)return 0;
  if(status) {if(j->state>=CI_COLLECT)ci_poison((unsigned)status,1);else ci_fail(i,status);}
  return 1;
 }
 if(j->state==CI_RECEIPTS || j->state==CI_ATTACHED) {
  if(!ready || (j->state==CI_RECEIPTS && !o->closed))return 0;
  if(j->calls++>=32) {ci_fail(i,4);return 1;}++v->bootstrap_calls;
  status=ji_receive_once(j->f[4],p,f,&count,&family,&j->last,o->end,7);
  if(status==LT_EMPTY || status==JI_AGAIN)return 0;
  if(!status && (family!=448 || memcmp(p,j->envelope,384) || lt_u32(p+384)!=(j->state==CI_RECEIPTS ? 4U : 6U))) {ci_poison(lt_dispose(f,count) ? 8 : 7,0);return 1;}
  if(status) {if(status==1 || status==5 || status==8)ci_poison((unsigned)status,0);else ci_fail(i,status);return 1;}
  if(j->state==CI_RECEIPTS) {o->scrubbed=1;o->phase=2;ci_state(i,CI_PREPARE);}
  else if(!concurrency_registration_oracle[i])ci_fail(i,8);
  else {o->registered=1;ci_state(i,CI_PROCEED);}
  return 1;
 }
 if(j->state==CI_PREPARE) {
  static const char *const leaves[3]={"job-1.lock","job-2.lock","job-3.lock"};
  status=ji_prepare_step(directory,leaves[i],keepers+i,j->f,j->envelope,&j->last,o,&j->preparation);v->preparation_steps=j->preparation.step;
  if(status==JI_DONE) {o->phase=3;ci_state(i,CI_ATTACH);}
  else if(status!=JI_AGAIN && status)ci_fail(i,status);
  return status!=JI_AGAIN;
 }
 if(j->state==CI_ATTACH || j->state==CI_PROCEED) {
  if(j->state==CI_PROCEED && i==0 && !concurrency_observation.jobs[1].base.closed && !concurrency_observation.stop_new)return 0;
  if(j->calls++>=32) {ci_fail(i,4);return 1;}++v->bootstrap_calls;
  status=lt_message(p,j->envelope,j->state==CI_ATTACH ? 5 : 7,0,0,0,0);
  if(!status)status=ji_send_once(j->f[4],p,j->f,j->state==CI_ATTACH ? 4 : 0,&j->last,o->end,&sent);
  if(sent) {
   if(j->state==CI_ATTACH) {
    o->attached=1;for(n=0;n<4;++n)if(j->f[n]>=0) {o->close_attempts|=1UL<<n;if(lt_close(j->f+n))o->closed_fds|=1UL<<n;else status=7;}
    ci_state(i,CI_ATTACHED);
   } else {o->proceeded=1;o->phase=4;ci_state(i,CI_PEER);}
  }
  if(status==LT_EMPTY || status==JI_AGAIN)return 0;
  if(status)ci_fail(i,status);
  return 1;
 }
 if(j->state==CI_PEER) {
  if(!ready && j->peer.phase<2)return 0;
  status=ji_peer_step(j->f[5],j->envelope+128,&j->last,o->end,o,&j->peer);++v->peer_calls;
  if(status==JI_DONE)ci_state(i,CI_EXIT);
  else if(status!=JI_AGAIN && status!=LT_EMPTY && status)ci_fail(i,status);
  return status!=JI_AGAIN && status!=LT_EMPTY;
 }
 if(j->state==CI_EXIT && ready) {o->exit_observed=1;ci_state(i,CI_COLLECT);return 1;}
 if(j->state==CI_FINISH)return ci_finish(i);
 return 0;
}
static int ci_loop(void) {
 unsigned rotation=0;
 ci_start(0);
 while(concurrency_observation.turns<1024 && !unsafe_control) {
  struct lt_poll polls[7];int owners[7],roles[7],ready[3]={0,0,0},immediate=0,progress=0;unsigned i,n=1,active=0;mr_u64 now,end=horizon;struct lt_time timeout;long result;
  if(!concurrency_observation.stop_new) {
   if(concurrency_observation.jobs_started==1 && concurrency_observation.jobs[0].base.closed)ci_start(1);
   if(concurrency_observation.jobs_started==2 && (concurrency_schedule_oracle ? concurrency_observation.jobs[1].base.closed : jobs[0].state==CI_DONE))ci_start(2);
  }
  polls[0]=(struct lt_poll){pair[0],1,0};owners[0]=-1;roles[0]=0;
  for(i=0;i<concurrency_observation.jobs_started;++i) {
   struct ci_job *j=jobs+i;volatile struct ji_job_observation *o=&concurrency_observation.jobs[i].base;int fd=-1,events=1,role=0;
   if(j->state==CI_DONE)continue;
   ++active;if(j->state<CI_COLLECT && o->end<end)end=o->end;
   switch(j->state) {
   case CI_SPAWN:polls[0].events|=4;immediate=1;break;
   case CI_COLLECT:if(!(concurrency_schedule_oracle && i<2 && !concurrency_observation.capacity_refusals && !concurrency_observation.stop_new)) {polls[0].events|=4;immediate=1;}break;
   case CI_RECEIPTS:if(o->closed) {fd=j->f[4];role=1;}break;
   case CI_ATTACHED:fd=j->f[4];role=1;break;
   case CI_PEER:if(j->peer.phase<2) {fd=j->f[5];events=j->peer.phase ? 4 : 1;role=2;}else immediate=1;break;
   case CI_EXIT:if(!o->exit_observed) {fd=j->f[7];role=3;}break;
   case CI_PROCEED:if(i!=0 || concurrency_observation.jobs[1].base.closed || concurrency_observation.stop_new)immediate=1;break;
   case CI_PREPARE:case CI_ATTACH:case CI_FINISH:immediate=1;break;
   default:break;
   }
   if(fd>=0) {if(n==7) {ci_poison(4,1);break;}polls[n]=(struct lt_poll){fd,(short)events,0};owners[n]=(int)i;roles[n++]=role;}
  }
  if(!active || unsafe_control)break;
  ++concurrency_observation.turns;
  if(mr_monotonic_ns(&now) || now<control_last) {ci_poison(3,1);break;}control_last=now;
  if(now>=horizon) {ci_poison(2,1);break;}
  if(now>=end)immediate=1;
  {mr_u64 left=immediate ? 0 : end-now;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);}
  ++concurrency_observation.poll_calls;if(n>concurrency_observation.peak_poll_roles)concurrency_observation.peak_poll_roles=n;
  result=lt_raw(271,(long)polls,n,(long)&timeout,0,0,0);
  if(result<0 && result!=-4) {ci_poison(4,1);break;}
  if(result>0) {
   if(polls[0].returned&(1|8|16|32))progress|=ci_control();
   for(i=1;i<n && !unsafe_control;++i)if(polls[i].returned) {
    if(polls[i].returned&(8|32) || (roles[i]==3 && !(polls[i].returned&1))) {ci_fail((unsigned)owners[i],4);progress=1;}
    else ready[owners[i]]=1;
   }
  }
  for(i=0;i<concurrency_observation.jobs_started && !unsafe_control;++i) {unsigned at=(rotation+i)%concurrency_observation.jobs_started;progress|=ci_step(at,ready[at]);}
  rotation=(rotation+1)%3;
  if(!progress)++concurrency_observation.no_action_turns;
 }
 if(concurrency_observation.turns>=1024)ci_poison(4,1);
 if(unsafe_control) {
  unsigned i;for(i=0;i<concurrency_observation.jobs_started;++i)if(jobs[i].state!=CI_DONE) {concurrency_observation.jobs[i].base.cleanup=10;ci_finish(i);}
  return 0;
 }
 return 1;
}
int startup_entry(const mr_u64 *stack) {
 volatile struct owner_observation *s=&startup_owner_observation;volatile struct ci_observation *o=&concurrency_observation;unsigned i;int reconciled=0,finish;
 o->version=1;o->phase=1;s->owner_inventory=s->broker_inventory=ST_UNKNOWN;s->child_pid=s->owner_ctl=s->broker_ctl=-1;
 if(!st_stack(stack,1,"mercury-pristine-owner",sizeof "mercury-pristine-owner"-1) || !ji_sigchld_default()) {o->overall=1;return 65;}o->sigchld_ok=1;
 s->action_outcome=(unsigned)startup_once();if(s->action_outcome) {o->overall=s->action_outcome;goto finish;}
 horizon=s->cleanup_end;control_last=s->start;o->phase=2;directory=(int)lt_raw(257,-100,(long)".",0xb0000,0,0,0);
 if(directory<0 || !st_type(directory,0x4000)) {o->overall=6;goto finish;}o->directory_acquired=1;
 reconciled=ci_loop();
finish:
 if(startup_once()==8)s->reentry_refused=1;
 if(!reconciled && s->ready)s->cleanup_outcome=10;
 finish=st_owner_finish(-1,reconciled);o->cleanup=s->cleanup_outcome;
 for(i=0;i<3;++i)if(!lt_close(keepers+i))o->cleanup=7;
 if(!lt_close(&directory))o->cleanup=7;
 o->phase=3;o->finished=1;return o->overall==2 ? 124 : o->overall || o->cleanup || finish ? 65 : 0;
}
