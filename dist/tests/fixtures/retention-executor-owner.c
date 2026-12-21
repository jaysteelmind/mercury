/* Native controller and persistent storage executor; authority remains fixture-only. */
#include "retention-client.h"
struct ji_job_observation;
static int ri_validate(const unsigned char *,mr_u64 *,mr_u64,volatile struct ji_job_observation *);
#define JI_PEER_DECISION ri_validate
#include "retention-executor-profile.h"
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
volatile struct cb_owner_observation controller_owner_observation;
volatile mr_u64 controller_schedule_oracle;
/* Negative construction fixture only: never an installed authority input. */
volatile mr_u64 controller_construction_oracle;
static unsigned char cb_saved[512];
static int cb_boot=-1,cb_rpc_child=-1,cb_team_fd=-1;
static unsigned cb_proceed_calls;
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
 if(mr_monotonic_ns(&now) || now<*last) {registration_registry.in_transition=0;
 registration_registry.poison=1;
 return 3;
 }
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
 if(outcome)concurrency_observation.stop_new=1;
}
static int ri_setup(void) {
 volatile struct ri_control_observation *r=&registration_control;volatile struct cb_owner_observation *o=&controller_owner_observation;
 unsigned char p[512];int fds[16],status,sent=0,channels[2],independent=1;unsigned count=0;union {mr_u64 align;unsigned char bytes[144];} st;
 if(mr_monotonic_ns(&control_last))return 3;
 r->version=1;r->phase=1;r->start=control_last;r->end=st_add(control_last,MR_CLIENT_NS);if(r->end>horizon)r->end=horizon;r->horizon=horizon;
 o->start=r->start;o->end=r->end;o->horizon=horizon;o->consumed=1;
 cb_context(cb_saved,startup_context,r->start,horizon);
 memcpy(registration_request,cb_saved,280);memcpy(registration_request,"MRTC0001",8);lt_put32(registration_request+8,320);lt_put32(registration_request+16,1);memset(registration_request+280,0,40);
 status=cb_message(p,cb_saved,1,0,0,0,0);if(!status)status=cb_send(pair[0],p,0,0,&control_last,r->end,&sent);if(sent)o->spawn_sent=1;if(status)return status;
 status=cb_receive(pair[0],p,cb_saved,CB_KIND(2),fds,&count,&control_last,r->end);if(status)return status;
 cb_boot=fds[0];o->offered=1;o->bootstrap_fd=(unsigned)cb_boot;
 if(!cb_socket(cb_boot,5))return 5;
 status=cb_receive(pair[0],p,cb_saved,CB_KIND(3),fds,&count,&control_last,r->end);if(status)return status;o->closed=1;
 status=cb_receive(cb_boot,p,cb_saved,CB_KIND(4),fds,&count,&control_last,r->end);if(status)return status;o->scrubbed=1;
 status=lt_clock(&control_last,r->end);if(status)return status;
 if(lt_raw(53,1,1|0x80000|0x800,0,(long)channels,0,0))return 6;
 controller=channels[0];cb_rpc_child=channels[1];o->rpc_fd=(unsigned)controller;
 status=lt_clock(&control_last,r->end);if(status)return status;
 cb_team_fd=(int)lt_raw(257,directory,(long)"team.lock",0xa0802,0,0,0);if(cb_team_fd<0)return 6;
 if(controller_construction_oracle) {
  int borrowed;
  if(lt_raw(73,cb_team_fd,1|4,0,0,0,0))return 6;
  borrowed=(int)lt_raw(72,cb_team_fd,1030,0,0,0,0);
  if(borrowed<0)return 6;
  status=lt_close(&cb_team_fd) ? 0 : 7;cb_team_fd=borrowed;
  independent=0;o->reserved[1]=1;
  if(status)return status;
 }
 memset(&st,0,sizeof st);if(lt_raw(5,cb_team_fd,(long)&st,0,0,0,0) || (lt_u32(st.bytes+24)&0xf000)!=0x8000)return 5;
 o->team_dev=lt_u64(st.bytes);o->team_ino=lt_u64(st.bytes+8);lt_put64(cb_saved+344,o->team_dev);lt_put64(cb_saved+352,o->team_ino);
 if(!cb_socket(cb_rpc_child,1) || !cb_team(cb_team_fd,cb_saved))return 5;
 /* Equal inode/type/flags do not establish an independent open description. */
 if(!independent)return 5;
 fds[0]=cb_rpc_child;fds[1]=cb_team_fd;sent=0;status=cb_message(p,cb_saved,5,0,0,0,0);if(!status)status=cb_send(cb_boot,p,fds,2,&control_last,r->end,&sent);
 if(sent)o->reserved[0]=1;
 {int x=lt_close(&cb_rpc_child),y=lt_close(&cb_team_fd);if(x && y)o->local_closed=1;else status=7;}
 if(status)return status;
 status=cb_receive(cb_boot,p,cb_saved,CB_KIND(6),fds,&count,&control_last,r->end);if(status)return status;o->attached=1;
 r->state=2;r->phase=3;r->accepted=1;return 0;
}
extern volatile struct xe_owner_observation executor_owner_observation;
extern volatile mr_u64 executor_schedule_oracle;
static int cb_maybe_proceed(void) {
 volatile struct cb_owner_observation *o=&controller_owner_observation;unsigned char p[512];int sent=0,status,trigger;
 if(!o->attached || o->proceed_sent || o->outcome)return 0;
 trigger=controller_schedule_oracle&1 ? concurrency_observation.jobs[0].base.registered && jobs[1].state==CI_PROCEED : concurrency_observation.jobs[0].base.registered && concurrency_observation.jobs[1].base.registered;
 /* Explicit early-closing schedule control, separate from the ordinary path. */
 if(controller_schedule_oracle&2)trigger=1;
 if(executor_schedule_oracle&1)trigger=concurrency_observation.jobs[0].base.registered;
 else if(executor_owner_observation.completed!=3)trigger=0;
 if(!trigger)return 0;
 if(cb_proceed_calls++>=32) {o->outcome=4;
 return 1;
 }
 status=cb_message(p,cb_saved,7,0,0,0,0);if(!status)status=cb_send_once(cb_boot,p,0,0,&control_last,o->end,&sent);
 if(sent) {o->proceed_sent=1;
 o->proceed_at=control_last;
 if(!status)o->rpc_margin=o->end-control_last;
 }
 if(status==LT_EMPTY || status==JI_AGAIN)return 0;
 if(status)o->outcome=(unsigned)status;
 return 1;
}
static int cb_no_extra_result(mr_u64 *last,mr_u64 end) {
 unsigned char data;int fds[16],status;unsigned count=0;long n;
 union {mr_u64 align;unsigned char bytes[80];} ancillary;
 struct lt_iov iov={&data,1};struct lt_msg msg;
 status=lt_clock(last,end);if(status)return status;
 memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);
 msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
 n=lt_raw(47,cb_boot,(long)&msg,64|0x40000000,0,0,0);
 if(n==-4 || n==-11)return 4;
 if(n<0)return 4;
 status=ji_ancillary(ancillary.bytes,msg.control_size,fds,&count);
 if(n || count || msg.flags&~(0x40000000U|128U))status=8;
 if(!lt_dispose(fds,count))status=7;
 if(!status)status=lt_clock(last,end);
 /* Called only after an actual collected-child record. Zero bytes are never
    child-death evidence; this check rejects additional nonempty data/rights. */
 return status;
}
static int cb_finish_control(void) {
 volatile struct cb_owner_observation *o=&controller_owner_observation;unsigned char p[512];int fds[16],status=0,sent=0;unsigned count=0,turns=0;
 {int a=lt_close(&cb_rpc_child),b=lt_close(&cb_team_fd);if(!a || !b)o->outcome=7;}
 if(!o->spawn_sent)return 0;
 status=cb_message(p,cb_saved,9,0,0,0,0);if(!status)status=cb_send(pair[0],p,0,0,&control_last,horizon,&sent);if(sent)o->collect_sent=1;if(status)goto done;
 while(turns++<32 && (!o->terminal_received || (!o->result_received && !o->outcome))) {
  struct lt_poll polls[2]={{o->terminal_received ? -1 : pair[0],1,0},{o->result_received ? -1 : cb_boot,1,0}};struct lt_time timeout;mr_u64 left;long n;
  status=lt_clock(&control_last,horizon);if(status)break;left=horizon-control_last;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);
  n=lt_raw(271,(long)polls,2,(long)&timeout,0,0,0);if(n==-4)continue;if(n<0) {status=4;break;}
  if(polls[1].returned && cb_boot>=0 && !o->result_received) {
   int got=cb_receive(cb_boot,p,cb_saved,CB_KIND(8),fds,&count,&control_last,horizon);
   if(!got) {o->result_received=1;
   o->result_bits=lt_u64(p+360);
   o->result_status=lt_u32(p+20);
   if(o->result_status && !o->outcome)o->outcome=o->result_status;
   }
   else {if(!o->outcome)o->outcome=(unsigned)got;if(!lt_close(&cb_boot))o->outcome=7;}
  }
  if(polls[0].returned && !o->terminal_received) {
   status=cb_receive(pair[0],p,cb_saved,CB_KIND(10),fds,&count,&control_last,horizon);if(status)break;
   o->terminal_received=1;o->wait_status=lt_u64(p+368);o->terminal_bits=lt_u64(p+360);if(lt_u32(p+20) && !o->outcome)o->outcome=lt_u32(p+20);
   if(!o->outcome && (o->terminal_bits!=3 || o->wait_status))o->outcome=9;
  }
 }
 if(!status && (!o->terminal_received || !o->result_received || o->result_bits!=63 || o->result_status))status=o->outcome ? (int)o->outcome : 4;
 if(!status && o->terminal_bits==3 && !o->wait_status && cb_boot>=0)status=cb_no_extra_result(&control_last,horizon);
 done:
 if(status && !o->outcome)o->outcome=(unsigned)status;
 if(!lt_close(&cb_boot))o->outcome=7;
 o->finished=1;
 /* A known failed controller is reconciled without claiming its operation succeeded. */
 return o->terminal_received!=0;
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
 if(control_calls++>=32) {ri_channel_end(4);
 return 1;
 }
 if(o->state==2) {
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);iov.base=control_input+o->bytes;iov.size=sizeof control_input-o->bytes;msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  n=lt_raw(47,controller,(long)&msg,64|0x40000000,0,0,0);if(n==-4 || n==-11)return 0;
  if(n<0) {ri_channel_end(4);
  return 1;
  }
  bad=ji_ancillary(ancillary.bytes,msg.control_size,rights,&count);if(count || msg.flags&~0x40000000U)bad=bad ? bad : 5;
  if(!lt_dispose(rights,count))bad=7;
  if(bad) {ri_channel_end((unsigned)bad);
  ci_poison((unsigned)bad,0);
  return 1;
  }
  if(n) {o->bytes+=(unsigned)n;
  if(o->bytes>320)ri_channel_end(8);
  return 1;
  }
  o->eof=1;
  status=ri_request(control_input,o->bytes,registration_request,control_last);
  if(status==2 || status==3 || o->bytes!=320) {ri_channel_end((unsigned)status);
  return 1;
  }
  status=ri_transition(RI_CLOSE,2,o->start,o->end,&control_last,!status);
  o->outcome=(unsigned)status;if(!status)o->close_sequence=registration_registry.count;
  memcpy(control_reply,control_input,320);memcpy(control_reply,"MRTD0001",8);lt_put32(control_reply+20,status ? 2 : 0);
  lt_put64(control_reply+280,registration_registry.count);lt_put64(control_reply+288,registration_registry.registered_mask);lt_put64(control_reply+296,registration_registry.consumed_mask);lt_put64(control_reply+304,registration_registry.closing);lt_put64(control_reply+312,0);
  o->state=3;control_calls=0;return 1;
 }
 n=lt_raw(44,controller,(long)(control_reply+o->sent),320-o->sent,64|16384,0,0);if(n==-4 || n==-11)return 0;
 if(n<=0) {ri_channel_end(4);
 return 1;
 }
 o->sent+=(unsigned)n;if(o->sent==320) {o->state=4;control_calls=0;}return 1;
}

/* Fixture issuance/root/L oracles are separate from the storage reply. The
 * production issuer and native construction authority remain unimplemented. */
volatile struct xe_owner_observation executor_owner_observation;
volatile mr_u64 executor_root_oracle=1,executor_lifetime_oracle=1,executor_schedule_oracle;
static unsigned char xo_service[512],xo_jobs[3][1024];
static int xo_boot=-1,xo_slot=-1,xo_active=-1;
static unsigned xo_phase,xo_calls;
static void ci_fail(unsigned,int);
static void ci_state(unsigned,unsigned);
static int xo_guard(unsigned i,int consuming) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;volatile struct xe_owner_job_observation *j=o->jobs+i;mr_u64 now;int status=0;unsigned char current_root[32];
 memset(current_root,'H',32);lt_put64(current_root,executor_root_oracle);
 registration_registry.in_transition=1;++o->root_guard_calls;
 if(mr_monotonic_ns(&now) || now<control_last)status=3;
 else {
  control_last=now;o->last_root=executor_root_oracle;
  if(now>=j->end)status=2;
  else if(registration_control.finished && registration_control.outcome)status=(int)registration_control.outcome;
  else if(registration_registry.closing || registration_registry.poison || o->failed || executor_root_oracle!=j->root || executor_lifetime_oracle!=j->lifetime || j->lifetime!=1 || j->root!=1)status=8;
  else if(j->consumed && memcmp(xo_jobs[i]+192,current_root,32))status=8;
  else if(!consuming && (!j->consumed || !j->attach_sent || !j->local_closed || !j->attached || !j->proceed_sent || !j->result_received || !j->committed))status=8;
 }
 registration_registry.in_transition=0;
 if(!status && !consuming)++j->guarded;
 return status;
}
static int xo_setup(void) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;unsigned char p[512];int fds[16],status,sent=0;unsigned count=0;mr_u64 start;
 if(mr_monotonic_ns(&start))return 3;
 xe_context(xo_service,startup_context,start,horizon);o->phase=1;
 status=xe_message(p,xo_service,1,0,0,0,0,0);if(!status)status=xe_send(pair[0],p,512,0,0,&control_last,lt_u64(xo_service+264),&sent);if(sent)o->spawn_sent=1;if(status)return status;
 status=xe_receive(pair[0],p,xo_service,CB_KIND(2),fds,&count,&control_last,lt_u64(xo_service+264));if(status)return status;
 xo_boot=fds[0];o->boot_fd=(unsigned)xo_boot;o->offered=1;if(!cb_socket(xo_boot,5))return 5;
 status=xe_receive(pair[0],p,xo_service,CB_KIND(3),fds,&count,&control_last,lt_u64(xo_service+264));if(status)return status;o->closed=1;
 status=xe_receive(xo_boot,p,xo_service,CB_KIND(4),fds,&count,&control_last,lt_u64(xo_service+264));if(status)return status;o->scrubbed=1;
 status=xe_message(p,xo_service,5,0,0,0,0,0);if(!status)status=xe_send(xo_boot,p,512,0,0,&control_last,lt_u64(xo_service+264),&sent);if(sent)o->armed=1;if(status)return status;
 status=xe_receive(xo_boot,p,xo_service,CB_KIND(6),fds,&count,&control_last,lt_u64(xo_service+264));if(status)return status;
 o->ready=1;o->phase=2;return 0;
}
static int xo_begin(unsigned i,mr_u64 start,mr_u64 end) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;volatile struct xe_owner_job_observation *j=o->jobs+i;
 static const char *const leaves[3]={"slot-1","slot-2","slot-3"};unsigned char q[512];union {mr_u64 align;unsigned char bytes[144];} st;int status;
 if(i>=3 || !o->ready || xo_active>=0 || i!=o->consumed || o->failed)return 8;
 j->ordinal=i+1;j->start=start;j->end=end;j->root=executor_root_oracle;j->lifetime=executor_lifetime_oracle;
 status=xo_guard(i,1);if(status)return status;
 /* Consumption is a local serializer transition before any open or transfer. */
 registration_registry.in_transition=1;j->consumed=1;++o->consumed;registration_registry.in_transition=0;
 xo_active=(int)i;o->active=i+1;xo_phase=1;xo_calls=0;j->phase=1;
 xo_slot=(int)lt_raw(257,directory,(long)leaves[i],0xb0000,0,0,0);if(xo_slot<0)return 6;
 o->slot_fd=j->slot_fd=(unsigned)xo_slot;memset(&st,0,sizeof st);if(lt_raw(5,xo_slot,(long)&st,0,0,0,0) || (lt_u32(st.bytes+24)&0xf000)!=0x4000)return 5;
 xq_fixture(q,xo_service,i+1,lt_u64(st.bytes),lt_u64(st.bytes+8),start,horizon);xj_fixture(xo_jobs[i],xo_service,q);
 return lt_clock(&control_last,end);
}
static void xo_fail(int status) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;int i=xo_active;
 if(!lt_close(&xo_slot))status=7;
 o->failed=(unsigned)status;concurrency_observation.stop_new=1;
 if(i>=0) {o->jobs[i].status=(unsigned)status;o->jobs[i].phase=5;if(i<2)ci_fail((unsigned)i,status);}
 if(!concurrency_observation.overall)concurrency_observation.overall=(unsigned)status;
 xo_active=-1;xo_phase=0;o->active=0;
}
static int xo_step(int ready) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;volatile struct xe_owner_job_observation *j;unsigned char p[1024];unsigned count=0,bytes=0,wanted=0;int status,sent=0,fds[16];unsigned i;
 if(xo_active<0)return 0;
 i=(unsigned)xo_active;j=o->jobs+i;
 status=lt_clock(&control_last,j->end);
 if(!status && registration_control.finished && registration_control.outcome)status=(int)registration_control.outcome;
 if(!status && (registration_registry.closing || registration_registry.poison))status=8;
 if(status) {xo_fail(status);return 1;}
 if(!ready && (xo_phase==2 || xo_phase==4))return 0;
 if(xo_calls++>=32) {xo_fail(4);return 1;}
 ++o->call_count;
 if(xo_phase==1 || xo_phase==3) {
  status=xo_guard(i,1);if(status) {xo_fail(status);return 1;}
  if(xo_phase==3 && (!j->attached || !j->local_closed)) {xo_fail(8);return 1;}
  xj_message(p,xo_jobs[i],xo_phase==1 ? 1 : 3,0,0,0);
  status=xe_send_once(xo_boot,p,1024,&xo_slot,xo_phase==1 ? 1 : 0,&control_last,j->end,&sent);
  if(sent) {
   if(xo_phase==1) {j->attach_sent=1;if(lt_close(&xo_slot))j->local_closed=1;else status=7;}
   else j->proceed_sent=1;
   ++xo_phase;xo_calls=0;j->phase=xo_phase;
  }
 } else {
  status=xe_raw_once(xo_boot,p,1024,&bytes,fds,&count,&control_last,j->end);
  if(!status) {
   status=xj_validate(p,bytes,xo_jobs[i],CB_KIND(xo_phase==2 ? 2 : 4),&wanted,control_last);
   if(!status && count)status=5;
   if(!lt_dispose(fds,count))status=7;
   if(!status && xo_phase==2) {j->attached=1;xo_phase=3;xo_calls=0;j->phase=3;}
   else if(!status) {
    j->result_received=1;status=(int)lt_u32(p+20);
    if(!status && lt_u64(p+376)==63)j->committed=1;
    if(!status)status=xo_guard(i,0);
    if(!status) {++o->completed;j->phase=5;xo_active=-1;o->active=0;xo_phase=0;if(i<2)ci_state(i,CI_SPAWN);}
   }
  }
 }
 if(status==LT_EMPTY || status==JI_AGAIN)return 0;
 if(status)xo_fail(status);
 return 1;
}
static int xo_finish(void) {
 volatile struct xe_owner_observation *o=&executor_owner_observation;unsigned char p[512];int status=0,sent=0,fds[16];unsigned count=0,turns=0;
 o->phase=3;
 if(!lt_close(&xo_slot))o->failed=7;
 if(!o->spawn_sent)return 1;
 if(o->ready && xo_boot>=0) {
  status=xe_message(p,xo_service,7,0,0,0,0,0);if(!status)status=xe_send(xo_boot,p,512,0,0,&control_last,horizon,&sent);if(sent)o->stop_sent=1;
 }
 if(!controller_owner_observation.terminal_received)goto done;
 status=xe_message(p,xo_service,9,0,0,0,0,0);if(!status)status=xe_send(pair[0],p,512,0,0,&control_last,horizon,&sent);if(sent)o->collect_sent=1;if(status)goto done;
 while(turns++<32 && (!o->terminal_received || (!o->report_received && xo_boot>=0))) {
  struct lt_poll polls[2]={{o->terminal_received ? -1 : pair[0],1,0},{o->report_received ? -1 : xo_boot,1,0}};struct lt_time timeout;mr_u64 left;long n;
  status=lt_clock(&control_last,horizon);if(status)break;left=horizon-control_last;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);
  n=lt_raw(271,(long)polls,2,(long)&timeout,0,0,0);if(n==-4)continue;if(n<0) {status=4;break;}
  if(polls[1].returned && xo_boot>=0 && !o->report_received) {
   /* A late job record can precede REPORT; it cannot reopen admission. */
   unsigned char pending[1024];unsigned bytes=0,wanted=0;
   int got=xe_raw_once(xo_boot,pending,1024,&bytes,fds,&count,&control_last,horizon);
   if(!got && bytes==1024 && !memcmp(pending,"MRXJ0001",8)) {if(!o->failed)o->failed=8;if(!lt_dispose(fds,count))o->failed=7;continue;}
   if(!got)got=xe_validate(pending,bytes,xo_service,CB_KIND(8),&wanted);
   if(!got && count)got=5;
   if(!lt_dispose(fds,count))got=7;
   if(!got) {o->report_received=1;o->report_status=lt_u32(pending+20);o->report_bits=lt_u64(pending+352);if(o->report_status && !o->failed)o->failed=o->report_status;}
   else {if(!o->failed)o->failed=(unsigned)got;if(!lt_close(&xo_boot))o->failed=7;}
  }
  if(polls[0].returned && !o->terminal_received) {
   status=xe_receive(pair[0],p,xo_service,CB_KIND(10),fds,&count,&control_last,horizon);if(status)break;
   o->terminal_received=1;o->terminal_status=lt_u32(p+20);o->wait_status=lt_u64(p+360);o->terminal_bits=lt_u64(p+352);if(o->terminal_status && !o->failed)o->failed=o->terminal_status;
  }
 }
 done:
 if(status && !o->failed)o->failed=(unsigned)status;
 if(!lt_close(&xo_boot))o->failed=7;
 o->phase=4;o->finished=1;return o->terminal_received!=0;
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
 if(mr_monotonic_ns(&j->last)) {ci_fail(i,3);
 return 3;
 }
 v->base.start=j->last;ji_envelope(j->envelope,i,j->last,horizon);v->base.end=lt_end(j->envelope);
 if(i<2) {
  unsigned k;for(k=0;k<5;++k)memcpy(j->envelope+208+k*32,registration_request+(k==0 ? 96 : k==1 ? 32 : 128+(k-2)*32),32);
  memcpy(retained_requests[i],j->envelope+128,256);
 }
 ci_state(i,0);
 {int result=ri_transition(RI_RESERVE,i,j->last,v->base.end,&j->last,i<2 && registration_grant_oracle[i]==1);if(result) {ci_fail(i,result);return result;}}
 {int result=xo_begin(i,v->base.start,v->base.end);if(result) {xo_fail(result);ci_fail(i,result);return result;}}
 return 0;
}
static int ci_control(void) {
 unsigned char p[448];int f[16],status;unsigned count=0,family=0,i,k;struct ci_job *j;volatile struct ji_job_observation *o;
 status=ji_receive_once(pair[0],p,f,&count,&family,&control_last,horizon,JI_OWNER_CLEANUP);
 if(status==LT_EMPTY || status==JI_AGAIN)return 0;
 if(status) {ci_poison((unsigned)(status==LT_EOF ? 4 : status),1);
 return 1;
 }
 for(i=0;i<concurrency_observation.jobs_started;++i)if(!memcmp(p,jobs[i].envelope,384))break;
 if(family!=448 || i==concurrency_observation.jobs_started) {lt_dispose(f,count);
 ci_poison(8,1);
 return 1;
 }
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
 if(k==2) {j->f[4]=f[0];
 o->offered=1;
 o->child_pid=lt_u32(p+392);
 }
 else if(k==11) {
  j->f[7]=f[0];o->handle_received=1;
  if(lt_u32(p+392)!=o->child_pid || !ji_pidfd_shape(j->f[7])) {ci_poison(5,0);
  return 1;
  }
 } else o->closed=1;
 ++j->receipt;return 1;
invalid:
 if(!lt_dispose(f,count))ci_poison(7,1);
 else ci_poison(8,1);
 return 1;
}
static int ci_finish(unsigned i) {
 struct ci_job *j=jobs+i;volatile struct ci_job_observation *v=&concurrency_observation.jobs[i];volatile struct ji_job_observation *o=&v->base;int status;long n;unsigned char byte;
 if(o->terminal && o->terminal_outcome!=10 && j->f[6]>=0) {
  if(j->f[3]>=0) {o->close_attempts|=8;
  if(lt_close(j->f+3))o->closed_fds|=8;
  else o->cleanup=7;
  }
  status=lt_clock(&j->last,horizon);
  if(!status) {n=lt_raw(0,j->f[6],(long)&byte,1,0,0,0);
  status=n==0 ? lt_clock(&j->last,horizon) : 4;
  if(!status)v->lifetime_eof=1;
  }
  if(status)o->cleanup=(unsigned)status;
 }
 ji_close_job(j->f,o);
 if(i<2 && registration_registry.cells[i].consumed && !registration_registry.cells[i].retired && !o->cleanup && (!j->spawned || (o->terminal && o->terminal_outcome!=10)) && (j->preparation.step<6 || v->lifetime_eof)) {
  int had_keeper=keepers[i]>=0;
  if(!lt_close(keepers+i))o->cleanup=7;
  else {if(had_keeper)registration_control.keeper_closed_mask|=1UL<<i;status=ri_transition(RI_RETIRE,i,o->start,horizon,&j->last,1);if(status)o->cleanup=(unsigned)status;}
 }
 if(mr_monotonic_ns(&j->last)) {if(!o->action)o->action=3;
 }
 else {o->final_now=j->last;if(j->last>=o->end && !o->action)o->action=2;}
 status=o->end && o->final_now>=o->end ? 2 : o->action ? (int)o->action : (int)o->cleanup;
 if(status) {if(!concurrency_observation.overall || status==2)concurrency_observation.overall=(unsigned)status;
 concurrency_observation.stop_new=1;
 }
 ci_state(i,CI_DONE);o->phase=5;
 if(o->cleanup)ci_poison((unsigned)o->cleanup,0);
 return 1;
}
/* One bounded step per ready record; readiness is rebuilt after every turn. */
static int ci_step(unsigned i,int ready) {
 struct ci_job *j=jobs+i;volatile struct ci_job_observation *v=&concurrency_observation.jobs[i];volatile struct ji_job_observation *o=&v->base;
 unsigned char p[448];int f[16],status=0,sent=0;unsigned count=0,family=0,n;
 if(j->state==CI_DONE)return 0;
 if(registration_registry.closing && i<2 && !registration_registry.cells[i].registered && j->state<CI_COLLECT && j->state!=CI_PROCEED) {ci_fail(i,8);
 return 1;
 }
 if(i==1 && j->state==CI_PREPARE && ((j->preparation.step>=2 && registration_schedule_oracle&RI_HOLD_PREPARE_B) || (j->preparation.step>=9 && registration_schedule_oracle&RI_HOLD_FULL_PREPARE_B)))return 0;
 if(j->state<CI_COLLECT) {status=lt_clock(&j->last,o->end);
 if(status) {ci_fail(i,status);
 return 1;
 }}
 if(j->state==CI_SPAWN || j->state==CI_COLLECT) {
  if(j->state==CI_SPAWN && (status=xo_guard(i,0))) {ci_fail(i,status);return 1;}
  if(j->state==CI_SPAWN && i==0 && registration_schedule_oracle&RI_HOLD_SPAWN) {
   if(registration_registry.closing) {ci_fail(i,8);
   return 1;
   }return 0;
  }
  if(j->calls>=32) {ci_poison(4,1);
  return 1;
  }++j->calls;
  status=lt_message(p,j->envelope,j->state==CI_SPAWN ? 1 : 8,0,0,0,0);
  if(!status)status=ji_send_once(pair[0],p,0,0,&j->last,j->state==CI_SPAWN ? o->end : horizon,&sent);
  if(sent) {
   if(j->state==CI_SPAWN) {j->spawned=1;
   ++concurrency_observation.consumed_records;
   ci_state(i,CI_RECEIPTS);
   }
   else {v->collect_sent=1;ci_state(i,CI_TERMINAL);}
  }
  if(status==LT_EMPTY || status==JI_AGAIN)return 0;
  if(status) {if(j->state>=CI_COLLECT)ci_poison((unsigned)status,1);
  else ci_fail(i,status);
  }
  return 1;
 }
 if(j->state==CI_RECEIPTS || j->state==CI_ATTACHED) {
  if(!ready || (j->state==CI_RECEIPTS && !o->closed))return 0;
  if(j->calls++>=32) {ci_fail(i,4);
  return 1;
  }++v->bootstrap_calls;
  status=ji_receive_once(j->f[4],p,f,&count,&family,&j->last,o->end,7);
  if(status==LT_EMPTY || status==JI_AGAIN)return 0;
  if(!status && (family!=448 || memcmp(p,j->envelope,384) || lt_u32(p+384)!=(j->state==CI_RECEIPTS ? 4U : 6U))) {ci_poison(lt_dispose(f,count) ? 8 : 7,0);
  return 1;
  }
  if(status) {if(status==1 || status==5 || status==8)ci_poison((unsigned)status,0);
  else ci_fail(i,status);
  return 1;
  }
  if(j->state==CI_RECEIPTS) {o->scrubbed=1;
  o->phase=2;
  ci_state(i,CI_PREPARE);
  }
  else ci_state(i,CI_PROCEED);
  return 1;
 }
 if(j->state==CI_PREPARE) {
  status=xo_guard(i,0);if(status) {ci_fail(i,status);return 1;}
  static const char *const leaves[3]={"team.lock","team.lock","team.lock"};
  status=ji_prepare_step(directory,leaves[i],keepers+i,j->f,j->envelope,&j->last,o,&j->preparation);v->preparation_steps=j->preparation.step;
  if(status==JI_DONE) {o->phase=3;
  ci_state(i,CI_ATTACH);
  }
  else if(status!=JI_AGAIN && status)ci_fail(i,status);
  return status!=JI_AGAIN;
 }
 if(j->state==CI_ATTACH || j->state==CI_PROCEED) {
  if(j->state==CI_PROCEED && !o->registered) {
   if(i==1 && registration_schedule_oracle&RI_HOLD_B)return 0;
   status=xo_guard(i,0);if(status) {ci_fail(i,status);return 1;}
   status=ri_transition(RI_REGISTER,i,o->start,o->end,&j->last,i<2 && !memcmp(j->envelope+128,retained_requests[i],256));
   if(status)ci_fail(i,status);
   else o->registered=1;
   return 1;
  }
  if(j->calls++>=32) {ci_fail(i,4);
  return 1;
  }++v->bootstrap_calls;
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
 if(j->state==CI_EXIT && ready) {o->exit_observed=1;
 ci_state(i,CI_COLLECT);
 return 1;
 }
 if(j->state==CI_FINISH)return ci_finish(i);
 return 0;
}
static int ci_loop(void) {
 unsigned rotation=0;

 while(concurrency_observation.turns<1024 && !unsafe_control) {
  struct lt_poll polls[10];int owners[10],roles[10],ready[3]={0,0,0},immediate=0,progress=0,controller_ready=0,storage_ready=0;unsigned i,n=1,active=0;mr_u64 now,end=horizon;struct lt_time timeout;long result;
  cb_maybe_proceed();
  if(registration_registry.closing && !control_probe) {ri_transition(RI_RESERVE,2,registration_control.start,registration_control.end,&control_last,1);
  control_probe=1;
  }
  if(!concurrency_observation.jobs_started && (!(registration_schedule_oracle&RI_HOLD_RESERVE) || registration_registry.closing || registration_control.finished))ci_start(0);
  if(!concurrency_observation.stop_new) {
   if(concurrency_observation.jobs_started==1 && concurrency_observation.jobs[0].base.closed)ci_start(1);

  }
  if(executor_owner_observation.completed==2 && executor_owner_observation.consumed==2 && !concurrency_observation.stop_new && !registration_registry.closing) {
   mr_u64 start;int status;
   if(mr_monotonic_ns(&start))xo_fail(3);
   else {status=xo_begin(2,start,horizon<st_add(start,MR_CLIENT_NS) ? horizon : st_add(start,MR_CLIENT_NS));if(status)xo_fail(status);}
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
   if(fd>=0) {if(n==10) {ci_poison(4,1);
   break;
   }polls[n]=(struct lt_poll){fd,(short)events,0};
   owners[n]=(int)i;
   roles[n++]=role;
   }
  }
  if(registration_control.state<5) {
   unsigned state=(unsigned)registration_control.state;int fd=state==1 ? listener : controller;
   if(registration_control.end<end)end=registration_control.end;
   if(state==4)immediate=1;
   else if(fd>=0 && n<10) {polls[n]=(struct lt_poll){fd,state==3 ? 4 : 1,0};owners[n]=-2;roles[n++]=4;}
  }
  if(xo_active>=0) {
   mr_u64 xe_end=executor_owner_observation.jobs[xo_active].end;
   ++active;if(xe_end<end)end=xe_end;
   if(xo_phase==1 || xo_phase==3)immediate=1;
   /* No executor endpoint is polled while its local state cannot act on it. */
   polls[n]=(struct lt_poll){xo_boot,(xo_phase==1 || xo_phase==3) ? 4 : 1,0};owners[n]=-3;roles[n++]=5;
  }
  if((!active && registration_control.finished && !(registration_schedule_oracle&RI_HOLD_FINISH) && concurrency_observation.jobs_started) || unsafe_control)break;
  ++concurrency_observation.turns;
  if(mr_monotonic_ns(&now) || now<control_last) {ci_poison(3,1);
  break;
  }control_last=now;
  if(now>=horizon) {ci_poison(2,1);
  break;
  }
  if(now>=end)immediate=1;
  {mr_u64 left=immediate ? 0 : end-now;if(registration_schedule_oracle && left>10000000UL)left=10000000UL;timeout.sec=(long)(left/MR_CLIENT_NS);timeout.nsec=(long)(left%MR_CLIENT_NS);}
  ++concurrency_observation.poll_calls;if(n>concurrency_observation.peak_poll_roles)concurrency_observation.peak_poll_roles=n;
  result=lt_raw(271,(long)polls,n,(long)&timeout,0,0,0);
  if(result<0 && result!=-4) {ci_poison(4,1);
  break;
  }
  if(result>0) {
   if(polls[0].returned&(1|8|16|32))progress|=ci_control();
   for(i=1;i<n && !unsafe_control;++i)if(polls[i].returned) {
    if(owners[i]==-3) {storage_ready=1;continue;}
    if(owners[i]==-2) {controller_ready=1;
    continue;
    }
    if(polls[i].returned&(8|32) || (roles[i]==3 && !(polls[i].returned&1))) {ci_fail((unsigned)owners[i],4);
    progress=1;
    }
    else ready[owners[i]]=1;
   }
  }
  if(!unsafe_control)progress|=ri_control_step(controller_ready);
  if(!unsafe_control)progress|=xo_step(storage_ready);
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
 if(!st_stack(stack,1,"mercury-pristine-owner",sizeof "mercury-pristine-owner"-1) || !ji_sigchld_default()) {o->overall=1;
 return 65;
 }o->sigchld_ok=1;
 s->action_outcome=(unsigned)startup_once();if(s->action_outcome) {o->overall=s->action_outcome;goto finish;}
 horizon=s->cleanup_end;control_last=s->start;o->phase=2;directory=(int)lt_raw(257,-100,(long)".",0xb0000,0,0,0);
 if(directory<0 || !st_type(directory,0x4000)) {o->overall=6;
 goto finish;
 }o->directory_acquired=1;
 {int status=ri_setup();if(status) {controller_owner_observation.outcome=(unsigned)status;ri_channel_end((unsigned)status);o->overall=(unsigned)status;goto finish;}}
 {int status=xo_setup();if(status) {xo_fail(status);goto finish;}}
 reconciled=ci_loop();
finish:
 if(s->ready && controller_owner_observation.spawn_sent) {
  int control_reconciled=cb_finish_control();
  if(!reconciled && !concurrency_observation.jobs_started && control_reconciled)reconciled=1;
  if(!control_reconciled)reconciled=0;
  if(controller_owner_observation.outcome && !o->overall)o->overall=controller_owner_observation.outcome;
 }
 if(s->ready && executor_owner_observation.spawn_sent) {if(!xo_finish())reconciled=0;if(executor_owner_observation.failed && !o->overall)o->overall=executor_owner_observation.failed;}
 if(!lt_close(&xo_slot))o->cleanup=7;
 if(!lt_close(&xo_boot))o->cleanup=7;
 if(!lt_close(&cb_rpc_child))o->cleanup=7;
 if(!lt_close(&cb_team_fd))o->cleanup=7;
 if(!lt_close(&cb_boot))o->cleanup=7;
 if(!lt_close(&listener))o->cleanup=7;
 if(!lt_close(&controller))o->cleanup=7;
 if(startup_once()==8)s->reentry_refused=1;
 if(!reconciled && s->ready)s->cleanup_outcome=10;
 finish=st_owner_finish(-1,reconciled);if(s->cleanup_outcome)o->cleanup=s->cleanup_outcome;
 for(i=0;i<3;++i)if(!lt_close(keepers+i))o->cleanup=7;
 if(!lt_close(&directory))o->cleanup=7;
 o->phase=3;o->finished=1;return o->overall==2 ? 124 : o->overall || o->cleanup || finish ? 65 : 0;
}
