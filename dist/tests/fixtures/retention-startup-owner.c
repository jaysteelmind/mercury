/* Separate fixed pristine startup fixture. */
#define ST_OWNER_BODY 1
#include "retention-startup-body.h"
int startup_entry(const mr_u64 *stack) {
 volatile struct owner_observation *o=&startup_owner_observation;
 int keeper=-1;
 o->owner_inventory=o->broker_inventory=ST_UNKNOWN;o->child_pid=o->owner_ctl=o->broker_ctl=-1;
 if(!st_stack(stack,1,"mercury-pristine-owner",sizeof "mercury-pristine-owner"-1)) {o->action_outcome=1;return 65;}
 o->action_outcome=(unsigned)startup_once();
 /* A fixture-only keeper exists only after successful startup, never as a
  * failure repair. Its cwd is the harness's disposable directory. */
 if(o->ready && !o->action_outcome) {
  keeper=(int)st_raw(257,-100,(long)"startup-keeper",0x80000|0x40,0600,0,0);
  if(keeper>=0 && st_raw(73,keeper,1|4,0,0,0,0)) {st_close(&keeper);keeper=-1;}
 }
 if(startup_once()==8)o->reentry_refused=1;
 return st_owner_finish(keeper,1);
}
