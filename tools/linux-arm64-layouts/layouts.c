// Copyright 2026 Open Rattle contributors
// SPDX-License-Identifier: Apache-2.0
// The size of each struct that a call without code for ARM64 passes, and where its fields are.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <linux/capability.h>
#include <linux/ioprio.h>
#include <linux/landlock.h>
#include <linux/lsm.h>
#include <linux/mman.h>
#include <linux/mount.h>
#include <linux/mqueue.h>
#include <linux/msg.h>
#include <linux/openat2.h>
#include <linux/quota.h>
#include <linux/resource.h>
#include <linux/sched/types.h>
#include <linux/sem.h>
#include <linux/times.h>
#include <linux/timex.h>
#include <linux/utime.h>
#include <asm/param.h>
#include <asm/unistd.h>

#define SIZE(type) printf("%s: %zu bytes\n", #type, sizeof(type))
#define AT(type, field) printf("  %s at %zu, %zu bytes\n", #field, offsetof(type, field), sizeof(((type *)0)->field))
#define FLAG(name) printf("%s = 0x%x\n", #name, (unsigned)(name))

int main(void) {
    SIZE(struct rusage); AT(struct rusage, ru_maxrss); AT(struct rusage, ru_nivcsw);
    SIZE(struct tms); AT(struct tms, tms_cstime);
    SIZE(struct __kernel_timex); AT(struct __kernel_timex, status); AT(struct __kernel_timex, time); AT(struct __kernel_timex, tai);
    SIZE(struct utimbuf);
    SIZE(struct sched_attr); AT(struct sched_attr, sched_runtime);
    SIZE(struct cachestat_range); SIZE(struct cachestat); AT(struct cachestat, nr_recently_evicted);
    SIZE(struct open_how); AT(struct open_how, mode); AT(struct open_how, resolve);
    SIZE(struct file_handle); AT(struct file_handle, handle_type);
    SIZE(struct semid64_ds); AT(struct semid64_ds, sem_otime); AT(struct semid64_ds, sem_ctime); AT(struct semid64_ds, sem_nsems);
    SIZE(struct msqid64_ds); AT(struct msqid64_ds, msg_stime); AT(struct msqid64_ds, msg_qbytes); AT(struct msqid64_ds, msg_lrpid);
    SIZE(struct ipc64_perm); AT(struct ipc64_perm, mode); AT(struct ipc64_perm, seq);
    SIZE(struct sembuf); AT(struct sembuf, sem_flg);
    SIZE(struct mq_attr); AT(struct mq_attr, mq_curmsgs);
    SIZE(struct landlock_ruleset_attr); SIZE(struct landlock_path_beneath_attr); AT(struct landlock_path_beneath_attr, parent_fd);
    SIZE(struct landlock_net_port_attr);
    SIZE(struct __user_cap_header_struct); SIZE(struct __user_cap_data_struct);
    SIZE(struct lsm_ctx); AT(struct lsm_ctx, ctx_len);
    SIZE(struct statmount); AT(struct statmount, mnt_root); SIZE(struct mnt_id_req);
    SIZE(struct if_dqblk); AT(struct if_dqblk, dqb_valid);
    printf("HZ = %d\n", HZ);
    FLAG(O_CREAT); FLAG(O_EXCL); FLAG(O_NONBLOCK); FLAG(O_CLOEXEC); FLAG(O_DIRECTORY); FLAG(O_NOFOLLOW); FLAG(O_DIRECT); FLAG(O_TMPFILE);
    FLAG(IPC_NOWAIT); FLAG(IPC_CREAT); FLAG(IPC_STAT); FLAG(GETVAL); FLAG(SETVAL);
#define NUMBER(name) fprintf(stderr, "%s %d\n", #name, __NR_##name)
    NUMBER(getxattr); NUMBER(fremovexattr); NUMBER(times); NUMBER(clock_settime); NUMBER(settimeofday); NUMBER(adjtimex);
    NUMBER(clock_adjtime); NUMBER(sched_getattr); NUMBER(getcpu); NUMBER(ioprio_get); NUMBER(fadvise64); NUMBER(readahead);
    NUMBER(sync_file_range); NUMBER(openat2); NUMBER(name_to_handle_at); NUMBER(mknodat); NUMBER(msgget); NUMBER(semctl);
    NUMBER(mq_open); NUMBER(capget); NUMBER(keyctl); NUMBER(quotactl); NUMBER(syslog); NUMBER(kcmp); NUMBER(landlock_add_rule);
}
