/* SPDX-License-Identifier: Apache-2.0 */
/**
 * softplc-watch as a tool sees it: a process whose standard output is lines.
 *
 * What it says about a PLC's life - start, stop, restart, kill - is checked
 * against softplc_watch_fixture, the real core with a program of our own
 * (watch_program/stopper.c). Not against `softplc`: that may hold any program,
 * because other projects run this suite with theirs. What it makes of the
 * contents of a trace is checked against a trace this test writes itself,
 * where every scan happens when the test says so.
 *
 * The suite also runs on slow, busy machines. Waits are for an event and end
 * at HANG_MS. The few statements that are about time are repeated until they
 * hold once: a machine that gets in the way does not do so every time, and a
 * fault does. The numbers of attempts make the first as good as impossible.
 */
#define _GNU_SOURCE   /* pipe2(), F_SETPIPE_SZ */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "softplc/ipc/shm.h"
#include "test_proc.h"
#include "test_util.h"
#include "trace_reader.h"
#include "trace_writer.h"

#define ATTEMPTS      10
#define RATE_ATTEMPTS 30   /* of a second each */

/* The documented exit codes. */
enum { EXIT_OTHER = 1, EXIT_USAGE = 2, EXIT_NO_TRACE = 4, EXIT_INCOMPATIBLE = 5 };

#define WAITING_LINE      "{\"v\":1,\"type\":\"waiting\",\"reason\":\"not_found\"}"
#define STALLED_LINE      "{\"v\":1,\"type\":\"stalled\",\"reason\":\"no_scan\"}"
#define INCOMPATIBLE_LINE "{\"v\":1,\"type\":\"error\",\"reason\":\"incompatible\"}"
#define IO_LINE           "{\"v\":1,\"type\":\"error\",\"reason\":\"io\"}"

static char g_dir[] = "/tmp/softplc-watch-XXXXXX";
static char g_conf[64], g_log[64], g_watch_err[64];
static char g_conf_env[96];
static char g_instance[64];   /* the one watched */
static char g_other[64];      /* a second PLC, which nobody watches */

/* ---- cleaning up, on every way out ---------------------------------------- */

static pid_t g_children[8];

static void remember(pid_t pid) {
    for (size_t k = 0; k < sizeof(g_children) / sizeof(g_children[0]); ++k) {
        if (g_children[k] == 0) { g_children[k] = pid; return; }
    }
    fprintf(stderr, "FATAL: too many children\n");
    kill(pid, SIGKILL);
    exit(EXIT_FAILURE);
}

static void forget(pid_t pid) {
    for (size_t k = 0; k < sizeof(g_children) / sizeof(g_children[0]); ++k) {
        if (g_children[k] == pid) g_children[k] = 0;
    }
}

static void unlink_region(const char *instance) {
    char name[128];
    trace_shm_name(name, sizeof(name), instance);
    shm_unlink(name);
}

static void clean_up(void) {
    for (size_t k = 0; k < sizeof(g_children) / sizeof(g_children[0]); ++k) {
        if (g_children[k] == 0) continue;
        kill(g_children[k], SIGKILL);
        waitpid(g_children[k], NULL, 0);
    }
    unlink_region(g_instance);
    unlink_region(g_other);
    unlink(g_conf);
    unlink(g_log);
    unlink(g_watch_err);
    rmdir(g_dir);
}

static const char *file_text(const char *path) {
    static char text[65536];
    size_t n = 0;
    FILE *f = fopen(path, "r");
    if (f) {
        n = fread(text, 1, sizeof(text) - 1, f);
        fclose(f);
    }
    text[n] = '\0';
    return text;
}

static int64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/* ---- the PLC ------------------------------------------------------------- */

static pid_t start_plc(const char *instance) {
    char name[96];
    snprintf(name, sizeof(name), "SOFTPLC_INSTANCE=%s", instance);
    char *const env[] = { g_conf_env, name,
                          (char[]){ "SOFTPLC_ROLE=none" },
                          (char[]){ "SOFTPLC_CYCLE_US=10000" },
                          (char[]){ "SOFTPLC_TRACE=on" }, NULL };
    char *const argv[] = { (char[]){ FIXTURE_PATH }, NULL };
    /* SIGTERM, so that a PLC left behind still removes its region. */
    const process_opts_t o = { .env = env, .out_fd = -1, .err_path = g_log,
                               .orphan_sig = SIGTERM };
    const pid_t pid = start_process(argv, &o);
    remember(pid);
    return pid;
}

static void stop_plc(pid_t pid) {
    CHECK_EQ_INT(stop_process(pid), 0);
    forget(pid);
}

static void kill_child(pid_t pid) {
    kill(pid, SIGKILL);
    waitpid(pid, NULL, 0);
    forget(pid);
}

/** The trace of @p instance once it has a scan in it. */
static trace_reader_t *wait_trace(const char *instance, trace_state_t *s) {
    trace_reader_t *r = NULL;
    for (int ms = 0; ms < HANG_MS; ms += 5) {
        if (!r && trace_reader_open(&r, instance) != PLC_OK) r = NULL;
        if (r && trace_reader_state(r, s) == PLC_OK) return r;
        pause_ms(5);
    }
    fprintf(stderr, "FATAL: no trace; the PLC's log:\n%s", file_text(g_log));
    exit(EXIT_FAILURE);
}

/** Until the program has stopped, so that every kind of record is there. */
static void wait_stopped(const char *instance) {
    static trace_state_t s;
    trace_reader_t *r = wait_trace(instance, &s);
    for (int ms = 0; ms < HANG_MS && s.diag.state != PLC_DIAG_STOPPED; ms += 5) {
        pause_ms(5);
        trace_reader_state(r, &s);
    }
    CHECK_EQ_INT(s.diag.state, PLC_DIAG_STOPPED);
    trace_reader_close(r);
}

/* ---- the watcher --------------------------------------------------------- */

typedef struct {
    pid_t  pid;
    int    fd;             /* the read end of its standard output */
    size_t len, taken;     /* bytes in buf, and those of the line last returned */
    char   buf[1 << 20];   /* the longest line, a full hello, is a tenth of it */
} watch_t;

static watch_t g_w;
static int     g_watch_stdin;   /* for the next one; 0 shares the test's */

/** @p a and @p b are its arguments, either may be NULL. */
static watch_t *start_watch(char *const *env, const char *a, const char *b) {
    int fds[2];
    /* Close-on-exec, or the PLC would keep the pipe open as well. */
    if (pipe2(fds, O_CLOEXEC) != 0) { perror("pipe2"); exit(EXIT_FAILURE); }
    /* The smallest there is, so that one nobody reads is soon full. */
    CHECK(fcntl(fds[0], F_SETPIPE_SZ, 4096) >= 4096);
    char arg[2][96];
    snprintf(arg[0], sizeof(arg[0]), "%s", a ? a : "");
    snprintf(arg[1], sizeof(arg[1]), "%s", b ? b : "");
    char *const argv[] = { (char[]){ WATCH_PATH }, a ? arg[0] : NULL,
                           b ? arg[1] : NULL, NULL };
    char *const only_conf[] = { g_conf_env, NULL };
    /* SIGKILL, because one of the tests stops it, and a stopped process does
     * not act on anything else. */
    const process_opts_t o = { .env = env ? env : only_conf,
                               .in_fd = g_watch_stdin, .out_fd = fds[1],
                               .err_path = g_watch_err, .orphan_sig = SIGKILL };
    g_w.pid = start_process(argv, &o);
    remember(g_w.pid);
    close(fds[1]);
    g_w.fd  = fds[0];
    g_w.len = g_w.taken = 0;
    return &g_w;
}

/** The next line without its newline, valid until the next call. NULL if there
 *  is none within @p timeout_ms or the output has ended. */
static const char *next_line(watch_t *w, int timeout_ms) {
    memmove(w->buf, w->buf + w->taken, w->len - w->taken);
    w->len -= w->taken;
    w->taken = 0;

    const int64_t deadline = now_ms() + timeout_ms;
    size_t searched = 0;
    for (;;) {
        char *end = memchr(w->buf + searched, '\n', w->len - searched);
        if (end) {
            *end = '\0';
            w->taken = (size_t)(end - w->buf) + 1;
            return w->buf;
        }
        searched = w->len;
        if (w->len == sizeof(w->buf)) {
            fprintf(stderr, "FATAL: a line of more than %zu bytes\n", sizeof(w->buf));
            exit(EXIT_FAILURE);
        }
        const int64_t left = deadline - now_ms();
        struct pollfd p = { .fd = w->fd, .events = POLLIN };
        if (left <= 0 || poll(&p, 1, (int)left) == 0) return NULL;
        const ssize_t n = read(w->fd, w->buf + w->len, sizeof(w->buf) - w->len);
        if (n == 0) return NULL;
        if (n > 0) w->len += (size_t)n;
    }
}

static int is_type(const char *line, const char *type) {
    char start[64];
    snprintf(start, sizeof(start), "{\"v\":1,\"type\":\"%s\",", type);
    return line && strncmp(line, start, strlen(start)) == 0;
}

static void check_type(const char *line, const char *type, int at) {
    g_checks++;
    if (is_type(line, type)) return;
    g_failures++;
    fprintf(stderr, "FAIL %s:%d: expected a line of type %s, got: %.200s\n",
            __FILE__, at, type, line ? line : "(nothing)");
}
#define CHECK_TYPE(line, type) check_type((line), (type), __LINE__)

static void check_line(const char *line, const char *expected, int at) {
    g_checks++;
    if (line && strcmp(line, expected) == 0) return;
    g_failures++;
    fprintf(stderr, "FAIL %s:%d: expected %s\n  got: %.200s\n", __FILE__, at,
            expected, line ? line : "(nothing)");
}
#define CHECK_LINE(line, expected) check_line((line), (expected), __LINE__)

/** Skip to the next line of @p type; NULL if none comes. */
static const char *skip_to(watch_t *w, const char *type) {
    const int64_t deadline = now_ms() + HANG_MS;
    const char *line;
    while (now_ms() < deadline && (line = next_line(w, HANG_MS)) != NULL) {
        if (is_type(line, type)) return line;
    }
    return NULL;
}

/** The number after "key": in @p line. */
static uint64_t number_of(const char *line, const char *key) {
    char name[64];
    snprintf(name, sizeof(name), "\"%s\":", key);
    const char *at = line ? strstr(line, name) : NULL;
    return at ? strtoull(at + strlen(name), NULL, 10) : UINT64_MAX;
}

static void end_watch(watch_t *w) {
    kill_child(w->pid);
    close(w->fd);
}

/** For one that ends by itself: nothing more to read, and its exit code. */
static void check_ended(watch_t *w, int code, int at) {
    const char *more = next_line(w, HANG_MS);
    const int got = wait_process(w->pid);
    forget(w->pid);
    close(w->fd);
    g_checks++;
    if (more || got != code) {
        g_failures++;
        fprintf(stderr, "FAIL %s:%d: exit code %d, expected %d; more output: %.200s\n",
                __FILE__, at, got, code, more ? more : "(none)");
    }
}
#define CHECK_ENDED(w, code) check_ended((w), (code), __LINE__)

/* ---- without a PLC ------------------------------------------------------- */

static void test_once_absent(void) {
    watch_t *w = start_watch(NULL, "--once", g_instance);
    CHECK_LINE(next_line(w, HANG_MS), WAITING_LINE);
    CHECK_ENDED(w, EXIT_NO_TRACE);
}

static void test_bad_option(void) {
    static const char *const bad[][2] = {
        { "--nope", NULL }, { "--once", "--nope" }, { "one", "two" }, { "-", NULL },
    };
    for (size_t k = 0; k < sizeof(bad) / sizeof(bad[0]); ++k) {
        watch_t *w = start_watch(NULL, bad[k][0], bad[k][1]);
        CHECK_ENDED(w, EXIT_USAGE);
        CHECK(strstr(file_text(g_watch_err), "usage: softplc-watch [--once] [--until-stdin-closes] [INSTANCE]") != NULL);
    }
}

/** Nothing is written while it waits, so a write cannot tell it that nobody
 *  reads any more. */
static void test_reader_gone_while_waiting(void) {
    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_LINE(next_line(w, HANG_MS), WAITING_LINE);
    close(w->fd);
    CHECK_EQ_INT(wait_process(w->pid), EXIT_OTHER);
    forget(w->pid);
}

static void test_incompatible(void) {
    char name[128];
    trace_shm_name(name, sizeof(name), g_instance);
    plc_shm_t shm;
    if (plc_shm_create(&shm, name, sizeof(trace_region_t)) != PLC_OK) exit(EXIT_FAILURE);
    trace_region_t *g = shm.base;
    g->abi_version  = TRACE_ABI_VERSION + 1;
    g->layout_bytes = sizeof(*g);
    atomic_store(&g->magic, TRACE_MAGIC);

    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_LINE(next_line(w, HANG_MS), INCOMPATIBLE_LINE);
    CHECK_ENDED(w, EXIT_INCOMPATIBLE);

    w = start_watch(NULL, "--once", g_instance);
    CHECK_LINE(next_line(w, HANG_MS), INCOMPATIBLE_LINE);
    CHECK_ENDED(w, EXIT_INCOMPATIBLE);
    plc_shm_close(&shm);
}

/** A region of another user, in practice. The suite may run as root, whom no
 *  permission stops, so this uses a link, which shm_open() never follows. */
static void test_unreadable(void) {
    char name[128], path[160];
    trace_shm_name(name, sizeof(name), g_instance);
    snprintf(path, sizeof(path), "/dev/shm%s", name);
    CHECK_EQ_INT(symlink("elsewhere", path), 0);

    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_LINE(next_line(w, HANG_MS), IO_LINE);
    CHECK_ENDED(w, EXIT_OTHER);
    CHECK(strstr(file_text(g_watch_err), strerror(ELOOP)) != NULL);

    w = start_watch(NULL, "--once", g_instance);
    CHECK_LINE(next_line(w, HANG_MS), IO_LINE);
    CHECK_ENDED(w, EXIT_OTHER);
    unlink(path);
}

/* ---- a trace written here ------------------------------------------------ */

static trace_state_t g_scan;

/** The cycle sets the limit after which the trace counts as stalled: ten of
 *  them. Tests that are not about that take one that never gets there. */
#define NEVER_STALLS_US 10000000u

static trace_writer_t *open_trace(uint32_t cycle_us) {
    static trace_info_t info;
    info.boot_id     = 0x1234;
    info.cycle_us    = cycle_us;
    info.input_bytes = info.output_bytes = 100;
    memset(&g_scan, 0, sizeof(g_scan));
    trace_writer_t *w = NULL;
    if (trace_writer_open(&w, g_instance, &info) != PLC_OK) exit(EXIT_FAILURE);
    return w;
}

/** One more scan, ending now, in which @p changes bytes of %I change. */
static void scan(trace_writer_t *t, size_t changes) {
    for (size_t k = 0; k < changes; ++k) g_scan.i[k]++;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    g_scan.mono_ns = (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec
                   - (int64_t)g_scan.stats.last_scan_us * 1000;
    trace_writer_scan(t, &g_scan);
    g_scan.scan++;
}

static void test_instance_from_settings(void) {
    trace_writer_t *t = open_trace(NEVER_STALLS_US);
    scan(t, 0);

    char name[96], quoted[96];
    snprintf(name, sizeof(name), "SOFTPLC_INSTANCE=%s", g_instance);
    snprintf(quoted, sizeof(quoted), "\"instance\":\"%s\"", g_instance);
    char *const env[] = { g_conf_env, name, NULL };
    watch_t *w = start_watch(env, "--once", NULL);
    const char *line = next_line(w, HANG_MS);
    CHECK_TYPE(line, "hello");
    CHECK(line && strstr(line, quoted) != NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "state");
    CHECK_ENDED(w, 0);

    /* The argument is the stronger of the two. */
    w = start_watch(env, "--once", g_other);
    CHECK_LINE(next_line(w, HANG_MS), WAITING_LINE);
    CHECK_ENDED(w, EXIT_NO_TRACE);
    trace_writer_close(t);
}

static void test_once_before_the_first_scan(void) {
    trace_writer_t *t = open_trace(NEVER_STALLS_US);
    watch_t *w = start_watch(NULL, "--once", g_instance);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    CHECK_LINE(next_line(w, HANG_MS), STALLED_LINE);
    CHECK_ENDED(w, EXIT_NO_TRACE);
    trace_writer_close(t);

    /* A PLC that is only just starting is given a moment. */
    int code = -1;
    for (int n = 0; n < ATTEMPTS && code != 0; ++n) {
        t = open_trace(NEVER_STALLS_US);
        w = start_watch(NULL, "--once", g_instance);
        CHECK_TYPE(next_line(w, HANG_MS), "hello");
        scan(t, 0);
        next_line(w, HANG_MS);
        code = wait_process(w->pid);
        forget(w->pid);
        close(w->fd);
        trace_writer_close(t);
    }
    CHECK_EQ_INT(code, 0);
}

/** Reads events up to @p last. They must follow on from *seq without a gap
 *  other than the ones reported, which are added up in *lost. */
static void read_events(watch_t *w, uint64_t *seq, uint64_t last, uint64_t *lost) {
    int whole = 1, short_enough = 1;
    while (*seq < last) {
        const char *line = skip_to(w, "events");
        if (!line) break;
        const uint64_t gap = number_of(line, "lost");
        *lost += gap;
        *seq  += gap;
        const char *at = strstr(line, "\"items\":[");
        int items = 0;
        for (at = at ? at + 8 : NULL; at && at[1] == '['; ++items) {
            whole &= (strtoull(at + 2, NULL, 10) == ++*seq);
            at = strchr(at, ']');
            if (at && at[1] != ',') break;
            if (at) at++;
        }
        short_enough &= (items < 1000);     /* counted from 0 */
    }
    CHECK(whole);
    CHECK(short_enough);
    CHECK_EQ_INT(*seq, last);
}

static void test_every_event_once(void) {
    trace_writer_t *t = open_trace(NEVER_STALLS_US);
    uint64_t written = 0, seq = 0, lost = 0;
    for (; written < TRACE_EVENTS + 5000; written += 100) scan(t, 100);

    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    read_events(w, &seq, written, &lost);
    CHECK_EQ_INT(lost, written - TRACE_EVENTS);
    CHECK_TYPE(next_line(w, HANG_MS), "state");

    /* New ones follow on, and what was lost is not reported again. */
    for (int n = 0; n < 25; ++n, written += 100) scan(t, 100);
    read_events(w, &seq, written, &lost);
    CHECK_EQ_INT(lost, written - 2500 - TRACE_EVENTS);
    end_watch(w);
    trace_writer_close(t);
}

static void test_stalled_and_back(void) {
    trace_writer_t *t = open_trace(200000);    /* a limit of 2 s */
    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");

    /* Without even a first scan. It is said once, whatever time passes. */
    CHECK_LINE(next_line(w, HANG_MS), STALLED_LINE);
    CHECK(next_line(w, 2500) == NULL);

    scan(t, 1);
    CHECK_TYPE(skip_to(w, "events"), "events");
    const char *line;
    while (is_type(line = next_line(w, HANG_MS), "state")) CHECK_EQ_INT(number_of(line, "scan"), 0);
    CHECK_LINE(line, STALLED_LINE);
    CHECK(next_line(w, 500) == NULL);

    /* It resumes for a stop as well, and reports each once. */
    for (int n = 0; n < 2; ++n) {
        g_scan.diag.state = PLC_DIAG_STOPPED;
        scan(t, 0);
        line = skip_to(w, "stop");
        CHECK_EQ_INT(number_of(line, "serial"), n + 1);
        CHECK_TYPE(skip_to(w, "state"), "state");
        g_scan.diag.state = PLC_DIAG_RUNNING;
        scan(t, 0);
        while ((line = next_line(w, HANG_MS)) != NULL && !is_type(line, "stalled")) {
            CHECK(!is_type(line, "stop"));
        }
        CHECK_LINE(line, STALLED_LINE);
    }

    /* A scan that took longer than the limit began that long ago, but it is
     * new all the same. */
    g_scan.stats.last_scan_us = 5000000;
    scan(t, 0);
    g_scan.stats.last_scan_us = 0;
    CHECK_TYPE(next_line(w, HANG_MS), "state");

    /* The watcher itself held up for longer than the limit is not a stall. */
    kill(w->pid, SIGSTOP);
    for (int ms = 0; ms < 2500; ms += 50) { scan(t, 0); pause_ms(50); }
    kill(w->pid, SIGCONT);
    for (int ms = 0; ms < 500; ms += 50) { scan(t, 0); pause_ms(50); }
    while ((line = next_line(w, 0)) != NULL) CHECK_TYPE(line, "state");

    /* What a PLC recorded last is not lost because it is gone. */
    scan(t, 1);
    trace_writer_close(t);
    int events = 0;
    while ((line = next_line(w, HANG_MS)) != NULL && !is_type(line, "waiting")) {
        events += is_type(line, "events");
    }
    CHECK_EQ_INT(events, 1);
    CHECK_LINE(line, WAITING_LINE);
    CHECK(next_line(w, 700) == NULL);
    end_watch(w);
}

/* ---- a running PLC ------------------------------------------------------- */

static void test_stream_order(void) {
    const pid_t plc = start_plc(g_instance);
    wait_stopped(g_instance);

    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    CHECK_TYPE(next_line(w, HANG_MS), "stop");
    CHECK_TYPE(next_line(w, HANG_MS), "events");

    /* The program changes nothing now, so from here on there are states only,
     * ten a second, unless the machine holds something up. */
    uint64_t last = 0;
    int good = 0;
    for (int n = 0; n < RATE_ATTEMPTS && !good; ++n) {
        int states = 0, others = 0;
        const char *line;
        for (const int64_t end = now_ms() + 1000; now_ms() < end; ) {
            if ((line = next_line(w, (int)(end - now_ms()))) == NULL) break;
            if (!is_type(line, "state")) {
                fprintf(stderr, "attempt %d: %.200s\n", n + 1, line);
                others++;
                continue;
            }
            CHECK(number_of(line, "scan") >= last);
            last = number_of(line, "scan");
            states++;
        }
        good = others == 0 && states >= 8 && states <= 11;
        if (!good) fprintf(stderr, "attempt %d: %d states in a second\n", n + 1, states);
    }
    CHECK(good);
    end_watch(w);
    stop_plc(plc);
}

static void test_stop_record(void) {
    const pid_t plc = start_plc(g_instance);
    wait_stopped(g_instance);

    watch_t *w = start_watch(NULL, "--once", g_instance);
    const char *line = next_line(w, HANG_MS);
    CHECK_TYPE(line, "hello");
    CHECK(line && strstr(line, "\"name\":\"確認待ち\"") != NULL);
    CHECK(line && strstr(line, "\"text\":\"時間切れ\"") != NULL);
    line = next_line(w, HANG_MS);
    CHECK_TYPE(line, "stop");
    CHECK(line && strstr(line, "\"state\":\"stopped\"") != NULL);
    CHECK(line && strstr(line, "\"step\":2") != NULL);
    CHECK(line && strstr(line, "\"causes\":[1]") != NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "state");
    CHECK_ENDED(w, 0);
    stop_plc(plc);
}

/** The "boot":"..." of a hello. */
static void copy_boot(char out[17], const char *hello) {
    const char *at = hello ? strstr(hello, "\"boot\":\"") : NULL;
    snprintf(out, 17, "%s", at ? at + 8 : "");
}

static void test_restart(void) {
    char first[17], second[17];
    pid_t plc = start_plc(g_instance);
    watch_t *w = start_watch(NULL, g_instance, NULL);
    copy_boot(first, skip_to(w, "hello"));
    CHECK_TYPE(skip_to(w, "state"), "state");

    stop_plc(plc);
    CHECK_LINE(skip_to(w, "waiting"), WAITING_LINE);
    plc = start_plc(g_instance);
    const char *line = next_line(w, HANG_MS);
    CHECK_TYPE(line, "hello");
    copy_boot(second, line);
    CHECK_EQ_INT(strlen(first), 16);
    CHECK_EQ_INT(strlen(second), 16);
    CHECK(strcmp(first, second) != 0);
    CHECK_TYPE(skip_to(w, "state"), "state");

    end_watch(w);
    stop_plc(plc);
}

/** A killed PLC leaves its region behind, with values that look alive. */
static void test_killed_core_is_stalled(void) {
    int64_t took = INT64_MAX;
    for (int n = 0; n < ATTEMPTS && took > 2000; ++n) {
        const pid_t plc = start_plc(g_instance);
        watch_t *w = start_watch(NULL, g_instance, NULL);
        CHECK_TYPE(skip_to(w, "state"), "state");

        const int64_t killed = now_ms();
        kill_child(plc);
        /* On a busy machine there may have been a stall before the kill. */
        const char *line;
        do line = skip_to(w, "stalled"); while (line && now_ms() < killed + 500);
        CHECK_LINE(line, STALLED_LINE);
        took = now_ms() - killed;
        CHECK(next_line(w, 1000) == NULL);

        end_watch(w);
        unlink_region(g_instance);
    }
    if (took > 2000) fprintf(stderr, "stalled only after %lld ms\n", (long long)took);
    CHECK(took <= 2000);
}

/** Whoever comes later must not take what is left for a running PLC. */
static void test_killed_before_connecting(void) {
    const pid_t plc = start_plc(g_instance);
    wait_stopped(g_instance);
    kill_child(plc);
    pause_ms(1200);     /* the limit is 1 s; any longer is just as good */

    watch_t *w = start_watch(NULL, g_instance, NULL);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    CHECK_TYPE(next_line(w, HANG_MS), "stop");
    CHECK_TYPE(next_line(w, HANG_MS), "events");
    CHECK_LINE(next_line(w, HANG_MS), STALLED_LINE);
    CHECK(next_line(w, 500) == NULL);
    end_watch(w);

    w = start_watch(NULL, "--once", g_instance);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    CHECK_TYPE(next_line(w, HANG_MS), "stop");
    CHECK_LINE(next_line(w, HANG_MS), STALLED_LINE);
    CHECK_ENDED(w, EXIT_NO_TRACE);
    unlink_region(g_instance);
}

/** Until @p w has filled its pipe and hangs in a write. */
static void wait_stuck(const watch_t *w) {
    int held = 0, before = -1;
    for (int ms = 0; ms < HANG_MS; ms += 500) {
        ioctl(w->fd, FIONREAD, &held);
        if (held > 0 && held == before) return;    /* no line for five periods */
        before = held;
        pause_ms(500);
    }
    CHECK(!"the watcher never got stuck");
}

static void wait_next_scan(trace_reader_t *r, trace_state_t *s) {
    const uint64_t from = s->scan;
    for (int ms = 0; ms < HANG_MS && s->scan == from; ms += 5) {
        pause_ms(5);
        trace_reader_state(r, s);
    }
    CHECK(s->scan > from);
}

/**
 * `docker exec` does not end what it started when it is itself ended: the
 * watcher's output stays open, so nothing but its input can tell it.
 */
static void test_until_stdin_closes(void) {
    static const char opt[] = "--until-stdin-closes";
    int in[2];

    /* While it has nothing to write. */
    if (pipe2(in, O_CLOEXEC) != 0) { perror("pipe2"); exit(EXIT_FAILURE); }
    g_watch_stdin = in[0];
    watch_t *w = start_watch(NULL, opt, g_instance);
    close(in[0]);
    CHECK_LINE(next_line(w, HANG_MS), WAITING_LINE);
    CHECK_EQ_INT(write(in[1], "x\n", 2), 2);      /* input is not an end */
    const pid_t plc = start_plc(g_instance);
    CHECK_TYPE(next_line(w, HANG_MS), "hello");
    stop_plc(plc);
    CHECK(skip_to(w, "waiting") != NULL);
    close(in[1]);
    CHECK_ENDED(w, 0);

    /* And while it hangs in a write that nobody will ever take. */
    const pid_t plc2 = start_plc(g_instance);
    static trace_state_t s;
    trace_reader_close(wait_trace(g_instance, &s));
    if (pipe2(in, O_CLOEXEC) != 0) { perror("pipe2"); exit(EXIT_FAILURE); }
    g_watch_stdin = in[0];
    w = start_watch(NULL, opt, g_instance);
    close(in[0]);
    wait_stuck(w);
    close(in[1]);
    CHECK_EQ_INT(wait_process(w->pid), 0);
    forget(w->pid);
    close(w->fd);

    /* Without the option an input that is closed means nothing: that is how
     * it runs in the background. */
    g_watch_stdin = open("/dev/null", O_RDONLY | O_CLOEXEC);
    w = start_watch(NULL, g_instance, NULL);
    close(g_watch_stdin);
    g_watch_stdin = 0;
    CHECK(skip_to(w, "state") != NULL);
    CHECK(skip_to(w, "state") != NULL);
    end_watch(w);
    stop_plc(plc2);
}

/**
 * The run to compare with is another PLC beside this one, for the same time.
 * That puts whatever else the machine is doing into both numbers, which one
 * after the other would not. The number of scans is compared as well: time
 * lost between two scans is not an overrun.
 *
 * On a busy machine both have overruns, and which of the two has more is down
 * to chance. So no single comparison tells: a reader that did slow the PLC
 * would lose all of them, and chance alone does that once in a thousand runs.
 * Which PLC starts first alternates, so as not to favour one.
 */
static void test_stuck_reader_does_not_slow_the_core(void) {
    static trace_state_t alone0, alone1, read0, read1;
    int good = 0;
    for (int n = 0; n < ATTEMPTS && !good; ++n) {
        const char *const first = n % 2 ? g_instance : g_other;
        const pid_t plc_1 = start_plc(first);
        const pid_t plc_2 = start_plc(first == g_other ? g_instance : g_other);
        trace_reader_t *alone = wait_trace(g_other, &alone0);
        trace_reader_t *read_ = wait_trace(g_instance, &read0);
        trace_reader_state(alone, &alone0);
        read1 = read0;

        watch_t *w = start_watch(NULL, g_instance, NULL);
        const int64_t start = now_ms();
        wait_stuck(w);
        while (now_ms() < start + 3000) wait_next_scan(read_, &read1);

        kill(w->pid, SIGSTOP);
        for (int64_t end = now_ms() + 1000; now_ms() < end;) wait_next_scan(read_, &read1);
        end_watch(w);      /* SIGKILL */
        for (int64_t end = now_ms() + 1000; now_ms() < end;) wait_next_scan(read_, &read1);

        CHECK_EQ_INT(trace_reader_state(alone, &alone1), PLC_OK);
        const uint64_t over_alone = alone1.stats.overruns - alone0.stats.overruns;
        const uint64_t over_read  = read1.stats.overruns - read0.stats.overruns;
        const uint64_t scans_alone = alone1.scan - alone0.scan;
        const uint64_t scans_read  = read1.scan - read0.scan;
        good = over_read <= over_alone && scans_read * 10 >= scans_alone * 9;
        if (!good) {
            fprintf(stderr, "attempt %d: watched: %llu overruns in %llu scans; "
                            "alone: %llu in %llu\n", n + 1,
                    (unsigned long long)over_read, (unsigned long long)scans_read,
                    (unsigned long long)over_alone, (unsigned long long)scans_alone);
        }

        trace_reader_close(alone);
        trace_reader_close(read_);
        stop_plc(plc_1);
        stop_plc(plc_2);
    }
    CHECK(good);
}

int main(void) {
    snprintf(g_instance, sizeof(g_instance), "watch%d", (int)getpid());
    snprintf(g_other, sizeof(g_other), "watch%dalone", (int)getpid());
    if (!mkdtemp(g_dir)) { perror("mkdtemp"); return EXIT_FAILURE; }
    snprintf(g_conf, sizeof(g_conf), "%s/softplc.conf", g_dir);
    snprintf(g_log, sizeof(g_log), "%s/log", g_dir);
    snprintf(g_watch_err, sizeof(g_watch_err), "%s/watch", g_dir);
    /* Empty, so that no file of the machine's own is read instead. */
    snprintf(g_conf_env, sizeof(g_conf_env), "SOFTPLC_CONFIG=%s", g_conf);
    atexit(clean_up);
    write_file(g_conf, "");

    test_once_absent();
    test_bad_option();
    test_reader_gone_while_waiting();
    test_incompatible();
    test_unreadable();
    test_instance_from_settings();
    test_once_before_the_first_scan();
    test_every_event_once();
    test_stalled_and_back();
    test_stream_order();
    test_stop_record();
    test_restart();
    test_killed_core_is_stalled();
    test_killed_before_connecting();
    test_until_stdin_closes();
    test_stuck_reader_does_not_slow_the_core();
    TEST_REPORT("softplc_watch");
}
