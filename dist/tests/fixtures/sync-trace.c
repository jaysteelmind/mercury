/* 2026-12-10 — protocol_version: 1: agentchange S2d-3 r2 test aid (tests only, never shipped in a launch path).
 * LD_PRELOAD shim: logs fsync/fdatasync/rename to $MTEST_SYNC_TRACE as "op\tpath_a\tpath_b\trc", and makes fsync of the
 * file or directory whose resolved path equals $MTEST_FSYNC_FAIL, or matches the fnmatch(3) pattern $MTEST_FSYNC_FAIL_GLOB, fail
 * with EIO (storage-barrier failure injection). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fnmatch.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static void trace(const char *op, const char *a, const char *b, int rc) {
    const char *p = getenv("MTEST_SYNC_TRACE"); if (!p) return;
    char buf[3 * PATH_MAX]; int n = snprintf(buf, sizeof buf, "%s\t%s\t%s\t%d\n", op, a ? a : "", b ? b : "", rc);
    int fd = open(p, O_WRONLY | O_APPEND | O_CREAT, 0600); if (fd >= 0) { (void)!write(fd, buf, n); close(fd); }
}
static void fdpath(int fd, char *path) {
    char proc[64]; snprintf(proc, sizeof proc, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(proc, path, PATH_MAX - 1); if (n < 0) n = 0; path[n] = 0;
}
static int sync_common(const char *op, int (*real)(int), int fd) {
    char path[PATH_MAX]; fdpath(fd, path);
    const char *f = getenv("MTEST_FSYNC_FAIL");
    const char *g = getenv("MTEST_FSYNC_FAIL_GLOB");
    if ((f && *f && strcmp(f, path) == 0) || (g && *g && fnmatch(g, path, 0) == 0)) { trace(op, path, "injected", -1); errno = EIO; return -1; }
    int r = real(fd); trace(op, path, "", r); return r;
}
int fsync(int fd) { static int (*real)(int); if (!real) real = dlsym(RTLD_NEXT, "fsync"); return sync_common("fsync", real, fd); }
int fdatasync(int fd) { static int (*real)(int); if (!real) real = dlsym(RTLD_NEXT, "fdatasync"); return sync_common("fdatasync", real, fd); }
int rename(const char *a, const char *b) {
    static int (*real)(const char *, const char *); if (!real) real = dlsym(RTLD_NEXT, "rename");
    int r = real(a, b); trace("rename", a, b, r); return r;
}
