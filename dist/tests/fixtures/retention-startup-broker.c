/* Separate fixed startup broker fixture. */
#include "retention-startup-body.h"
int startup_entry(const mr_u64 *stack) {
 volatile struct broker_observation *o=&startup_broker_observation;unsigned char context[256],packet[320];int fds[16],status,reportable=0;unsigned count=0;mr_u64 last=0;
 status=st_broker_begin(stack,context,&last,&reportable);if(status) {if(!reportable)return status;goto report;}
 status=st_receive(3,packet,fds,&count,&last,o->cleanup_end,1);
 if(status) {o->outcome=(unsigned)(status==ST_EOF ? 4 : status);goto report;}
 if(st_u32(packet+256)!=2 || memcmp(packet,context,256)) {o->outcome=8;goto report;}
 o->stop_received=1;o->stage=5;
 status=st_receive(3,packet,fds,&count,&last,o->cleanup_end,0);
 if(status!=ST_EMPTY) {st_dispose(fds,count);o->outcome=(unsigned)(status==ST_EOF ? 4 : status ? status : 8);}
report:
 return st_broker_report(context,&last);
}
