#ifndef MERCURY_TEST_EXECUTOR_BODY_H
#define MERCURY_TEST_EXECUTOR_BODY_H
/* Fixed child in the selected broker image; no exec, fork or role selector. */
volatile struct xe_child_observation executor_child_observation;
static int xs_slot=-1,xs_claim=-1;
static unsigned char xs_job[1024],xs_input[512];
static volatile struct xe_job_observation *xs_current;
static int xs_clock(mr_u64 end) {
 volatile struct xe_child_observation *o=&executor_child_observation;mr_u64 now;++o->clock_reads;
 if(mr_monotonic_ns(&now) || now<o->last)return 3;
 o->last=now;return now>=end ? 2 : 0;
}
static int xs_close(int *fd,unsigned role) {
 volatile struct xe_child_observation *o=&executor_child_observation;volatile struct xe_job_observation *j=xs_current;int old=*fd;long n;
 if(old<0)return 1;
 *fd=-1;++o->close_calls;
 if(j && role==1) {j->claim_close_attempt=1;j->storage|=32;}
 if(j && role==2) {j->slot_close_attempt=1;j->local|=4;}
 n=lt_raw(3,old,0,0,0,0,0);
 if(n) {if(j && (role==1 || role==2)) {j->status=7;j->raw_error=(mr_u64)n;}return 0;}
 if(j && role==1) {j->claim_closed=1;j->storage|=64;}
 if(j && role==2) {j->slot_closed=1;j->local|=8;}
 return 1;
}
static int xs_prepare(int boot,const unsigned char *context) {
 union {mr_u64 align;unsigned char bytes[144];} st;union {mr_u64 align;unsigned char bytes[120];} fs;
 unsigned char expected[512];volatile struct xe_child_observation *o=&executor_child_observation;volatile struct xe_job_observation *j=xs_current;
 int exact[2]={boot,xs_slot},status;long flags;struct mr_fd_result inventory;
 if(memcmp(xs_job+32,context+32,96) || memcmp(xs_job+128,context+224,32) || lt_u64(xs_job+360)>o->service_end)return 8;
 flags=lt_raw(72,xs_slot,1,0,0,0,0);if(flags<0 || !(flags&1))return 5;
 flags=lt_raw(72,xs_slot,3,0,0,0,0);if(flags<0 || (flags&3)!=0 || !(flags&0x10000))return 5;
 memset(&st,0,sizeof st);if(lt_raw(5,xs_slot,(long)&st,0,0,0,0) || (lt_u32(st.bytes+24)&0xf000)!=0x4000)return 5;
 memcpy(xs_input,xs_job+512,512);
 xq_fixture(expected,context,lt_u64(xs_job+24),lt_u64(st.bytes),lt_u64(st.bytes+8),lt_u64(xs_job+352),lt_u64(xs_job+360));
 status=xq_validate(xs_input,512,expected,o->last,lt_u64(st.bytes),lt_u64(st.bytes+8));if(status)return status;
 j->input_valid=1;j->local|=2;
 memset(&fs,0,sizeof fs);if(lt_raw(138,xs_slot,(long)&fs,0,0,0,0))return 5;
 j->filesystem=lt_u64(fs.bytes);if(!pc_fs(j->filesystem))return 4;
 /* next-job-ready asserts known closes only. Every attachment, including after
  * success, must pass this exact two-role audit before the first create. */
 ++o->scan_count;status=mr_broker_check_fds(exact,2,j->start,j->end,&inventory);j->scan_status=(unsigned)status;
 if(status)return st_inventory_outcome(status);
 return xs_clock(j->end);
}
static int xs_claim_once(void) {
 volatile struct xe_child_observation *o=&executor_child_observation;volatile struct xe_job_observation *j=xs_current;long n;int status;
 o->phase=5;status=xs_clock(j->end);if(status)return status;
 j->storage|=1;++j->create_calls;if(!o->first_create_at)o->first_create_at=o->last;
 n=lt_raw(257,xs_slot,(long)"claim",PC_CREATE_FLAGS,0600,0,0);
 if(n<0) {j->raw_error=(mr_u64)n;return n==-17 ? 9 : n==-4 ? 10 : 6;}
 xs_claim=(int)n;o->claim_fd=(unsigned)n;j->storage|=2;
 o->phase=6;
 while(j->written<512 && j->write_calls<32) {
  status=xs_clock(j->end);if(status)return status;++j->write_calls;
  n=lt_raw(1,xs_claim,(long)(xs_input+j->written),512-j->written,0,0,0);
  if(n==-4)continue;
  if(n<=0 || n>(long)(512-j->written)) {j->raw_error=n<0 ? (mr_u64)n : 0;return 8;}
  j->written+=(mr_u64)n;if(j->written==512)j->storage|=4;
  status=xs_clock(j->end);if(status)return status;
 }
 if(j->written!=512)return 8;
 o->phase=7;status=xs_clock(j->end);if(status)return status;
 ++j->file_sync_calls;n=lt_raw(74,xs_claim,0,0,0,0,0);
 if(n) {j->raw_error=(mr_u64)n;return 10;}j->storage|=8;
 o->phase=8;status=xs_clock(j->end);if(status)return status;
 ++j->dir_sync_calls;n=lt_raw(74,xs_slot,0,0,0,0,0);
 if(n) {j->raw_error=(mr_u64)n;return 10;}j->storage|=16;
 return xs_clock(j->end);
}
static void xs_result(unsigned char *p) {
 volatile struct xe_job_observation *j=xs_current;
 memset(p,0,128);memcpy(p,"MRXR0001",8);lt_put32(p+8,128);lt_put32(p+12,1);lt_put32(p+16,(unsigned)j->status);lt_put32(p+20,(unsigned)j->storage);lt_put64(p+24,j->filesystem);
 memcpy(p+32,xs_input+128,32);memcpy(p+64,xs_input+256,32);lt_put64(p+96,j->end);lt_put64(p+104,j->completion);lt_put64(p+112,j->written);lt_put32(p+120,(unsigned)j->raw_error);
}
static int xs_receive(int boot,unsigned char *p,unsigned *bytes,int *fds,unsigned *count,mr_u64 end) {
 volatile struct xe_child_observation *o=&executor_child_observation;unsigned calls=0;int status;mr_u64 last=o->last;
 while(calls<32) {
  ++calls;++o->recv_calls;if(xs_current)++xs_current->recv_calls;
  status=xe_raw_once(boot,p,1024,bytes,fds,count,&last,end);o->last=last;
  if(status==JI_AGAIN)continue;
  if(status==LT_EMPTY) {status=lt_wait(boot,1,&last,end,&calls);o->last=last;if(status)return status;continue;}return status;
 }
 return 4;
}
static int xs_send(int boot,const unsigned char *p,unsigned bytes,mr_u64 end,int *sent) {
 volatile struct xe_child_observation *o=&executor_child_observation;mr_u64 last=o->last;int status;unsigned calls=0;*sent=0;
 while(calls<32) {
  ++calls;++o->send_calls;if(xs_current)++xs_current->send_calls;
  status=xe_send_once(boot,p,bytes,0,0,&last,end,sent);o->last=last;
  if(status==JI_AGAIN)continue;
  if(status==LT_EMPTY) {status=lt_wait(boot,4,&last,end,&calls);o->last=last;if(status)return status;continue;}
  return status;
 }
 return 4;
}
static __attribute__((noreturn)) void xe_child(int ctl,int image,int owner,int boot,const unsigned char *initial) {
 volatile struct xe_child_observation *o=&executor_child_observation;unsigned char context[512],p[1024],result[128];
 int fds[16],status=0,sent=0;unsigned count=0,bytes=0,wanted=0;struct mr_fd_result inventory;mr_u64 last;
 memcpy(context,initial,512);o->phase=1;o->start=o->last=lt_u64(initial+256);o->startup_end=lt_u64(initial+264);o->service_end=lt_u64(initial+272);o->boot_fd=(unsigned)boot;
 {int a=xs_close(&ctl,0),b=xs_close(&owner,0);if(!a || !b) {status=7;goto done;}}
 {int exact[2]={boot,image};status=mr_broker_check_fds(exact,2,o->start,o->startup_end,&inventory);if(status)status=st_inventory_outcome(status);}
 if(!xs_close(&image,0))status=7;
 if(status)goto done;
 if(!cb_socket(boot,5)) {status=5;goto done;}
 status=xe_message(p,context,4,0,0,0,0,0);if(!status)status=xs_send(boot,p,512,o->startup_end,&sent);if(status)goto done;
 o->phase=2;last=o->last;status=xe_receive(boot,p,context,CB_KIND(5),fds,&count,&last,o->startup_end);o->last=last;if(status)goto done;
 o->armed=1;status=xe_message(p,context,6,0,0,0,0,0);if(!status)status=xs_send(boot,p,512,o->startup_end,&sent);if(status)goto done;o->ready=1;
 for(;;) {
  o->phase=3;xs_current=0;status=xs_receive(boot,p,&bytes,fds,&count,o->service_end);if(status)break;
  if(bytes==512 && !memcmp(p,"MRXE0001",8)) {
   status=xe_validate(p,bytes,context,CB_KIND(7),&wanted);if(count)status=5;
   if(!lt_dispose(fds,count))status=7;
   if(!status)o->stopped=1;
   break;
  }
  status=xj_validate(p,bytes,0,CB_KIND(1),&wanted,o->last);
  if(!status && count!=wanted)status=5;
  if(!status && (lt_u64(p+24)<=o->ordinal || o->accepted>=3))status=8;
  if(status) {if(!lt_dispose(fds,count))status=7;break;}
  memcpy(xs_job,p,1024);xs_slot=fds[0];o->slot_fd=(unsigned)xs_slot;
  xs_current=o->jobs+o->accepted++;xs_current->ordinal=o->ordinal=lt_u64(p+24);xs_current->local=1;xs_current->start=lt_u64(p+352);xs_current->end=lt_u64(p+368);
  status=xs_prepare(boot,context);if(status)goto job_done;
  xj_message(p,xs_job,2,0,3,0);status=xs_send(boot,p,1024,xs_current->end,&sent);if(status)goto job_done;
  o->phase=4;status=xs_receive(boot,p,&bytes,fds,&count,xs_current->end);if(status)goto job_done;
  if(bytes==512 && !memcmp(p,"MRXE0001",8)) {
   status=xe_validate(p,bytes,context,CB_KIND(7),&wanted);if(!status && count)status=5;
   if(!lt_dispose(fds,count))status=7;
   if(!status) {o->stopped=1;status=10;}goto job_done;
  }
  status=xj_validate(p,bytes,xs_job,CB_KIND(3),&wanted,o->last);if(!status && count)status=5;
  if(!lt_dispose(fds,count))status=7;
  if(status)goto job_done;
  xs_current->proceeded=1;status=xs_claim_once();xs_current->local|=16;
 job_done:
  xs_current->status=(unsigned)status;o->phase=9;
  {int a=xs_close(&xs_claim,1),b=xs_close(&xs_slot,2);if(!a || !b)status=7;}
  {int clock=xs_clock(xs_current->end);if(clock && status!=7 && status!=10)status=clock;}
  xs_current->status=(unsigned)status;xs_current->completion=o->last;
  if(!status) {
   /* Commit precedes the RESULT send. Later expiry cannot reverse this local
    * transition; the owner must still reject receipt after the original end. */
   xs_current->local|=32;xs_current->committed=1;++o->completed;o->final_commit_at=o->last;
  }
  o->phase=10;
  if(xs_current->input_valid && status!=3) {
   int transport;xs_result(result);xj_message(p,xs_job,4,(unsigned)status,xs_current->local,result);
   transport=xs_send(boot,p,1024,status ? o->service_end : xs_current->end,&sent);if(sent)++o->result_sent;
   if(transport && !status)status=transport;
  }
  if(status)break;
 }
 done:
 {int a=xs_close(&xs_claim,1),b=xs_close(&xs_slot,2),c=xs_close(&ctl,0),d=xs_close(&image,0),e=xs_close(&owner,0);if(!a || !b || !c || !d || !e)status=7;}
 o->status=(unsigned)status;o->phase=11;
 if(mr_monotonic_ns(&last) || last<o->last) {last=0;status=3;}
 if(last && last<o->service_end) {
  mr_u64 bits=(o->armed ? 1UL : 0)|(o->stopped ? 2UL : 0)|(o->accepted!=o->completed ? 4UL : 0);
  int report=xe_message(p,context,8,(unsigned)status,o->ordinal,bits,0,last);o->last=last;
  if(!report)report=xs_send(boot,p,512,o->service_end,&sent);
  if(sent)o->report_sent=1;
  if(report && !status)status=report;
 }
 if(!xs_close(&boot,0))status=7;
 o->status=(unsigned)status;o->phase=12;
 lt_exit(status==2 ? 124 : status ? 65 : 0);
}
#endif
