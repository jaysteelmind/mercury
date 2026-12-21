#ifndef MERCURY_TEST_OWNER_JOB_H
#define MERCURY_TEST_OWNER_JOB_H
/* Shared fixed preparation and known-close mechanics. No authority callback. */
static inline void ji_close_job(int *fds,volatile struct ji_job_observation *o) {
 unsigned i;for(i=0;i<8;++i)if(fds[i]>=0) {
  int good;o->close_attempts|=1UL<<i;if(i==7)o->handle_close_attempted=1;
  good=lt_close(fds+i);if(good) {o->closed_fds|=1UL<<i;if(i==7)o->handle_closed=1;}else o->cleanup=7;
 }
}
static inline void ji_envelope(unsigned char *e,unsigned index,mr_u64 start,mr_u64 horizon) {
 unsigned i;memset(e,0,384);memcpy(e,"MRTL0001",8);lt_put32(e+8,384);lt_put32(e+12,1);memcpy(e+16,startup_context+16,32);memset(e+48,(int)index+1,32);memcpy(e+80,startup_context+112,32);lt_put64(e+112,start);lt_put64(e+120,index+1);
 memcpy(e+128,"MRCV0001",8);lt_put32(e+136,256);lt_put32(e+140,1);for(i=0;i<7;++i)memset(e+144+i*32,(int)(i+index+1),32);
 lt_put64(e+368,horizon);lt_put64(e+376,st_add(start,MR_CLIENT_NS));
}
struct ji_preparation {unsigned step,calls;mr_size offset;};
static inline int ji_prepare_step(int directory,const char *leaf,int *keeper,int *f,const unsigned char *e,mr_u64 *last,volatile struct ji_job_observation *o,struct ji_preparation *s) {
 int v[2],status;long n;status=lt_clock(last,o->end);if(status)return status;
 switch(s->step) {
 case 0:o->resources_attempted=1;*keeper=(int)lt_raw(257,directory,(long)leaf,0xa0040,0600,0,0);if(*keeper<0)return 6;break;
 case 1:if(lt_raw(73,*keeper,1|4,0,0,0,0))return 6;break;
 case 2:f[2]=(int)lt_raw(257,directory,(long)leaf,0xa0000,0,0,0);if(f[2]<0)return 6;break;
 case 3:if(lt_raw(73,f[2],1|4,0,0,0,0))return 6;break;
 case 4:if(lt_raw(53,1,1|0x80000|0x800,0,(long)v,0,0))return 6;f[1]=v[0];f[5]=v[1];o->server_fd=(unsigned)f[5];break;
 case 5:if(lt_raw(293,(long)v,0x80000|0x800,0,0,0,0))return 6;f[6]=v[0];f[3]=v[1];o->lifetime_fd=(unsigned)f[6];break;
 case 6:f[0]=(int)lt_raw(319,(long)"joined-input",1|2|8,0,0,0,0);o->input_fd=(unsigned)f[0];if(f[0]<0)return 6;break;
 case 7:
  if(s->calls++>=32)return 4;
  n=lt_raw(1,f[0],(long)(e+s->offset),384-s->offset,0,0,0);if(n==-4)return JI_AGAIN;if(n<=0)return 6;s->offset+=(mr_size)n;if(s->offset!=384)return 0;break;
 case 8:if(lt_raw(72,f[0],1033,15,0,0,0))return 6;break;
 default:o->resources_ready=1;return JI_DONE;
 }
 ++s->step;return 0;
}
static inline int ji_prepare(int directory,const char *leaf,int *keeper,int *f,const unsigned char *e,mr_u64 *last,volatile struct ji_job_observation *o) {
 struct ji_preparation s={0,0,0};int status;
 do {status=ji_prepare_step(directory,leaf,keeper,f,e,last,o,&s);}while(!status || status==JI_AGAIN);
 return status==JI_DONE ? 0 : status;
}
#endif
