#ifndef MERCURY_TEST_PREPARATION_COMMIT_H
#define MERCURY_TEST_PREPARATION_COMMIT_H
#include "retention-client.h"
/* Experimental issuer constants. Matching them is not project authority. */
#define PC_CREATE_FLAGS (1|64|128|131072|524288)
#define PC_EXT 0xef53UL
#define PC_TMP 0x01021994UL
#define PC_RAM 0x858458f6UL
static inline mr_u32 pc_u32(const unsigned char *p) {
    return (mr_u32)p[0]|(mr_u32)p[1]<<8|(mr_u32)p[2]<<16|(mr_u32)p[3]<<24;
}
static inline mr_u64 pc_u64(const unsigned char *p) {
    return (mr_u64)pc_u32(p)|(mr_u64)pc_u32(p+4)<<32;
}
static inline void pc_put32(unsigned char *p,mr_u32 n) {
    unsigned i;for(i=0;i<4;++i)p[i]=(unsigned char)(n>>(8*i));
}
static inline void pc_put64(unsigned char *p,mr_u64 n) {
    pc_put32(p,(mr_u32)n);pc_put32(p+4,(mr_u32)(n>>32));
}
static inline int pc_fs(mr_u64 n) {return n==PC_EXT || n==PC_TMP || n==PC_RAM;}
static inline unsigned pc_input(const unsigned char *b,mr_size n,mr_u64 entered,
                                mr_u64 now,mr_u64 dev,mr_u64 ino) {
    unsigned i,j;mr_u64 start,horizon,end;
    if(!b || n!=512 || memcmp(b,"MRPC0001",8) || pc_u32(b+8)!=512 ||
       pc_u32(b+12)!=1 || pc_u32(b+16)!=1 || pc_u32(b+20) || pc_u64(b+24))return 1;
    for(i=0;i<11;++i)for(j=0;j<32;++j)if(b[32+i*32+j]!=17+i)return 1;
    for(i=432;i<464;++i)if(b[i]!='R')return 1;
    for(i=464;i<512;++i)if(b[i])return 1;
    if(!dev || !ino || pc_u64(b+384)!=dev || pc_u64(b+392)!=ino || pc_u64(b+424)!=512)return 1;
    start=pc_u64(b+400);horizon=pc_u64(b+408);end=pc_u64(b+416);
    if(!start || start>~0UL-10*MR_CLIENT_NS || horizon<=start || horizon>start+10*MR_CLIENT_NS ||
       end!=(start+MR_CLIENT_NS<horizon ? start+MR_CLIENT_NS : horizon))return 1;
    if(entered<start || now<entered)return 3;
    return now>=end ? 2 : 0;
}
/* Stable disjoint result/context storage; no parser can grant an operation. */
static inline unsigned pc_result(const unsigned char *b,mr_size n,
                                 const unsigned char *expected,mr_u64 now) {
    mr_u32 status,bits,raw_error;mr_u64 end,at,written,fs;
    if(!b || !expected || n!=128 || memcmp(b,"MRPO0001",8) || pc_u32(b+8)!=128 || pc_u32(b+12)!=1)return 1;
    status=pc_u32(b+16);bits=pc_u32(b+20);fs=pc_u64(b+24);
    end=pc_u64(b+96);at=pc_u64(b+104);written=pc_u64(b+112);raw_error=pc_u32(b+120);
    if(status>10 || bits&~127U || pc_u32(b+124) || (raw_error && raw_error<0xfffff001U))return 1;
    if(memcmp(b+32,expected+160,32) || memcmp(b+64,expected+224,32) || end!=pc_u64(expected+416))return 1;
    if(written>512 || (written && !(bits&2)))return 1;
    if(((bits&2) && !(bits&1)) || ((bits&4) && (!(bits&2) || written!=512)))return 1;
    if(((bits&8) && !(bits&4)) || ((bits&16) && !(bits&8)))return 1;
    if(((bits&32) && !(bits&2)) || ((bits&64) && !(bits&32)))return 1;
    if(at<pc_u64(expected+400) || now<at)return 1;
    if(!status && (bits!=127 || written!=512 || !pc_fs(fs) || raw_error || at>=end || now>=end))return 1;
    return 0;
}
#endif
