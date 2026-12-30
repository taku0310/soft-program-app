/* SPDX-License-Identifier: Apache-2.0 */
#include "test_proc.h"

#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

void pause_ms(int ms) {
    const struct timespec ts = { .tv_sec = ms / 1000,
                                 .tv_nsec = (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

void write_file(const char *path, const char *text) {
    FILE *f = fopen(path, "w");
    if (!f || fputs(text, f) < 0 || fclose(f) != 0) {
        fprintf(stderr, "FATAL: cannot write %s\n", path);
        exit(EXIT_FAILURE);
    }
}

void clear_settings(void) {
    for (char **e = environ; *e;) {
        char name[256];
        const size_t n = strcspn(*e, "=");
        if (strncmp(*e, "SOFTPLC_", 8) != 0 || n >= sizeof(name)) { e++; continue; }
        memcpy(name, *e, n);
        name[n] = '\0';
        unsetenv(name);
        e = environ;   /* unsetenv() moved the rest */
    }
}

pid_t start_process(char *const argv[], const process_opts_t *o) {
    const pid_t pid = fork();
    if (pid < 0) { perror("fork"); exit(EXIT_FAILURE); }
    if (pid == 0) {
        prctl(PR_SET_PDEATHSIG, o->orphan_sig);
        clear_settings();
        for (char *const *e = o->env; e && *e; ++e) putenv(*e);
        if (o->in_fd > 0 && dup2(o->in_fd, STDIN_FILENO) < 0) _exit(127);
        if (o->in_fd > 0) dup2(o->in_fd, STDIN_FILENO);
        if (o->out_fd >= 0) dup2(o->out_fd, STDOUT_FILENO);
        const int fd = open(o->err_path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
        if (fd >= 0) dup2(fd, STDERR_FILENO);
        execv(argv[0], argv);
        _exit(127);
    }
    return pid;
}

int wait_process(pid_t pid) {
    int status = 0;
    for (int ms = 0; ms < HANG_MS; ms += 5) {
        if (waitpid(pid, &status, WNOHANG) == pid) {
            return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
        }
        pause_ms(5);
    }
    kill(pid, SIGKILL);
    waitpid(pid, &status, 0);
    return -1;
}

int stop_process(pid_t pid) {
    kill(pid, SIGTERM);
    return wait_process(pid);
}
