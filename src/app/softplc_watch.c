/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file softplc_watch.c
 * @brief Streams the trace of a running PLC to standard output as JSON lines.
 *
 *     softplc-watch [--once] [INSTANCE]
 *
 * INSTANCE defaults to SOFTPLC_INSTANCE (environment or config file), then to
 * "default". The PLC records only with `[core] trace = on`.
 *
 * Output, one object per line (see json_out.h):
 *
 *   hello     the PLC it is connected to: names, settings, sizes
 *   stop      each recorded stop, oldest first
 *   events    changes, at most 1000 per line; "lost" is how many were
 *             overwritten just before the first one
 *   state     the latest scan
 *   waiting   not_found: there is no trace; it keeps looking
 *   stalled   no_scan: the trace is there but no scan has been added for 1 s
 *             or 10 cycles, whichever is longer
 *   error     incompatible: the trace is of another version
 *             io: it cannot be read, e.g. it belongs to another user;
 *             standard error says why
 *
 * After hello come the stops and events the PLC still has, then a state. From
 * there on, every 100 ms: new stops, new events, the state. waiting and
 * stalled are said once; no state follows a stalled until there is a new scan.
 * When the PLC exits or is replaced, the rest of its record is followed by
 * waiting, and the next PLC starts with a hello of its own.
 *
 * --once writes hello, the stops and one state. It gives a PLC that has not
 * completed a scan yet a second to do so. It cannot tell a PLC that has died
 * from one between two scans.
 *
 * Exit status:
 *   0   --once: a state was written
 *   1   the trace cannot be read (error io), the config file is not valid, or
 *       nobody reads the output any more (or death by SIGPIPE)
 *   2   usage
 *   4   --once: there is no trace, or no scan in it
 *   5   the trace is of another version (error incompatible)
 *
 * Without --once it ends only on 1, 2, 5 or a signal.
 *
 * Nothing here can hold up the PLC: the trace is mapped read-only and never
 * locked, so a watcher stuck in a write only loses events, and says so.
 */
#include <errno.h>
#include <poll.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "json_out.h"
#include "softplc/plc_config.h"
#include "softplc/plc_log.h"
#include "trace_reader.h"

enum { EXIT_OK = 0, EXIT_OTHER = 1, EXIT_USAGE = 2, EXIT_NO_TRACE = 4, EXIT_INCOMPATIBLE = 5 };

#define MS                ((int64_t)1000000)
#define PERIOD_NS         (100 * MS)
#define RETRY_NS          (200 * MS)
#define STALL_MIN_NS      (1000 * MS)
#define STALL_CYCLES      10
#define FIRST_SCAN_NS     (1000 * MS)   /* what --once allows for it */
#define FIRST_SCAN_POLL   (10 * MS)
#define EVENTS_PER_LINE   1000u

/* Enough lines for a full ring. A bound, so that a PLC that records faster
 * than the output is read cannot keep the state from being written. */
#define EVENT_LINES_MAX   (TRACE_EVENTS / EVENTS_PER_LINE + 1u)

typedef struct {
    trace_reader_t     *reader;
    const trace_info_t *info;
    uint64_t            last_stop, last_event;
    bool                seen;          /* a scan, and which one */
    uint64_t            scan;
    int64_t             advanced_ns;   /* when it was new, or the connection */
    bool                stalled;
} watch_t;

/* ---- time ---------------------------------------------------------------- */

static int64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

/** Sleep to the next multiple of @p period after *at. Periods that have gone
 *  by, in a write nobody read, are left out rather than made up for. */
static void sleep_period(int64_t *at, int64_t period) {
    const int64_t late = now_ns() - *at;
    *at += period * (late > 0 ? late / period + 1 : 1);
    const struct timespec ts = { .tv_sec  = (time_t)(*at / 1000000000),
                                 .tv_nsec = (long)(*at % 1000000000) };
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL) == EINTR) { }
}

/* ---- output -------------------------------------------------------------- */

/** While waiting or stalled nothing is written, so no write would tell that
 *  the other end is closed, and the process would stay for good. */
static bool output_closed(void) {
    struct pollfd p = { .fd = STDOUT_FILENO, .events = 0 };
    return poll(&p, 1, 0) > 0 && (p.revents & (POLLERR | POLLHUP | POLLNVAL)) != 0;
}

static bool write_stops(watch_t *w) {
    static trace_state_t stops[TRACE_STOPS];
    uint64_t serials[TRACE_STOPS];
    const size_t n = trace_reader_stops(w->reader, w->last_stop, serials, stops, TRACE_STOPS);
    for (size_t k = 0; k < n; ++k) {
        if (!json_stop(stdout, w->info, serials[k], &stops[k])) return false;
        w->last_stop = serials[k];
    }
    return true;
}

static bool write_events(watch_t *w) {
    static trace_event_t ev[EVENTS_PER_LINE];
    for (unsigned line = 0; line < EVENT_LINES_MAX; ++line) {
        uint64_t lost;
        const size_t n = trace_reader_events(w->reader, w->last_event, ev, EVENTS_PER_LINE, &lost);
        if (n == 0) break;
        if (!json_events(stdout, ev, n, lost)) return false;
        w->last_event = ev[n - 1].seq;
    }
    return true;
}

static bool write_state(watch_t *w) {
    static trace_state_t s;
    /* The time from before the look at the trace is compared, and the one from
     * after it is kept: being held up in between must not count as a stall. */
    const int64_t looked_ns = now_ns();
    const bool got = trace_reader_state(w->reader, &s) == PLC_OK;

    if (got && (!w->seen || s.scan != w->scan)) {
        w->seen        = true;
        w->scan        = s.scan;
        w->advanced_ns = now_ns();
        w->stalled     = false;
    } else if (!w->stalled) {
        int64_t limit = (int64_t)w->info->cycle_us * 1000 * STALL_CYCLES;
        if (limit < STALL_MIN_NS) limit = STALL_MIN_NS;
        if (looked_ns - w->advanced_ns >= limit) {
            w->stalled = true;
            return json_status(stdout, "stalled", "no_scan");
        }
    }
    return !got || w->stalled || json_state(stdout, w->info, &s);
}

/* ---- the connection ------------------------------------------------------ */

/** Try once. Anything but "not there" is reported here and is final. */
static plc_status_t connect_trace(watch_t *w, const char *instance) {
    memset(w, 0, sizeof(*w));
    errno = 0;
    const plc_status_t st = trace_reader_open(&w->reader, instance);
    const int err = errno;
    if (st == PLC_OK) {
        w->info        = trace_reader_info(w->reader);
        w->advanced_ns = now_ns();
    } else if (st == PLC_ERR_PROTO) {
        PLC_LOG_ERR("the trace of '%s' is of another version", instance);
        json_status(stdout, "error", "incompatible");
    } else if (st != PLC_ERR_NOTFOUND) {
        PLC_LOG_ERR("cannot read the trace of '%s': %s", instance,
                    err ? strerror(err) : plc_strerror(st));
        json_status(stdout, "error", "io");
    }
    return st;
}

static int exit_code_of(plc_status_t st) {
    return st == PLC_ERR_NOTFOUND ? EXIT_NO_TRACE
         : st == PLC_ERR_PROTO    ? EXIT_INCOMPATIBLE : EXIT_OTHER;
}

static int run_once(const char *instance) {
    watch_t w;
    const plc_status_t st = connect_trace(&w, instance);
    if (st == PLC_ERR_NOTFOUND && !json_status(stdout, "waiting", "not_found")) return EXIT_OTHER;
    if (st != PLC_OK) return exit_code_of(st);

    int code = EXIT_OTHER;
    if (json_hello(stdout, instance, w.info)) {
        static trace_state_t s;
        const int64_t deadline = w.advanced_ns + FIRST_SCAN_NS;
        int64_t at = now_ns();
        bool got;
        while (!(got = trace_reader_state(w.reader, &s) == PLC_OK) && now_ns() < deadline) {
            sleep_period(&at, FIRST_SCAN_POLL);
        }
        /* The stops after the state, so that one the state shows is there. */
        if (write_stops(&w) && (got ? json_state(stdout, w.info, &s)
                                    : json_status(stdout, "stalled", "no_scan"))) {
            code = got ? EXIT_OK : EXIT_NO_TRACE;
        }
    }
    trace_reader_close(w.reader);
    return code;
}

/** From hello until the PLC is gone. False if the output is. */
static bool follow(watch_t *w, const char *instance) {
    if (!json_hello(stdout, instance, w->info)) return false;
    int64_t at = now_ns();
    for (;;) {
        /* Asked first: what is read after the PLC has gone is all there is. */
        const bool current = trace_reader_is_current(w->reader);
        if (!write_stops(w) || !write_events(w) || !write_state(w)) return false;
        if (!current) return json_status(stdout, "waiting", "not_found");
        sleep_period(&at, PERIOD_NS);
        if (output_closed()) return false;
    }
}

static int run(const char *instance) {
    bool said_waiting = false;
    int64_t at = now_ns();
    for (;;) {
        watch_t w;
        const plc_status_t st = connect_trace(&w, instance);
        if (st == PLC_OK) {
            const bool ok = follow(&w, instance);
            trace_reader_close(w.reader);
            if (!ok) return EXIT_OTHER;
            said_waiting = true;
            at = now_ns();
            continue;
        }
        if (st != PLC_ERR_NOTFOUND) return exit_code_of(st);
        if (!said_waiting && !json_status(stdout, "waiting", "not_found")) return EXIT_OTHER;
        said_waiting = true;
        sleep_period(&at, RETRY_NS);
        if (output_closed()) return EXIT_OTHER;
    }
}

static int usage(void) {
    fputs("usage: softplc-watch [--once] [INSTANCE]\n"
          "\n"
          "Writes the trace of a running PLC as JSON lines, until interrupted.\n"
          "The PLC records one with [core] trace = on (SOFTPLC_TRACE=on).\n"
          "INSTANCE defaults to SOFTPLC_INSTANCE, then to \"default\".\n"
          "\n"
          "  --once   write what there is now, with one state, and exit\n"
          "\n"
          "exit status: 0 a state was written (--once); 1 the trace cannot be read\n"
          "or the output is closed; 2 usage; 4 no trace, or no scan in it (--once);\n"
          "5 the trace is of another version\n", stderr);
    return EXIT_USAGE;
}

int main(int argc, char **argv) {
    bool once = false;
    const char *instance = NULL;
    for (int k = 1; k < argc; ++k) {
        if (strcmp(argv[k], "--once") == 0) once = true;
        else if (argv[k][0] == '-' || instance) return usage();
        else instance = argv[k];
    }
    if (plc_config_bootstrap("softplc-watch") != 0) return EXIT_OTHER;
    if (!instance) instance = plc_cfg_str("SOFTPLC_INSTANCE", "default");
    return once ? run_once(instance) : run(instance);
}
