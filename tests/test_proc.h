/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file test_proc.h
 * @brief Running this project's executables from a test, and ending them.
 *
 * Nothing here expects a process to be quick: HANG_MS only ends a test that
 * would otherwise never finish.
 */
#ifndef SOFTPLC_TEST_PROC_H
#define SOFTPLC_TEST_PROC_H

#include <sys/types.h>

#define HANG_MS 30000

void pause_ms(int ms);

/** Exits if it cannot. */
void write_file(const char *path, const char *text);

/** Settings of whoever runs the suite must not reach what is under test. */
void clear_settings(void);

typedef struct {
    char *const *env;         /* "KEY=value" on top of no SOFTPLC_ settings; may be NULL */
    int          in_fd;       /* its stdin, or 0 to share the test's */
    int          out_fd;      /* its stdout, or -1 to share the test's */
    const char  *err_path;    /* file for its stderr */
    int          orphan_sig;  /* what it gets if the test itself dies */
} process_opts_t;

pid_t start_process(char *const argv[], const process_opts_t *o);

/** The exit code, or -1 if it had to be killed or died of a signal. */
int wait_process(pid_t pid);

/** SIGTERM, then as wait_process(). */
int stop_process(pid_t pid);

#endif /* SOFTPLC_TEST_PROC_H */
