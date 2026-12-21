/* Fixed native controller, storage executor and two worker slots; fixture authority only. */
#include "retention-executor-profile.h"
#include "retention-startup-body.h"
#define JI_JOB_BODY 1
#include "retention-job-body.h"

#include "retention-controller-body.h"
volatile struct cb_broker_observation controller_broker_observation;
static unsigned char cb_saved[512];
static int cb_pid=-1,cb_pair[2]={-1,-1},cb_lost;
static void cb_poll_child(int collecting) {
 volatile struct cb_broker_observation *o=&controller_broker_observation;int status=0;long n;
 volatile mr_u64 *calls=collecting ? &o->collect_calls : &o->probe_calls;
 unsigned limit=collecting ? CB_COLLECT_CALLS : CB_PROBE_CALLS;
 if(cb_pid<=0 || cb_lost || o->reaped)return;
 if(*calls>=limit) {o->budget_exhausted|=collecting ? 2UL : 1UL;return;}
 ++*calls;++o->wait_calls;n=lt_raw(61,cb_pid,(long)&status,1,0,0,0);
 if(n==cb_pid) {o->reaped=1;
 o->wait_status=(unsigned)status;
 cb_pid=-1;
 }
 else if(n<0 && n!=-4) {cb_lost=1;o->outcome=10;}
}
static void cb_probe_child(void) {cb_poll_child(0);}
static int cb_wait_child(mr_u64 horizon,int force) {
 volatile struct cb_broker_observation *o=&controller_broker_observation;mr_u64 last=0;int status;
 o->wait_horizon=horizon;if(mr_monotonic_ns(&last))return 3;
 if(!o->wait_start)o->wait_start=last;
 cb_poll_child(1);
 if(force && cb_pid>0 && !cb_lost && !o->reaped) {
  /* The wait itself can consume the remaining time. A signal needs a fresh
   * deadline check after that wait, never its earlier clock sample. */
  status=lt_clock(&last,horizon);
  if(status) {o->wait_last=status==3 ? 0 : last;o->wait_elapsed=status==3 || last<o->wait_start ? 0 : last-o->wait_start;return status==3 ? 3 : 10;}
  o->forced=1;
 lt_raw(62,cb_pid,9,0,0,0,0);
 }
 while(cb_pid>0 && !cb_lost && !o->reaped && o->collect_calls<CB_COLLECT_CALLS) {
  struct lt_time pause;mr_u64 left;long n;
  status=lt_clock(&last,horizon);if(status)break;
  cb_poll_child(1);if(o->reaped || cb_lost)break;
  left=horizon-last;if(left>10000000UL)left=10000000UL;pause.sec=(long)(left/MR_CLIENT_NS);pause.nsec=(long)(left%MR_CLIENT_NS);
  n=lt_raw(271,0,0,(long)&pause,0,0,0);if(n<0 && n!=-4)break;
 }
 if(cb_pid>0 && !cb_lost && !o->reaped && o->collect_calls>=CB_COLLECT_CALLS)o->budget_exhausted|=2;
 if(!mr_monotonic_ns(&last)) {o->wait_last=last;
 o->wait_elapsed=last>=o->wait_start ? last-o->wait_start : 0;
 }
 return cb_lost || (o->fork_created && !o->reaped) ? 10 : 0;
}
static int cb_launch_controller(const unsigned char *startup,mr_u64 *last) {
 volatile struct cb_broker_observation *o=&controller_broker_observation;unsigned char p[512],expected[512];int fds[16],status,sent=0;unsigned count=0;mr_u64 end;struct mr_fd_result inventory;int exact[4]={3,4,-1,-1};
 o->phase=1;
 status=cb_receive(3,p,0,CB_KIND(1),fds,&count,last,lt_u64(startup+160));if(status)return status;
 cb_context(expected,startup,lt_u64(p+256),lt_u64(startup+160));status=cb_validate(p,512,expected,CB_KIND(1),&count);if(status)return status;
 memcpy(cb_saved,p,512);end=lt_u64(p+272);status=lt_clock(last,end);if(status)return status;
 o->consumed=1;o->phase=2;
 status=mr_broker_check_fds(exact,2,*last,end,&inventory);if(status)return st_inventory_outcome(status);
 if(lt_raw(53,1,5|0x80000|0x800,0,(long)cb_pair,0,0))return 6;
 exact[2]=cb_pair[0];exact[3]=cb_pair[1];status=mr_broker_check_fds(exact,4,*last,end,&inventory);if(status)return st_inventory_outcome(status);
 status=lt_clock(last,end);if(status)return status;o->fork_attempted=1;cb_pid=(int)lt_raw(57,0,0,0,0,0,0);
 if(!cb_pid)cb_child(3,4,cb_pair[0],cb_pair[1],cb_saved);
 if(cb_pid<0)return 6;
 o->fork_created=1;
 o->pid=(unsigned)cb_pid;
 if(!lt_close(cb_pair+1))return 7;
 o->child_closed=1;
 status=cb_message(p,cb_saved,2,0,0,0,0);if(!status)status=cb_send(3,p,cb_pair,1,last,end,&sent);if(sent)o->offer_sent=1;if(status)return status;
 if(!lt_close(cb_pair))return 7;
 o->owner_closed=1;
 status=mr_broker_check_fds(exact,2,*last,end,&inventory);if(status)return st_inventory_outcome(status);o->steady_checked=1;
 status=cb_message(p,cb_saved,3,0,0,0,0);if(!status)status=cb_send(3,p,0,0,last,end,&sent);if(sent)o->closed_sent=1;o->phase=3;return status;
}
#include "retention-executor-body.h"
volatile struct cb_broker_observation executor_broker_observation;
static unsigned char xb_saved[512];
static int xb_pid=-1,xb_pair[2]={-1,-1},xb_lost;
static void xb_poll_child(int collecting) {
 volatile struct cb_broker_observation *o=&executor_broker_observation;int status=0;long n;
 volatile mr_u64 *calls=collecting ? &o->collect_calls : &o->probe_calls;
 unsigned limit=collecting ? XE_COLLECT_CALLS : XE_PROBE_CALLS;
 if(xb_pid<=0 || xb_lost || o->reaped)return;
 if(*calls>=limit) {o->budget_exhausted|=collecting ? 2UL : 1UL;return;}
 ++*calls;++o->wait_calls;n=lt_raw(61,xb_pid,(long)&status,1,0,0,0);
 if(n==xb_pid) {o->reaped=1;
 o->wait_status=(unsigned)status;
 xb_pid=-1;
 }
 else if(n<0 && n!=-4) {xb_lost=1;o->outcome=10;}
}
static void xb_probe_child(void) {xb_poll_child(0);}
static int xb_wait_child(mr_u64 horizon,int force) {
 volatile struct cb_broker_observation *o=&executor_broker_observation;mr_u64 last=0;int status;
 o->wait_horizon=horizon;if(mr_monotonic_ns(&last))return 3;
 if(!o->wait_start)o->wait_start=last;
 xb_poll_child(1);
 if(force && xb_pid>0 && !xb_lost && !o->reaped) {
  /* The wait itself can consume the remaining time. A signal needs a fresh
   * deadline check after that wait, never its earlier clock sample. */
  status=lt_clock(&last,horizon);
  if(status) {o->wait_last=status==3 ? 0 : last;o->wait_elapsed=status==3 || last<o->wait_start ? 0 : last-o->wait_start;return status==3 ? 3 : 10;}
  o->forced=1;
 lt_raw(62,xb_pid,9,0,0,0,0);
 }
 while(xb_pid>0 && !xb_lost && !o->reaped && o->collect_calls<XE_COLLECT_CALLS) {
  struct lt_time pause;mr_u64 left;long n;
  status=lt_clock(&last,horizon);if(status)break;
  xb_poll_child(1);if(o->reaped || xb_lost)break;
  left=horizon-last;if(left>10000000UL)left=10000000UL;pause.sec=(long)(left/MR_CLIENT_NS);pause.nsec=(long)(left%MR_CLIENT_NS);
  n=lt_raw(271,0,0,(long)&pause,0,0,0);if(n<0 && n!=-4)break;
 }
 if(xb_pid>0 && !xb_lost && !o->reaped && o->collect_calls>=XE_COLLECT_CALLS)o->budget_exhausted|=2;
 if(!mr_monotonic_ns(&last)) {o->wait_last=last;
 o->wait_elapsed=last>=o->wait_start ? last-o->wait_start : 0;
 }
 return xb_lost || (o->fork_created && !o->reaped) ? 10 : 0;
}
static int xb_launch_executor(const unsigned char *startup,mr_u64 *last) {
 volatile struct cb_broker_observation *o=&executor_broker_observation;unsigned char p[512],expected[512];int fds[16],status,sent=0;unsigned count=0;mr_u64 end;struct mr_fd_result inventory;int exact[4]={3,4,-1,-1};
 o->phase=1;
 status=xe_receive(3,p,0,CB_KIND(1),fds,&count,last,lt_u64(startup+160));if(status)return status;
 xe_context(expected,startup,lt_u64(p+256),lt_u64(startup+160));status=xe_validate(p,512,expected,CB_KIND(1),&count);if(status)return status;
 memcpy(xb_saved,p,512);end=lt_u64(p+264);status=lt_clock(last,end);if(status)return status;
 o->consumed=1;o->phase=2;
 status=mr_broker_check_fds(exact,2,*last,end,&inventory);if(status)return st_inventory_outcome(status);
 if(lt_raw(53,1,5|0x80000|0x800,0,(long)xb_pair,0,0))return 6;
 exact[2]=xb_pair[0];exact[3]=xb_pair[1];status=mr_broker_check_fds(exact,4,*last,end,&inventory);if(status)return st_inventory_outcome(status);
 status=lt_clock(last,end);if(status)return status;o->fork_attempted=1;xb_pid=(int)lt_raw(57,0,0,0,0,0,0);
 if(!xb_pid)xe_child(3,4,xb_pair[0],xb_pair[1],xb_saved);
 if(xb_pid<0)return 6;
 o->fork_created=1;
 o->pid=(unsigned)xb_pid;
 if(!lt_close(xb_pair+1))return 7;
 o->child_closed=1;
 status=xe_message(p,xb_saved,2,0,0,0,0,0);if(!status)status=xe_send(3,p,512,xb_pair,1,last,end,&sent);if(sent)o->offer_sent=1;if(status)return status;
 if(!lt_close(xb_pair))return 7;
 o->owner_closed=1;
 status=mr_broker_check_fds(exact,2,*last,end,&inventory);if(status)return st_inventory_outcome(status);o->steady_checked=1;
 status=xe_message(p,xb_saved,3,0,0,0,0,0);if(!status)status=xe_send(3,p,512,0,0,last,end,&sent);if(sent)o->closed_sent=1;o->phase=3;return status;
}
static int xb_terminal(mr_u64 *last,mr_u64 horizon) {
 volatile struct cb_broker_observation *o=&executor_broker_observation;unsigned char p[512];int status,sent=0,out;mr_u64 bits;
 o->collect_received=1;status=xb_wait_child(horizon,0);out=status ? status : (int)o->outcome;
 if(!out && (!o->fork_created || !o->reaped))out=10;
 if(!out && o->wait_status)out=o->wait_status==124*256 ? 2 : 9;
 if(!out && o->forced)out=9;
 o->outcome=(unsigned)out;bits=(o->fork_created ? 1UL : 0)|(o->reaped ? 2UL : 0)|(o->forced ? 4UL : 0);
 if(mr_monotonic_ns(last))return 3;
 status=xe_message(p,xb_saved,10,(unsigned)out,0,bits,o->reaped ? o->wait_status : 0,*last);if(!status)status=xe_send(3,p,512,0,0,last,horizon,&sent);if(sent)o->finished=1;return status;
}
static int cb_broker_receive(unsigned char *p,int *fds,unsigned *count,unsigned *family,mr_u64 *last,mr_u64 horizon) {
 unsigned calls=0,bytes=0,wanted=0;int status;
 while(calls<32) {
  cb_probe_child();xb_probe_child();++calls;status=xe_raw_once(3,p,512,&bytes,fds,count,last,horizon);
  if(status==JI_AGAIN)continue;
  if(status==LT_EMPTY) {status=lt_wait(3,1,last,horizon,&calls);
  if(status)return status;
  continue;
  }
  if(status)return status;
  if(bytes==512 && !memcmp(p,"MRXE0001",8)) {status=xe_validate(p,bytes,xb_saved,CB_KIND(9),&wanted);*family=513;}
  else if(bytes==512 && !memcmp(p,"MRCB0001",8)) {status=cb_validate(p,bytes,cb_saved,CB_KIND(9),&wanted);
  *family=512;
  }
  else status=ji_packet_check(p,bytes,6,family,&wanted);
  if(!status && wanted!=*count)status=5;
  if(status) {if(!lt_dispose(fds,*count))status=7;
  *count=0;
  }
  return status;
 }
 return 4;
}
static int cb_terminal(mr_u64 *last,mr_u64 horizon) {
 volatile struct cb_broker_observation *o=&controller_broker_observation;unsigned char p[512];int status,sent=0,out;mr_u64 bits;
 o->collect_received=1;status=cb_wait_child(horizon,0);out=status ? status : (int)o->outcome;
 if(!out && (!o->fork_created || !o->reaped))out=10;
 if(!out && o->wait_status)out=o->wait_status==124*256 ? 2 : 9;
 if(!out && o->forced)out=9;
 o->outcome=(unsigned)out;bits=(o->fork_created ? 1UL : 0)|(o->reaped ? 2UL : 0)|(o->forced ? 4UL : 0);
 if(mr_monotonic_ns(last))return 3;
 status=cb_message(p,cb_saved,10,(unsigned)out,bits,o->reaped ? o->wait_status : 0,*last);if(!status)status=cb_send(3,p,0,0,last,horizon,&sent);if(sent)o->finished=1;return status;
}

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
  if(collect(pid,horizon,&status)) {records[i].launch.child=-1;
  records[i].launch.bits|=64;
  concurrency_broker_observation.jobs[i].collected=1;
  concurrency_broker_observation.jobs[i].wait_status=(unsigned)status;
  }
  else {records[i].launch.outcome=10;concurrency_broker_observation.poison=1;}
  ci_sync(i);
 }
}
static int ci_run(const unsigned char *context,mr_u64 last) {
 volatile struct ci_broker_observation *o=&concurrency_broker_observation;unsigned char packet[512],reply[448];int fds[16],status=0;unsigned count=0,family=0,next=1,i;mr_u64 minimum=st_ready_time,horizon=st_u64(context+160);
 o->version=1;
 status=cb_launch_controller(context,&last);if(status) {
  controller_broker_observation.outcome=(unsigned)status;
  {int a=lt_close(cb_pair),b=lt_close(cb_pair+1);if(!a || !b)controller_broker_observation.outcome=7;}
  if(!controller_broker_observation.consumed)return status;
 }

 if(status)return status;
 status=xb_launch_executor(context,&last);
 if(status) {executor_broker_observation.outcome=(unsigned)status;lt_close(xb_pair);lt_close(xb_pair+1);cb_wait_child(horizon,1);xb_wait_child(horizon,1);return status;}
 for(;;) {
  unsigned k;int sent=0;status=cb_broker_receive(packet,fds,&count,&family,&last,horizon);if(status)break;
  if(family==513) {
   if(!controller_broker_observation.finished || executor_broker_observation.finished) {status=8;break;}
   for(i=0;i<3;++i)if(records[i].used && !records[i].terminal)break;
   if(i!=3) {status=8;break;}
   status=xb_terminal(&last,horizon);if(status)break;continue;
  }
  if(family==512) {
   if(controller_broker_observation.finished) {status=8;
   break;
   }
   for(i=0;i<3;++i)if(records[i].used && !records[i].terminal)break;
   if(i!=3) {status=8;
   break;
   }
   status=cb_terminal(&last,horizon);if(status)break;continue;
  }
  if(family==320) {
   if(!controller_broker_observation.finished || !executor_broker_observation.finished) {status=8;
   break;
   }

   if(memcmp(packet,context,256) || st_u32(packet+256)!=2 || o->poison) {status=8;
   break;
   }
   for(i=0;i<3;++i)if(records[i].used && !records[i].terminal)break;
   if(i!=3) {status=8;
   break;
   }
   startup_broker_observation.stop_received=1;startup_broker_observation.stage=5;o->stopped=1;
   status=ji_receive(3,packet,fds,&count,&family,&last,horizon,0,6);
   if(status==LT_EMPTY)status=0;
   else {lt_dispose(fds,count);
   if(!status)status=8;
   }
   break;
  }
  if(!controller_broker_observation.closed_sent || !executor_broker_observation.closed_sent || controller_broker_observation.finished || executor_broker_observation.finished) {status=8;
  break;
  }
  k=lt_u32(packet+384);
  if(k==1) {
   struct ci_record *r;mr_u64 start=lt_u64(packet+112),end=lt_end(packet);int slot=-1;
   if(cb_lost || xb_lost || executor_broker_observation.reaped) {status=10;break;}
   if(o->poison || next>3 || lt_u64(packet+120)!=next || memcmp(packet+16,context+16,32) || memcmp(packet+80,context+112,32)) {status=8;
   break;
   }
   for(i=0;i<next-1;++i)if(!memcmp(packet+48,records[i].envelope+48,32))break;
   if(i!=next-1) {status=8;
   break;
   }
   r=records+next-1;r->used=1;r->slot=-1;r->launch.child=-1;r->launch.pair[0]=r->launch.pair[1]=r->launch.handle=-1;memcpy(r->envelope,packet,384);++o->consumed;++next;
   if(mr_monotonic_ns(&last))r->launch.outcome=3;
   else r->launch.outcome=lt_envelope(packet,last);
   if(!r->launch.outcome && (start<minimum || start>last || lt_u64(packet+368)>horizon || end>horizon))r->launch.outcome=1;
   minimum=start;
   if(!r->launch.outcome) {
    struct mr_fd_result inventory;int expected[2]={3,4};
    for(i=0;i<2;++i)if(slots[i]<0) {slot=(int)i;break;}
    if(slot<0)r->launch.outcome=6;
    else {
     r->slot=slot;slots[slot]=(int)(next-2);++o->live;if(o->live>o->peak_live)o->peak_live=o->live;
     status=mr_broker_check_fds(expected,2,start,end,&inventory);
     if(status) {r->launch.outcome=status==MR_FD_TIMEOUT ? 2 : status==MR_FD_CLOCK ? 3 : status==MR_FD_CLOSE ? 7 : 5;
     r->launch.poison=1;
     }
     else r->launch.outcome=lt_launch_job(3,4,r->envelope,&last,&r->launch);
     if(r->launch.child>0)++o->forks;
    }
   }
   if(r->launch.outcome && lt_refuse_job(3,r->envelope,&last,horizon,&r->launch))r->launch.poison=1;
   ci_sync(next-2);
   if(r->launch.poison) {status=r->launch.outcome ? r->launch.outcome : 10;
   o->poison=1;
   break;
   }
   continue;
  }
  if(k==8) {
   struct ci_record *r;int pid,reaped,wait_status=0,term;
   for(i=0;i<3;++i)if(records[i].used && !memcmp(packet,records[i].envelope,384))break;
   if(i==3 || records[i].terminal) {status=8;
   break;
   }
   r=records+i;pid=r->launch.child;reaped=collect(pid,horizon,&wait_status);term=r->launch.outcome;
   if(reaped && pid>0) {r->launch.bits|=64;
   r->launch.child=-1;
   o->jobs[i].collected=1;
   o->jobs[i].wait_status=(unsigned)wait_status;
   }
   if(!reaped) {term=10;
   o->poison=1;
   ci_cleanup(horizon);
   }
   else if(!term && wait_status)term=wait_status==124*256 ? 2 : 9;
   if(!term)term=lt_clock(&last,lt_end(r->envelope));
   r->launch.outcome=term;status=lt_message(reply,r->envelope,9,(unsigned)term,pid>0 ? pid : 0,reaped && pid>0 ? (unsigned)wait_status : 0,r->launch.bits);
   if(!status)status=lt_send(3,reply,0,0,&last,horizon,&sent);
   if(sent)o->jobs[i].terminal_sent=1;
   ci_sync(i);
   if(status || !reaped) {o->poison=1;
   if(!status)status=10;
   break;
   }
   r->terminal=1;
   if(r->slot>=0) {slots[r->slot]=-1;
   --o->live;
   }
   continue;
  }
  status=8;break;
 }
 if(status) {o->poison=1;
 ci_cleanup(horizon);
 if(cb_wait_child(horizon,1))controller_broker_observation.outcome=10;
 if(xb_wait_child(horizon,1))executor_broker_observation.outcome=10;
 }o->finished=1;
 return status==LT_EOF ? 4 : status;
}
int startup_entry(const mr_u64 *stack) {
 unsigned char context[256];mr_u64 last=0;int status,reportable=0;
 if(!ji_sigchld_default())return 65;
 status=st_broker_begin(stack,context,&last,&reportable);if(status) {if(!reportable)return status;return st_broker_report(context,&last);}
 status=ci_run(context,last);if(status)startup_broker_observation.outcome=(unsigned)(status<=10 ? status : 10);
 return st_broker_report(context,&last);
}
