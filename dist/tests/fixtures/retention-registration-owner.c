/* Disconnected single-writer registry; origin/grants/controller remain test oracles. */
#include "retention-client.h"
struct ji_job_observation;
static int ri_validate(const unsigned char *,mr_u64 *,mr_u64,volatile struct ji_job_observation *);
#define JI_PEER_DECISION ri_validate
#include "retention-registration-profile.h"
#define ST_OWNER_BODY 1
#include "retention-startup-body.h"
volatile struct ci_observation concurrency_observation;
volatile struct ri_registry registration_registry;
volatile struct ri_control_observation registration_control;
volatile mr_u64 registration_schedule_oracle;
volatile mr_u64 registration_grant_oracle[3]={1,1,1};
unsigned char registration_request[320];
static unsigned char retained_requests[2][256];
static int listener=-1,controller=-1;
static unsigned char control_input[321],control_reply[320];
static unsigned control_calls,control_probe;
static void ci_poison(unsigned,int);
static int keepers[3]={-1,-1,-1},directory=-1;
#include "retention-owner-job.h"
struct ci_job {unsigned char envelope[384];int f[8],spawned;unsigned state,calls,receipt;mr_u64 last;struct ji_preparation preparation;struct ji_peer_state peer;};
static struct ci_job jobs[3];
static mr_u64 horizon,control_last;
static int unsafe_control;
static int ri_transition(unsigned kind,unsigned i,mr_u64 start,mr_u64 end,mr_u64 *last,int valid) {
 mr_u64 now;int status;registration_registry.in_transition=1;
 if(mr_monotonic_ns(&now) || now<*last) {registration_registry.in_transition=0;registration_registry.poison=1;return 3;}
 *last=now;status=ri_decide(&registration_registry,kind,i,start,end,now,valid);registration_registry.in_transition=0;
 return status;
}
static int ri_validate(const unsigned char *expected,mr_u64 *last,mr_u64 end,volatile struct ji_job_observation *o) {
 unsigned i=(unsigned)o->sequence-1;int valid=i<2 && !memcmp(expected,retained_requests[i],256);
 return ri_transition(RI_VALIDATE,i,o->start,end,last,valid);
}
static void ri_channel_end(unsigned outcome) {
 registration_control.outcome=outcome;
 {int a=lt_close(&listener),b=lt_close(&controller);if(!a || !b) {registration_control.outcome=7;ci_poison(7,0);}}
 registration_control.state=5;registration_control.finished=1;
}
static int ri_setup(void) {
 struct {unsigned short family;char path[108];} address;unsigned i;int status;
 volatile struct ri_control_observation *o=&registration_control;
 o->version=1;o->phase=1;o->horizon=horizon;
 if(mr_monotonic_ns(&control_last))return 3;
 o->start=control_last;o->end=st_add(control_last,MR_CLIENT_NS);if(o->end>horizon)o->end=horizon;
 memset(registration_request,0,320);memcpy(registration_request,"MRTC0001",8);lt_put32(registration_request+8,320);lt_put32(registration_request+12,1);lt_put32(registration_request+16,1);lt_put64(registration_request+24,1);
 for(i=32;i<256;i+=32)memset(registration_request+i,(int)(i/32)+40,32);
 memcpy(registration_request+64,startup_context+16,32);memcpy(registration_request+96,startup_context+48,32);
 lt_put64(registration_request+256,o->start);lt_put64(registration_request+264,horizon);lt_put64(registration_request+272,o->end);
 status=lt_clock(&control_last,o->end);if(status)return status;
 listener=(int)lt_raw(41,1,1|0x80000|0x800,0,0,0,0);if(listener<0)return 6;o->listener=(unsigned)listener;
 memset(&address,0,sizeof address);address.family=1;memcpy(address.path,"registration.sock",sizeof "registration.sock");
 status=lt_clock(&control_last,o->end);if(status)return status;
 if(lt_raw(49,listener,(long)&address,2+sizeof "registration.sock",0,0,0))return 6;
 status=lt_clock(&control_last,o->end);if(status)return status;
 if(lt_raw(50,listener,1,0,0,0,0))return 6;
 o->state=1;o->phase=2;return 0;
}
static int ri_control_step(int ready) {
 volatile struct ri_control_observation *o=&registration_control;int status,rights[16],bad;unsigned count;long n;
 union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov;struct lt_msg msg;
 if(o->state==5)return 0;
 status=lt_clock(&control_last,o->end);if(status) {ri_channel_end((unsigned)status);return 1;}
 if(o->state==4) {
  if(lt_raw(48,controller,1,0,0,0,0))ri_channel_end(4);
  else {o->reply_eof=1;ri_channel_end((unsigned)o->outcome);}
  return 1;
 }
 if(!ready)return 0;
 if(control_calls++>=32) {ri_channel_end(4);return 1;}
 if(o->state==1) {
  n=lt_raw(288,listener,0,0,0x80000|0x800,0,0);if(n==-4 || n==-11)return 0;
  if(n<0) {ri_channel_end(4);return 1;}
  controller=(int)n;o->accepted=1;
  if(!lt_close(&listener)) {ri_channel_end(7);ci_poison(7,0);return 1;}
  o->phase=3;
  o->state=2;control_calls=0;return 1;
 }
 if(o->state==2) {
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);iov.base=control_input+o->bytes;iov.size=sizeof control_input-o->bytes;msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  n=lt_raw(47,controller,(long)&msg,64|0x40000000,0,0,0);if(n==-4 || n==-11)return 0;
  if(n<0) {ri_channel_end(4);return 1;}
  bad=ji_ancillary(ancillary.bytes,msg.control_size,rights,&count);if(count || msg.flags&~0x40000000U)bad=bad ? bad : 5;
  if(!lt_dispose(rights,count))bad=7;
  if(bad) {ri_channel_end((unsigned)bad);ci_poison((unsigned)bad,0);return 1;}
  if(n) {o->bytes+=(unsigned)n;if(o->bytes>320)ri_channel_end(8);return 1;}
  o->eof=1;
  status=ri_request(control_input,o->bytes,registration_request,control_last);
  if(status==2 || status==3 || o->bytes!=320) {ri_channel_end((unsigned)status);return 1;}
  status=ri_transition(RI_CLOSE,2,o->start,o->end,&control_last,!status);
  o->outcome=(unsigned)status;if(!status)o->close_sequence=registration_registry.count;
  memcpy(control_reply,control_input,320);memcpy(control_reply,"MRTD0001",8);lt_put32(control_reply+20,status ? 2 : 0);
  lt_put64(control_reply+280,registration_registry.count);lt_put64(control_reply+288,registration_registry.registered_mask);lt_put64(control_reply+296,registration_registry.consumed_mask);lt_put64(control_reply+304,registration_registry.closing);lt_put64(control_reply+312,0);
  o->state=3;control_calls=0;return 1;
 }
 n=lt_raw(44,controller,(long)(control_reply+o->sent),320-o->sent,64|16384,0,0);if(n==-4 || n==-11)return 0;
 if(n<=0) {ri_channel_end(4);return 1;}
 o->sent+=(unsigned)n;if(o->sent==320) {o->state=4;control_calls=0;}return 1;
}

static void ci_state(unsigned i,unsigned state) {jobs[i].state=state;jobs[i].calls=0;concurrency_observation.jobs[i].state=state;}
static void ci_poison(unsigned status,int unsafe) {
 unsigned i;registration_registry.poison=1;concurrency_observation.poison=1;concurrency_observation.stop_new=1;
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
 concurrency_observation.jobs_started=i+1;v->base.sequence=i+1;v->base.phase=1;v->oracle=0;
 if(mr_monotonic_ns(&j->last)) {ci_fail(i,3);return 3;}
 v->base.start=j->last;ji_envelope(j->envelope,i,j->last,horizon);v->base.end=lt_end(j->envelope);
 if(i<2) {
  unsigned k;for(k=0;k<5;++k)memcpy(j->envelope+208+k*32,registration_request+(k==0 ? 96 : k==1 ? 32 : 128+(k-2)*32),32);
  memcpy(retained_requests[i],j->envelope+128,256);
 }
 ci_state(i,CI_SPAWN);
 {int result=ri_transition(RI_RESERVE,i,j->last,v->base.end,&j->last,i<2 && registration_grant_oracle[i]==1);if(result) {ci_fail(i,result);return result;}}
 return 0;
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
 if(i<2 && registration_registry.cells[i].consumed && !registration_registry.cells[i].retired && !o->cleanup && (!j->spawned || (o->terminal && o->terminal_outcome!=10)) && (j->preparation.step<6 || v->lifetime_eof)) {
  int had_keeper=keepers[i]>=0;
  if(!lt_close(keepers+i))o->cleanup=7;
  else {if(had_keeper)registration_control.keeper_closed_mask|=1UL<<i;status=ri_transition(RI_RETIRE,i,o->start,horizon,&j->last,1);if(status)o->cleanup=(unsigned)status;}
 }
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
 if(registration_registry.closing && i<2 && !registration_registry.cells[i].registered && j->state<CI_COLLECT && j->state!=CI_PROCEED) {ci_fail(i,8);return 1;}
 if(i==1 && j->state==CI_PREPARE && ((j->preparation.step>=2 && registration_schedule_oracle&RI_HOLD_PREPARE_B) || (j->preparation.step>=9 && registration_schedule_oracle&RI_HOLD_FULL_PREPARE_B)))return 0;
 if(j->state<CI_COLLECT) {status=lt_clock(&j->last,o->end);if(status) {ci_fail(i,status);return 1;}}
 if(j->state==CI_SPAWN || j->state==CI_COLLECT) {
  if(j->state==CI_SPAWN && i==0 && registration_schedule_oracle&RI_HOLD_SPAWN) {
   if(registration_registry.closing) {ci_fail(i,8);return 1;}return 0;
  }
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
  else ci_state(i,CI_PROCEED);
  return 1;
 }
 if(j->state==CI_PREPARE) {
  static const char *const leaves[3]={"team.lock","team.lock","team.lock"};
  status=ji_prepare_step(directory,leaves[i],keepers+i,j->f,j->envelope,&j->last,o,&j->preparation);v->preparation_steps=j->preparation.step;
  if(status==JI_DONE) {o->phase=3;ci_state(i,CI_ATTACH);}
  else if(status!=JI_AGAIN && status)ci_fail(i,status);
  return status!=JI_AGAIN;
 }
 if(j->state==CI_ATTACH || j->state==CI_PROCEED) {
  if(j->state==CI_PROCEED && !o->registered) {
   if(i==1 && registration_schedule_oracle&RI_HOLD_B)return 0;
   status=ri_transition(RI_REGISTER,i,o->start,o->end,&j->last,i<2 && !memcmp(j->envelope+128,retained_requests[i],256));
   if(status)ci_fail(i,status);else o->registered=1;
   return 1;
  }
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
  if((i==0 && registration_schedule_oracle&RI_HOLD_A) || (i==1 && registration_schedule_oracle&RI_HOLD_PEER_B))return 0;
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

 while(concurrency_observation.turns<1024 && !unsafe_control) {
  struct lt_poll polls[8];int owners[8],roles[8],ready[3]={0,0,0},immediate=0,progress=0,controller_ready=0;unsigned i,n=1,active=0;mr_u64 now,end=horizon;struct lt_time timeout;long result;
  if(registration_registry.closing && !control_probe) {ri_transition(RI_RESERVE,2,registration_control.start,registration_control.end,&control_last,1);control_probe=1;}
  if(!concurrency_observation.jobs_started && (!(registration_schedule_oracle&RI_HOLD_RESERVE) || registration_registry.closing || registration_control.finished))ci_start(0);
  if(!concurrency_observation.stop_new) {
   if(concurrency_observation.jobs_started==1 && concurrency_observation.jobs[0].base.closed)ci_start(1);

  }
  polls[0]=(struct lt_poll){pair[0],1,0};owners[0]=-1;roles[0]=0;
  for(i=0;i<concurrency_observation.jobs_started;++i) {
   struct ci_job *j=jobs+i;volatile struct ji_job_observation *o=&concurrency_observation.jobs[i].base;int fd=-1,events=1,role=0;
   if(j->state==CI_DONE)continue;
   ++active;if(j->state<CI_COLLECT && o->end<end)end=o->end;
   switch(j->state) {
   case CI_SPAWN:if(!(i==0 && registration_schedule_oracle&RI_HOLD_SPAWN) || registration_registry.closing) {polls[0].events|=4;immediate=1;}break;
   case CI_COLLECT:polls[0].events|=4;immediate=1;break;
   case CI_RECEIPTS:if(o->closed) {fd=j->f[4];role=1;}break;
   case CI_ATTACHED:fd=j->f[4];role=1;break;
   case CI_PEER:if((i==0 && registration_schedule_oracle&RI_HOLD_A) || (i==1 && registration_schedule_oracle&RI_HOLD_PEER_B))break;if(j->peer.phase<2) {fd=j->f[5];events=j->peer.phase ? 4 : 1;role=2;}else immediate=1;break;
   case CI_EXIT:if(!o->exit_observed) {fd=j->f[7];role=3;}break;
   case CI_PROCEED:if(i!=1 || !(registration_schedule_oracle&RI_HOLD_B))immediate=1;break;
   case CI_PREPARE:if(!(i==1 && ((j->preparation.step>=2 && registration_schedule_oracle&RI_HOLD_PREPARE_B) || (j->preparation.step>=9 && registration_schedule_oracle&RI_HOLD_FULL_PREPARE_B))) || registration_registry.closing)immediate=1;break;
   case CI_ATTACH:case CI_FINISH:immediate=1;break;
   default:break;
   }
   if(fd>=0) {if(n==8) {ci_poison(4,1);break;}polls[n]=(struct lt_poll){fd,(short)events,0};owners[n]=(int)i;roles[n++]=role;}
  }
  if(registration_control.state<5) {
   unsigned state=(unsigned)registration_control.state;int fd=state==1 ? listener : controller;
   if(registration_control.end<end)end=registration_control.end;
   if(state==4)immediate=1;
   else if(fd>=0 && n<8) {polls[n]=(struct lt_poll){fd,state==3 ? 4 : 1,0};owners[n]=-2;roles[n++]=4;}
  }
  if((!active && registration_control.finished && !(registration_schedule_oracle&RI_HOLD_FINISH) && concurrency_observation.jobs_started) || unsafe_control)break;
  ++concurrency_observation.turns;
  if(mr_monotonic_ns(&now) || now<control_last) {ci_poison(3,1);break;}control_last=now;
  if(now>=horizon) {ci_poison(2,1);break;}
  if(now>=end)immediate=1;
  {mr_u64 left=immediate ? 0 : end-now;if(registration_schedule_oracle && left>10000000UL)left=10000000UL;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);}
  ++concurrency_observation.poll_calls;if(n>concurrency_observation.peak_poll_roles)concurrency_observation.peak_poll_roles=n;
  result=lt_raw(271,(long)polls,n,(long)&timeout,0,0,0);
  if(result<0 && result!=-4) {ci_poison(4,1);break;}
  if(result>0) {
   if(polls[0].returned&(1|8|16|32))progress|=ci_control();
   for(i=1;i<n && !unsafe_control;++i)if(polls[i].returned) {
    if(owners[i]==-2) {controller_ready=1;continue;}
    if(polls[i].returned&(8|32) || (roles[i]==3 && !(polls[i].returned&1))) {ci_fail((unsigned)owners[i],4);progress=1;}
    else ready[owners[i]]=1;
   }
  }
  if(!unsafe_control)progress|=ri_control_step(controller_ready);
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
 {int status=ri_setup();if(status) {ri_channel_end((unsigned)status);o->overall=(unsigned)status;goto finish;}}
 reconciled=ci_loop();
finish:
 if(!lt_close(&listener))o->cleanup=7;
 if(!lt_close(&controller))o->cleanup=7;
 if(startup_once()==8)s->reentry_refused=1;
 if(!reconciled && s->ready)s->cleanup_outcome=10;
 finish=st_owner_finish(-1,reconciled);if(s->cleanup_outcome)o->cleanup=s->cleanup_outcome;
 for(i=0;i<3;++i)if(!lt_close(keepers+i))o->cleanup=7;
 if(!lt_close(&directory))o->cleanup=7;
 o->phase=3;o->finished=1;return o->overall==2 ? 124 : o->overall || o->cleanup || finish ? 65 : 0;
}
