/* Joined test-only broker. No installed entry or production grants. */
#include "retention-integration-profile.h"
#include "retention-startup-body.h"
#define JI_JOB_BODY 1
#include "retention-job-body.h"
int startup_entry(const mr_u64 *stack) {
 volatile struct broker_observation *o=&startup_broker_observation;unsigned char context[256];mr_u64 last=0;int status,reportable=0;
 if(!ji_sigchld_default())return 65;
 status=st_broker_begin(stack,context,&last,&reportable);
 if(status) {if(!reportable)return status;return st_broker_report(context,&last);}
 status=lt_broker_run(3,4,context+16,context+112,o->cleanup_end,last,context,st_ready_time);
 if(status)o->outcome=(unsigned)(status>=90 && status<=100 ? status-90 : 10);
 else if(!o->stop_received)o->outcome=8;
 return st_broker_report(context,&last);
}
