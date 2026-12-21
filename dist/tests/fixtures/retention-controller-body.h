#ifndef MERCURY_TEST_CONTROLLER_BODY_H
#define MERCURY_TEST_CONTROLLER_BODY_H
/* Fixed child entry in the selected broker image. No packet-selected execution. */
volatile struct cb_child_observation controller_child_observation;
static int cb_rpc(int fd,const unsigned char *context,mr_u64 *last) {
 volatile struct cb_child_observation *o=&controller_child_observation;
 unsigned char request[320],reply[321];unsigned calls=0,bytes=0;int status;long n;
 memcpy(request,context,280);memcpy(request,"MRTC0001",8);lt_put32(request+8,320);lt_put32(request+16,1);lt_put32(request+20,0);memset(request+280,0,40);
 while(o->request_bytes<320 && calls<32) {
  status=lt_clock(last,o->end);if(status)return status;++calls;++o->io_calls;
  n=lt_raw(44,fd,(long)(request+o->request_bytes),320-o->request_bytes,64|16384,0,0);
  if(n==-4)continue;
  if(n==-11) {status=lt_wait(fd,4,last,o->end,&calls);
  if(status)return status;
  continue;
  }
  if(n<=0)return 4;
  o->request_bytes+=(mr_u64)n;
 }
 if(o->request_bytes!=320)return 4;
 o->request_sent=1;
 status=lt_clock(last,o->end);if(status)return status;
 if(lt_raw(48,fd,1,0,0,0,0))return 4;
 calls=0;
 while(calls<32) {
  union {mr_u64 align;unsigned char bytes[80];} ancillary;struct lt_iov iov={reply+bytes,sizeof reply-bytes};struct lt_msg msg;int fds[16],bad;unsigned count=0;
  status=lt_clock(last,o->end);if(status)return status;
  memset(&msg,0,sizeof msg);memset(&ancillary,0,sizeof ancillary);msg.iov=&iov;msg.iov_count=1;msg.control=ancillary.bytes;msg.control_size=sizeof ancillary;
  ++calls;++o->io_calls;n=lt_raw(47,fd,(long)&msg,64|0x40000000,0,0,0);
  if(n==-4)continue;
  if(n==-11) {status=lt_wait(fd,1,last,o->end,&calls);
  if(status)return status;
  continue;
  }
  if(n<0)return 4;
  bad=ji_ancillary(ancillary.bytes,msg.control_size,fds,&count);if(count || msg.flags&~0x40000000U)bad=bad ? bad : 5;
  if(!lt_dispose(fds,count))bad=7;
  if(bad)return bad;
  if(n) {bytes+=(unsigned)n;
  o->reply_bytes=bytes;
  if(bytes>320)return 8;
  continue;
  }
  o->reply_eof=1;break;
 }
 status=lt_clock(last,o->end);if(status)return status;
 if(!o->reply_eof || bytes!=320 || memcmp(reply,"MRTD0001",8) || memcmp(reply+8,request+8,12) || memcmp(reply+24,request+24,256) || lt_u32(reply+20) || !lt_u64(reply+280) || lt_u64(reply+288)&~3UL || lt_u64(reply+296)&~3UL || lt_u64(reply+288)&~lt_u64(reply+296) || lt_u64(reply+304)!=1 || lt_u64(reply+312))return 8;
 o->ack=1;o->closing=1;return 0;
}
static int cb_ex_wait(int fd,mr_u64 *last) {
 volatile struct cb_child_observation *o=&controller_child_observation;int status;long n;
 while(o->ex_attempts<1024) {
  struct lt_time pause;mr_u64 left;
  status=lt_clock(last,o->horizon);if(status)return status;
  if(!o->first_ex_at)o->first_ex_at=*last;
  ++o->ex_attempts;n=lt_raw(73,fd,2|4,0,0,0,0);
  if(n==0) {o->ex_acquired=1;
  status=lt_clock(last,o->horizon);
  o->acquired_at=*last;
  if(!status)o->ex_timely=1;
  return status;
  }
  if(n!=-11 && n!=-4)return 4;
  if(n==-11)++o->ex_refused;
  status=lt_clock(last,o->horizon);if(status)return status;left=o->horizon-*last;if(left>10000000UL)left=10000000UL;
  pause.sec=(long)(left/MR_CLIENT_NS);pause.nsec=(long)(left%MR_CLIENT_NS);n=lt_raw(271,0,0,(long)&pause,0,0,0);if(n<0 && n!=-4)return 4;
 }
 return 4;
}
static __attribute__((noreturn)) void cb_child(int ctl,int image,int owner,int boot,const unsigned char *initial) {
 volatile struct cb_child_observation *o=&controller_child_observation;
 unsigned char context[512],p[512];int fds[16],rpc=-1,team=-1,sent=0,status=0;unsigned count=0;mr_u64 last=lt_u64(initial+256),bits=0;struct mr_fd_result inventory;
 memcpy(context,initial,512);o->phase=1;o->start=last;o->end=lt_u64(initial+272);o->horizon=lt_u64(initial+264);o->boot_fd=(unsigned)boot;
 /* Audit the retained image and bootstrap pair with the accepted two-role
  * scanner, then close the image. No FD creation occurs before SCRUB. */
 {int a=lt_close(&ctl),c=lt_close(&owner);if(!a || !c) {status=7;goto done;}}
 {int exact[2]={boot,image};status=mr_broker_check_fds(exact,2,o->start,o->end,&inventory);}
 {int closed=lt_close(&image);if(status)status=st_inventory_outcome(status);if(!closed)status=7;}
 if(status)goto done;
 if(!cb_socket(boot,5)) {status=5;
 goto done;
 }o->scrubbed=1;
 status=cb_message(p,context,4,0,0,0,0);if(!status)status=cb_send(boot,p,0,0,&last,o->end,&sent);if(status)goto done;
 o->phase=2;status=cb_receive(boot,p,context,CB_KIND(5),fds,&count,&last,o->end);if(status)goto done;
 rpc=fds[0];team=fds[1];o->rpc_fd=(unsigned)rpc;o->team_fd=(unsigned)team;
 if(!cb_socket(rpc,1) || !cb_team(team,p)) {status=5;
 goto done;
 }
 memcpy(context,p,512);o->attached=1;
 status=cb_message(p,context,6,0,0,0,0);if(!status)status=cb_send(boot,p,0,0,&last,o->end,&sent);if(status)goto done;
 o->phase=3;status=cb_receive(boot,p,context,CB_KIND(7),fds,&count,&last,o->end);if(status)goto done;
 o->proceeded=1;o->proceed_at=last;o->margin=o->end-last;
 o->phase=4;status=cb_rpc(rpc,context,&last);
 if(!lt_close(&rpc))status=7;
 if(status)goto done;
 o->phase=5;status=cb_ex_wait(team,&last);
done:
 {int a=lt_close(&ctl),b=lt_close(&image),c=lt_close(&owner);if(!a || !b || !c)status=7;}
 {int a=lt_close(&rpc),b=lt_close(&team);if(!a || !b)status=7;else if(o->ex_acquired)o->ex_closed=1;}
 o->outcome=(unsigned)status;o->phase=6;
 if(!mr_monotonic_ns(&last))o->final_now=last;
 bits=(o->request_sent ? 1UL : 0)|(o->ack ? 2UL : 0)|(o->closing ? 4UL : 0)|(o->ex_acquired ? 8UL : 0)|(o->ex_timely ? 16UL : 0)|(o->ex_closed ? 32UL : 0);
 /* A pre-attachment failure cannot manufacture a team-bound result. */
 if(o->attached && last<o->horizon) {
  int report;sent=0;
  report=cb_message(p,context,8,(unsigned)status,bits,0,last);
  if(!report)report=cb_send(boot,p,0,0,&last,o->horizon,&sent);
  if(sent)o->result_sent=1;
  if(report && !status)status=report;
 }
 if(!lt_close(&boot))status=7;
 o->outcome=(unsigned)status;
 o->phase=7;
 lt_exit(status==2 ? 124 : status ? 65 : 0);
}
#endif
