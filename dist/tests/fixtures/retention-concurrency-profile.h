#ifndef MERCURY_TEST_CONCURRENCY_PROFILE_H
#define MERCURY_TEST_CONCURRENCY_PROFILE_H
#define CI_JOB_BODY 1
#include "retention-integration-profile.h"
enum {CI_SPAWN=1,CI_RECEIPTS,CI_PREPARE,CI_ATTACH,CI_ATTACHED,CI_PROCEED,CI_PEER,CI_EXIT,CI_COLLECT,CI_TERMINAL,CI_FINISH,CI_DONE};
struct ci_job_observation {struct ji_job_observation base;mr_u64 state,collect_sent,lifetime_eof,preparation_steps,peer_calls,bootstrap_calls,control_calls,oracle;};
struct ci_observation {mr_u64 version,phase,jobs_started,overall,cleanup,directory_acquired,sigchld_ok,finished,turns,no_action_turns,poll_calls,peak_poll_roles,poison,stop_new,consumed_records,capacity_refusals;struct ci_job_observation jobs[3];};
struct ci_broker_record {mr_u64 sequence,slot,child,wait_status,terminal_sent,outcome,effects,collected;};
struct ci_broker_observation {mr_u64 version,poison,consumed,live,peak_live,forks,stopped,finished;struct ci_broker_record jobs[3];};
_Static_assert(sizeof(struct ci_observation)==1088 && sizeof(struct ci_broker_observation)==256,"concurrent observation ABI");
#endif
