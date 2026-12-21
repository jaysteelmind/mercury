#ifndef MERCURY_TEST_STARTUP_BODY_H
#define MERCURY_TEST_STARTUP_BODY_H
/* Shared fixed startup body; selected by the compiled test entry only. */
#include "retention-startup-profile.h"
#ifdef ST_OWNER_BODY
#include "startup-owner-context.h"
struct owner_observation {
 mr_u32 consumed,pair_attempted,pair_created,fork_attempted,fork_created,close_attempted,closed,ready,report,child_collected,reentry_refused,cleanup_forced;
 mr_u32 action_outcome,cleanup_outcome,owner_inventory,broker_inventory;
 int child_pid,wait_status,owner_ctl,broker_ctl;
 mr_u64 start,end,cleanup_end,final_now;
 mr_u32 broker_effects,broker_stage,broker_outcome,phase;
};
_Static_assert(sizeof(struct owner_observation)==128,"fixture observation ABI");
volatile struct owner_observation startup_owner_observation;
static unsigned char startup_context[256];
static int pair[2]={-1,-1},exec_image=3,client_image=4;
static int parent_close(int *fd,unsigned bit) {
 volatile struct owner_observation *o=&startup_owner_observation;
 if(*fd<0)return 1;
 o->close_attempted|=bit;if(!st_close(fd))return 0;o->closed|=bit;return 1;
}
static __attribute__((noreturn)) void stub(int owner,int child,mr_u64 start,mr_u64 end) {
 int old[3]={3,child,4},scratch[3];unsigned i;mr_u64 last=start;int status;char hex[513];
 if(!st_close(&owner))st_exit(125);
 for(i=0;i<3;++i) {
  status=st_clock(&last,end);if(status)st_exit(status==2 ? 124 : 125);
  scratch[i]=(int)st_raw(72,old[i],1030,7,0,0,0);if(scratch[i]<0)st_exit(125);
 }
 for(i=0;i<3;++i)if(!st_close(old+i))st_exit(125);
 for(i=0;i<3;++i) {
  int target=i ? (int)i+2 : 0;status=st_clock(&last,end);if(status)st_exit(status==2 ? 124 : 125);
  if(st_raw(292,scratch[i],target,i ? 0 : 0x80000,0,0,0)!=target || !st_close(scratch+i))st_exit(125);
 }
 st_encode(startup_context,hex);status=st_clock(&last,end);if(status)st_exit(status==2 ? 124 : 125);
 {
  char *args[]={(char *)"mercury-startup-fixture",hex,0};char *env[]={0};
  st_raw(322,0,(long)"",(long)args,(long)env,0x1000,0);
 }
 st_exit(126);
}
static void save_broker(const unsigned char *p) {
 volatile struct owner_observation *o=&startup_owner_observation;
 o->broker_stage=st_u32(p+260);o->broker_outcome=st_u32(p+264);o->broker_inventory=st_u32(p+268);o->broker_effects=(mr_u32)st_u64(p+272);
}
static int startup_once(void) {
 volatile struct owner_observation *o=&startup_owner_observation;
 int expected[4]={3,4,-1,-1},status,fds[16];unsigned count=0;struct mr_fd_result inventory;mr_u64 last;unsigned char packet[320];
 if(o->consumed)return 8;
 o->consumed=1;o->phase=1;
 if(mr_monotonic_ns(&last))return 3;
 o->start=last;o->end=st_add(last,MR_CLIENT_NS);o->cleanup_end=st_add(last,10*MR_CLIENT_NS);
 memset(startup_context,0,sizeof startup_context);memcpy(startup_context,"MRSB0001",8);st_put32(startup_context+8,256);st_put32(startup_context+12,1);memcpy(startup_context+16,startup_identity,128);st_put64(startup_context+144,o->start);st_put64(startup_context+152,o->end);st_put64(startup_context+160,o->cleanup_end);
 if(!st_image(3) || !st_image(4))return 5;
 status=mr_broker_check_fds(expected,2,o->start,o->end,&inventory);o->owner_inventory=(unsigned)status;
 if(status)return st_inventory_outcome(status);
 o->pair_attempted=1;if(st_raw(53,1,5|0x80000|0x800,0,(long)pair,0,0))return 6;
 o->pair_created=1;o->owner_ctl=pair[0];o->broker_ctl=pair[1];o->phase=2;expected[2]=pair[0];expected[3]=pair[1];
 status=mr_broker_check_fds(expected,4,o->start,o->end,&inventory);o->owner_inventory=(unsigned)status;
 if(status)return st_inventory_outcome(status);
 o->fork_attempted=1;o->child_pid=(int)st_raw(57,0,0,0,0,0,0);
 if(!o->child_pid)stub(pair[0],pair[1],o->start,o->end);
 if(o->child_pid<0)return 6;
 o->fork_created=1;o->phase=3;
 {
  int a=parent_close(pair+1,1),b=parent_close(&exec_image,2),c=parent_close(&client_image,4);
  if(!a || !b || !c)return 7;
 }
 status=st_clock(&last,o->end);if(status)return status;
 status=st_receive(pair[0],packet,fds,&count,&last,o->end,1);if(status)return status==ST_EOF ? 9 : status;
 if(memcmp(packet,startup_context,256))return 8;
 save_broker(packet);
 if(st_u32(packet+256)==3) {o->report=1;return o->broker_outcome ? (int)o->broker_outcome : 8;}
 if(st_u32(packet+256)!=1 || st_u64(packet+280)>last)return 8;
 o->ready=1;o->phase=4;return 0;
}
static int collect(int force) {
 volatile struct owner_observation *o=&startup_owner_observation;
 struct st_time brief={0,1000000};unsigned i;mr_u64 now;int status=0;long n;
 if(!o->fork_created)return 1;
 if(force) {o->cleanup_forced=1;st_raw(62,o->child_pid,9,0,0,0,0);}
 for(i=0;i<32;++i) {
  n=st_raw(61,o->child_pid,(long)&status,1,0,0,0);
  if(n==o->child_pid) {o->wait_status=status;o->child_collected=1;return 1;}
  if(n<0 && n!=-4)return -1;
  if(mr_monotonic_ns(&now) || now>=o->cleanup_end)return 0;
  st_raw(271,0,0,(long)&brief,0,0,0);
 }
 return 0;
}
static int st_owner_finish(int keeper,int stop_ready) {
 volatile struct owner_observation *o=&startup_owner_observation;
 int status,sent=0,fds[16];unsigned count=0;mr_u64 last=0;unsigned char packet[320];
 if(stop_ready && o->ready && !o->action_outcome) {
  last=o->start;status=st_message(packet,startup_context,2,0,0,ST_UNKNOWN,0);
  if(!status)status=st_send(pair[0],packet,0,0,&last,o->cleanup_end,&sent);
  if(!status)status=st_receive(pair[0],packet,fds,&count,&last,o->cleanup_end,1);
  if(!status && (memcmp(packet,startup_context,256) || st_u32(packet+256)!=3))status=8;
  if(!status) {o->report=1;save_broker(packet);status=(int)o->broker_outcome;}
  o->cleanup_outcome=(unsigned)(status==ST_EOF ? 9 : status);
 }
 if(o->fork_created) {
  int collected=collect(o->action_outcome || o->cleanup_outcome);
  if(collected==0 && !o->cleanup_forced)collected=collect(1);
  if(collected<=0)o->cleanup_outcome=10;
  else if(o->wait_status && !o->action_outcome && !o->cleanup_outcome)o->cleanup_outcome=9;
 }
 if(o->ready && o->report && o->child_collected && !o->action_outcome && !o->cleanup_outcome) {
  /* Collection closes the sole peer in this fixed fixture. Drain-check only
   * after it: an earlier empty queue cannot rule out a later duplicate. */
  status=st_receive(pair[0],packet,fds,&count,&last,o->cleanup_end,0);
  if(status==ST_EOF)status=st_clock(&last,o->cleanup_end);
  else if(!status)status=8;
  else if(status==ST_EMPTY)status=10;
  o->cleanup_outcome=(unsigned)status;
 }
 {
  int a=parent_close(pair+1,1),b=parent_close(&exec_image,2),c=parent_close(&client_image,4);
  int control_closed=st_close(pair),keeper_closed=st_close(&keeper);
  if(!a || !b || !c || !control_closed || !keeper_closed)o->cleanup_outcome=7;
 }
 if(!mr_monotonic_ns(&last))o->final_now=last;
 o->phase=5;
 return o->action_outcome==2 ? 124 : o->action_outcome || o->cleanup_outcome ? 65 : 0;
}
#else
struct broker_observation {mr_u32 stage,outcome,inventory,effects,ready_sent,stop_received,report_sent,reserved;mr_u64 start,end,cleanup_end,final_now;};
_Static_assert(sizeof(struct broker_observation)==64,"fixture observation ABI");
volatile struct broker_observation startup_broker_observation;
static mr_u64 st_ready_time;
static int st_broker_begin(const mr_u64 *stack,unsigned char *context,mr_u64 *last,int *reportable) {
 volatile struct broker_observation *o=&startup_broker_observation;
 unsigned char packet[320];int expected[2]={3,4},sent=0,status;mr_u64 entered;struct mr_fd_result inventory;
 *reportable=0;
 o->stage=1;o->inventory=ST_UNKNOWN;
 if(mr_monotonic_ns(&entered)) {o->outcome=3;return 67;}
 if(!st_stack(stack,2,"mercury-startup-fixture",sizeof "mercury-startup-fixture"-1) || st_decode(((const char *const *)(stack+1))[1],context) || !st_record_valid(context)) {o->outcome=1;return 65;}
 o->start=st_u64(context+144);o->end=st_u64(context+152);o->cleanup_end=st_u64(context+160);*last=entered;
 if(mr_monotonic_ns(last)) {o->outcome=3;return 67;}
 status=st_record_clock(context,entered,*last);if(status) {o->outcome=(unsigned)status;return status==2 ? 124 : 67;}
 if(!st_channel(3) || !st_image(4)) {o->outcome=5;return 65;}
 *reportable=1;o->stage=2;o->effects=1;status=mr_broker_check_fds(expected,2,o->start,o->end,&inventory);o->inventory=(unsigned)status;
 if(inventory.scan_fd>=0)o->effects|=2;
 if(inventory.close_attempted)o->effects|=4;
 if(inventory.closed)o->effects|=8;
 if(status) {o->outcome=(unsigned)st_inventory_outcome(status);return o->outcome==2 ? 124 : 65;}
 o->effects|=16;o->stage=3;
 if(st_raw(72,3,2,1,0,0,0)) {o->outcome=6;return o->outcome==2 ? 124 : 65;}o->effects|=32;
 if(st_raw(72,4,2,1,0,0,0)) {o->outcome=6;return o->outcome==2 ? 124 : 65;}o->effects|=64;
 o->stage=4;status=st_message(packet,context,1,4,0,0,o->effects);if(!status) {st_ready_time=st_u64(packet+280);status=st_send(3,packet,0,0,last,o->end,&sent);}if(sent)o->ready_sent=1;
 if(status) {o->outcome=(unsigned)status;return o->outcome==2 ? 124 : 65;}
 return 0;
}
static int st_broker_report(const unsigned char *context,mr_u64 *last) {
 volatile struct broker_observation *o=&startup_broker_observation;unsigned char packet[320];int status,sent=0;
 if(o->outcome!=10 && st_record_valid(context)) {
  status=st_message(packet,context,3,o->stage,o->outcome,o->inventory,o->effects);
  if(!status)status=st_send(3,packet,0,0,last,o->cleanup_end,&sent);
  if(sent)o->report_sent=1;
  if(status && !o->outcome)o->outcome=(unsigned)status;
 }
 if(!mr_monotonic_ns(last))o->final_now=*last;
 return o->outcome==2 ? 124 : o->outcome ? 65 : 0;
}
#endif
#endif
