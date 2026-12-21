#ifndef MERCURY_TEST_REGISTRATION_PROFILE_H
#define MERCURY_TEST_REGISTRATION_PROFILE_H
#include "retention-concurrency-profile.h"
/* Fixed disconnected records. No field is production authority. */
enum {RI_RESERVE=1,RI_REGISTER,RI_CLOSE,RI_VALIDATE,RI_RETIRE};
enum {RI_HOLD_B=1,RI_HOLD_A=2,RI_HOLD_FINISH=4,RI_HOLD_RESERVE=8,RI_HOLD_SPAWN=16,RI_HOLD_PEER_B=32,RI_HOLD_PREPARE_B=64,RI_HOLD_FULL_PREPARE_B=128};
struct ri_cell {mr_u64 consumed,registered,retired,denied,start,end;};
struct ri_decision {mr_u64 kind,attempt,sequence,before,after,now,end,result;};
struct ri_registry {mr_u64 closing,poison,count,high_water,overflow,in_transition,consumed_mask,registered_mask;struct ri_cell cells[2];struct ri_decision decisions[32];};
struct ri_control_observation {mr_u64 version,phase,start,end,horizon,listener,accepted,state,bytes,eof,sent,reply_eof,outcome,close_sequence,finished,keeper_closed_mask;};
_Static_assert(sizeof(struct ri_registry)==2208 && sizeof(struct ri_control_observation)==128,"registry fixture ABI");
static inline int ri_request(const unsigned char *p,mr_size bytes,const unsigned char *expected,mr_u64 now) {
 unsigned i;mr_u64 start,end,horizon;
 if(bytes!=320 || memcmp(p,"MRTC0001",8) || lt_u32(p+8)!=320 || lt_u32(p+12)!=1 || lt_u32(p+16)!=1 || lt_u32(p+20) || lt_u64(p+24)!=1)return 8;
 for(i=32;i<256;i+=32)if(!st_nonzero(p+i,32))return 8;
 for(i=280;i<320;++i)if(p[i])return 8;
 if(memcmp(p,expected,280))return 8;
 start=lt_u64(p+256);horizon=lt_u64(p+264);end=lt_u64(p+272);
 if(!start || horizon<=start || end!=(horizon<st_add(start,MR_CLIENT_NS) ? horizon : st_add(start,MR_CLIENT_NS)))return 8;
 if(now<start)return 3;
 return now>=end ? 2 : 0;
}
/* Caller owns serialization and supplies a direct clock sample immediately before
 * this bounded transition. Test codec calls are explicit synthetic-clock probes. */
static inline int ri_decide(volatile struct ri_registry *r,unsigned kind,unsigned i,mr_u64 start,mr_u64 end,mr_u64 now,int valid) {
 volatile struct ri_cell *c=i<2 ? r->cells+i : 0;volatile struct ri_decision *d;mr_u64 before=r->registered_mask;int result=0;
 if(r->count>=32) {r->overflow=1;r->poison=1;return 4;}
 if(r->poison)result=4;
 else if(now<start)result=3;
 else if(now>=end)result=2;
 else if(!valid)result=8;
 else if(kind==RI_RESERVE) {
  if(!c || r->closing || c->consumed)result=8;
  else {c->consumed=1;c->start=start;c->end=end;r->consumed_mask|=1UL<<i;}
 } else if(kind==RI_REGISTER) {
  if(!c || !c->consumed || c->registered || c->retired || c->denied || r->closing || c->start!=start || c->end!=end)result=8;
  else {c->registered=1;r->registered_mask|=1UL<<i;}
 } else if(kind==RI_CLOSE) {
  if(i!=2 || r->closing)result=8;else r->closing=1;
 } else if(kind==RI_VALIDATE) {
  if(!c || !c->registered || c->retired || c->start!=start || c->end!=end)result=8;
 } else if(kind==RI_RETIRE) {
  if(!c || !c->consumed || c->retired)result=8;else {c->retired=1;r->registered_mask&=~(1UL<<i);}
 } else result=8;
 if(result && kind==RI_REGISTER && c && c->consumed && !c->registered)c->denied=1;
 d=r->decisions+r->count;d->kind=kind;d->attempt=i;d->sequence=r->count+1;d->before=before;d->after=r->registered_mask;d->now=now;d->end=end;d->result=(unsigned)result;
 ++r->count;if(r->count>r->high_water)r->high_water=r->count;
 return result;
}
#endif
