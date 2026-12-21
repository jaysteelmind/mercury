/* Legacy timing entry oracle; shared native job body. */
#include "retention-job-body.h"
int retention_entry(void) {
 unsigned char config[80];mr_size offset=0;int ctl,image,original[2];mr_u64 last,watchdog;struct mr_fd_result inventory;
 while(offset<sizeof config) {long n=lt_raw(0,0,(long)(config+offset),sizeof config-offset,0,0,0);if(n<=0)return 90;offset+=(mr_size)n;}
 ctl=(int)lt_u32(config);image=(int)lt_u32(config+4);watchdog=lt_u64(config+72);
 if(ctl<3 || image<3 || ctl==image)return 90;
 {int fd=0;if(!lt_close(&fd))return 90;fd=1;if(!lt_close(&fd))return 90;fd=2;if(!lt_close(&fd))return 90;}
 if(lt_raw(72,ctl,2,1,0,0,0) || lt_raw(72,image,2,1,0,0,0) || mr_monotonic_ns(&last))return 90;
 original[0]=ctl;original[1]=image;if(mr_broker_check_fds(original,2,last,watchdog,&inventory))return 90;
 return lt_broker_run(ctl,image,config+8,config+40,watchdog,last);
}
