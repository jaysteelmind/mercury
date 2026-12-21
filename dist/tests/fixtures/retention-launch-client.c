/* Separate test image. Never selected by the normal native build. */
#include "retention-launch-profile.h"
int retention_entry(void) {
 unsigned char envelope[LT_ENV];int roles[4]={3,4,5,6};unsigned i;mr_u64 entered,now;struct mr_io_result result;struct mr_fd_result inventory;int status;
 if(mr_monotonic_ns(&entered))return 67;
 if(lt_roles(roles) || lt_input(3,envelope))return 65;
 if(entered<lt_u64(envelope+112) || mr_monotonic_ns(&now) || now<entered)return 67;
 status=lt_envelope(envelope,now);if(status)return status==2 ? 124 : 65;
 /* The same original budget covers entry inventory, including scanner close.
  * Require the exact set before changing flags or attempting peer exchange. */
 status=mr_broker_check_fds(roles,4,lt_u64(envelope+112),lt_end(envelope),&inventory);
 if(status)return status==MR_FD_TIMEOUT ? 124 : status==MR_FD_CLOCK ? 67 : 65;
 for(i=0;i<4;++i)if(lt_raw(72,roles[i],2,1,0,0,0))return 65;
 status=mr_exchange(4,envelope+128,256,lt_u64(envelope+112),&result);
 if(status)return status==MR_IO_TIMEOUT ? 124 : 64+status;
 return (int)result.reply_status;
}
