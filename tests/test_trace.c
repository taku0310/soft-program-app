/* SPDX-License-Identifier: Apache-2.0 */
/**
 * The scan trace: what the writer records is what a separate reader gets,
 * whatever the two are doing at the time.
 *
 * Three groups. What is recorded for one scan; how each ring behaves once it
 * has wrapped; and what the reader does while the writer is overwriting the
 * very slot being read, or has died with it half written. The last group runs
 * the writer in a child process, because that is the only arrangement the
 * trace is for.
 */
#include <fcntl.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "softplc/ipc/shm.h"
#include "test_util.h"
#include "trace_layout.h"
#include "trace_reader.h"
#include "trace_writer.h"

static char g_instance[64];
static char g_name[128];

/* 78 KB and 2.5 MB: too large for the stack. */
static trace_info_t  g_info;
static trace_event_t g_events[TRACE_EVENTS + 16u];

static const trace_info_t *info_of(uint32_t input_bytes, uint32_t output_bytes) {
    memset(&g_info, 0, sizeof(g_info));
    g_info.boot_id       = 77;
    g_info.start_mono_ns = 1000;
    g_info.start_wall_ns = 2000;
    g_info.cycle_us      = 10000;
    g_info.input_bytes   = input_bytes;
    g_info.output_bytes  = output_bytes;
    return &g_info;
}

static trace_writer_t *open_writer(uint32_t input_bytes, uint32_t output_bytes) {
    trace_writer_t *w = NULL;
    const plc_status_t st =
        trace_writer_open(&w, g_instance, info_of(input_bytes, output_bytes));
    if (st != PLC_OK) {
        fprintf(stderr, "FATAL: writer open: %s\n", plc_strerror(st));
        shm_unlink(g_name);
        exit(EXIT_FAILURE);
    }
    return w;
}

static trace_reader_t *open_reader(void) {
    trace_reader_t *r = NULL;
    const plc_status_t st = trace_reader_open(&r, g_instance);
    if (st != PLC_OK) {
        fprintf(stderr, "FATAL: reader open: %s\n", plc_strerror(st));
        shm_unlink(g_name);
        exit(EXIT_FAILURE);
    }
    return r;
}

/* Every event from the start; the tests that use it stay below one lap. */
static size_t all_events(trace_reader_t *r) {
    uint64_t lost = 99;
    const size_t n = trace_reader_events(r, 0, g_events, TRACE_EVENTS + 16u, &lost);
    CHECK_EQ_INT(lost, 0);
    return n;
}

static trace_state_t scan_of(uint64_t scan) {
    trace_state_t s;
    memset(&s, 0, sizeof(s));
    s.scan    = scan;
    s.mono_ns = 5000 + (int64_t)scan * 10;
    s.wall_ns = 9000 + (int64_t)scan * 10;
    return s;
}

/* The region as someone holding write access sees it, to stage what a dead or
 * different writer leaves behind. */
static trace_region_t *map_rw(void) {
    const int fd = shm_open(g_name, O_RDWR, 0);
    if (fd < 0) return NULL;
    void *p = mmap(NULL, sizeof(trace_region_t), PROT_READ | PROT_WRITE,
                   MAP_SHARED, fd, 0);
    close(fd);
    return (p == MAP_FAILED) ? NULL : (trace_region_t *)p;
}

/* ---- what one scan records ---------------------------------------------- */

static void test_absent(void) {
    trace_reader_t *r = NULL;
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_NOTFOUND);
    CHECK(r == NULL);
}

static void test_open_arguments(void) {
    trace_writer_t *w = NULL;
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, info_of(TRACE_IMAGE_MAX + 1u, 8)),
                 PLC_ERR_INVAL);
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, info_of(8, TRACE_IMAGE_MAX + 1u)),
                 PLC_ERR_INVAL);
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, NULL), PLC_ERR_INVAL);
    CHECK(w == NULL);

    /* A refused open leaves no region for a reader to find. */
    trace_reader_t *r = NULL;
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_NOTFOUND);
}

static void test_info(void) {
    info_of(3, 4);
    g_info.setting_count = 1;
    snprintf(g_info.settings[0].key, sizeof(g_info.settings[0].key), "core.cycle_us");
    g_info.settings[0].source = TRACE_SRC_ENV;
    g_info.device_count = 1;
    snprintf(g_info.devices[0], sizeof(g_info.devices[0]), "a b c");
    g_info.defs.step_count = 1;
    g_info.defs.steps[0].id = 12;

    trace_writer_t *w = NULL;
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, &g_info), PLC_OK);
    trace_reader_t *r = open_reader();
    CHECK_MEM_EQ(trace_reader_info(r), &g_info, sizeof(g_info));
    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_first_scan(void) {
    trace_writer_t *w = open_writer(11, 5);
    trace_reader_t *r = open_reader();

    trace_state_t got;
    memset(&got, 0xEE, sizeof(got));
    const trace_state_t before = got;
    CHECK_EQ_INT(trace_reader_state(r, &got), PLC_ERR_AGAIN);
    CHECK_MEM_EQ(&got, &before, sizeof(got));   /* a failure leaves *out alone */

    trace_state_t s = scan_of(0);
    s.io_fault_run = 3;
    s.stats.scans = 1;
    s.stats.overruns = 2;
    s.stats.io_faults = 3;
    s.stats.last_scan_us = 4;
    s.stats.max_scan_us = 5;
    s.stats.last_jitter_us = 6;
    s.stats.max_jitter_us = 7;
    for (uint32_t k = 0; k < 11; ++k) s.i[k] = (uint8_t)(k + 1);
    for (uint32_t k = 0; k < 5; ++k)  s.q[k] = (uint8_t)(0xA0 + k);
    s.diag.state = PLC_DIAG_RUNNING;
    s.diag.step = 4;
    s.diag.in_step = PLC_TIME_MS(20);
    s.diag.cond_count = 2;
    for (uint32_t k = 0; k < 2; ++k) {
        s.diag.conds[k].id = (uint16_t)(k + 7);
        s.diag.conds[k].kind = PLC_DIAG_KEEP;
        s.diag.conds[k].group = 1;
        s.diag.conds[k].ok = 1;
        snprintf(s.diag.conds[k].value, PLC_DIAG_VALUE_MAX, "v%u", k);
    }
    s.diag.cause_count = 3;
    for (uint16_t k = 0; k < 3; ++k) s.diag.causes[k] = (uint16_t)(k + 40);

    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_state(r, &got), PLC_OK);
    CHECK_MEM_EQ(&got, &s, sizeof(got));

    trace_reader_close(r);
    trace_writer_close(w);
}

/* The program's own record keeps last scan's conditions past the count, and a
 * caller may hand over a count that is simply wrong. Neither reaches a reader. */
static void test_only_used_slots(void) {
    trace_writer_t *w = open_writer(2, 2);
    trace_reader_t *r = open_reader();

    trace_state_t s;
    memset(&s, 0x5A, sizeof(s));
    s.scan = 0;
    s.diag.cond_count = 1;
    s.diag.cause_count = 2;
    trace_writer_scan(w, &s);

    static const trace_state_t zero;
    trace_state_t got;
    CHECK_EQ_INT(trace_reader_state(r, &got), PLC_OK);
    CHECK_EQ_INT(got.diag.cond_count, 1);
    CHECK_MEM_EQ(&got.diag.conds[0], &s.diag.conds[0], sizeof(s.diag.conds[0]));
    CHECK_MEM_EQ(&got.diag.conds[1], &zero.diag.conds[1],
                 (PLC_DIAG_MAX_ACTIVE - 1) * sizeof(s.diag.conds[0]));
    CHECK_EQ_INT(got.diag.causes[1], 0x5A5A);
    CHECK_MEM_EQ(&got.diag.causes[2], &zero.diag.causes[2],
                 (PLC_DIAG_MAX_AT_STOP - 2) * sizeof(uint16_t));
    CHECK_EQ_INT(got.i[1], 0x5A);
    CHECK_MEM_EQ(&got.i[2], &zero.i[2], TRACE_IMAGE_MAX - 2);
    CHECK_MEM_EQ(&got.q[2], &zero.q[2], TRACE_IMAGE_MAX - 2);

    s.scan = 1;
    s.diag.cond_count = 0xFFFFFFFFu;
    s.diag.cause_count = PLC_DIAG_MAX_AT_STOP + 1;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_state(r, &got), PLC_OK);
    CHECK_EQ_INT(got.diag.cond_count, PLC_DIAG_MAX_ACTIVE);
    CHECK_EQ_INT(got.diag.cause_count, PLC_DIAG_MAX_AT_STOP);

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_changes_only(void) {
    trace_writer_t *w = open_writer(11, 4);
    trace_reader_t *r = open_reader();

    trace_state_t s = scan_of(0);
    s.i[1] = 0x05;
    trace_writer_scan(w, &s);
    const size_t base = all_events(r);
    CHECK_EQ_INT(base, 1);

    s = scan_of(1);
    s.i[1] = 0x07;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(all_events(r), base + 1);
    const trace_event_t *e = &g_events[base];
    CHECK_EQ_INT(e->seq, base + 1);
    CHECK_EQ_INT(e->scan, 1);
    CHECK_EQ_INT(e->mono_ns, s.mono_ns);
    CHECK_EQ_INT(e->kind, TRACE_EV_I);
    CHECK_EQ_INT(e->offset, 1);
    CHECK_EQ_INT(e->size, 1);
    CHECK_EQ_INT(e->before, 5);
    CHECK_EQ_INT(e->after, 7);

    s.scan = 2;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(all_events(r), base + 1);

    /* Outside the configured image there is nothing to record. */
    s.scan = 3;
    s.i[11] = 1;
    s.q[4] = 1;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(all_events(r), base + 1);

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_first_scan_baseline(void) {
    trace_writer_t *w = open_writer(16, 9);
    trace_reader_t *r = open_reader();

    trace_state_t s;
    for (uint64_t scan = 0; scan < 20; ++scan) {
        s = scan_of(scan);
        for (uint32_t k = 0; k < 16; ++k) s.i[k] = (uint8_t)((scan + 3) * (k + 1));
        for (uint32_t k = 0; k < 9; ++k)  s.q[k] = (uint8_t)((scan + 5) * k);
        trace_writer_scan(w, &s);
    }

    uint8_t i[TRACE_IMAGE_MAX] = {0}, q[TRACE_IMAGE_MAX] = {0};
    const size_t n = all_events(r);
    CHECK(n > 0);
    for (size_t k = 0; k < n; ++k) {
        const trace_event_t *e = &g_events[k];
        uint8_t *image = (e->kind == TRACE_EV_I) ? i : q;
        CHECK_EQ_INT(image[e->offset], e->before);
        image[e->offset] = (uint8_t)e->after;
    }
    trace_state_t got;
    CHECK_EQ_INT(trace_reader_state(r, &got), PLC_OK);
    CHECK_MEM_EQ(i, got.i, sizeof(i));
    CHECK_MEM_EQ(q, got.q, sizeof(q));

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_step_and_state(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_reader_t *r = open_reader();

    trace_state_t s = scan_of(0);
    s.diag.state = PLC_DIAG_RUNNING;
    s.diag.step = 2;
    trace_writer_scan(w, &s);
    size_t base = all_events(r);
    CHECK_EQ_INT(base, 2);

    s.scan = 1;
    s.diag.step = 3;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(all_events(r), base + 1);
    CHECK_EQ_INT(g_events[base].kind, TRACE_EV_STEP);
    CHECK_EQ_INT(g_events[base].size, 2);
    CHECK_EQ_INT(g_events[base].before, 2);
    CHECK_EQ_INT(g_events[base].after, 3);
    base++;

    s.scan = 2;
    s.diag.state = PLC_DIAG_STOPPED;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(all_events(r), base + 1);
    CHECK_EQ_INT(g_events[base].kind, TRACE_EV_STATE);
    CHECK_EQ_INT(g_events[base].size, 4);
    CHECK_EQ_INT(g_events[base].before, PLC_DIAG_RUNNING);
    CHECK_EQ_INT(g_events[base].after, PLC_DIAG_STOPPED);

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_stop_snapshot(void) {
    trace_writer_t *w = open_writer(3, 1);
    trace_reader_t *r = open_reader();
    trace_state_t got[4];
    uint64_t serials[4];

    trace_state_t s = scan_of(0);
    s.diag.state = PLC_DIAG_RUNNING;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, 4), 0);

    trace_state_t stop = scan_of(1);
    stop.diag.state = PLC_DIAG_STOPPED;
    stop.diag.cond_count = 1;
    stop.diag.conds[0].id = 9;
    snprintf(stop.diag.conds[0].value, PLC_DIAG_VALUE_MAX, "off");
    stop.diag.cause_count = 2;
    stop.diag.causes[0] = 5;
    stop.diag.causes[1] = 6;
    stop.i[2] = 0x42;
    trace_writer_scan(w, &stop);

    /* Still stopped, and everything else has moved on. */
    for (uint64_t scan = 2; scan < 5; ++scan) {
        s = scan_of(scan);
        s.diag.state = PLC_DIAG_STOPPED;
        s.i[2] = 0x99;
        trace_writer_scan(w, &s);
    }
    CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, 4), 1);
    CHECK_EQ_INT(serials[0], 1);
    CHECK_MEM_EQ(&got[0], &stop, sizeof(stop));

    s = scan_of(5);
    s.diag.state = PLC_DIAG_RUNNING;
    trace_writer_scan(w, &s);
    s = scan_of(6);
    s.diag.state = PLC_DIAG_STOPPED;
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, 4), 2);
    CHECK_EQ_INT(serials[1], 2);
    CHECK_EQ_INT(got[1].scan, 6);
    CHECK_EQ_INT(trace_reader_stops(r, 1, serials, got, 4), 1);
    CHECK_EQ_INT(serials[0], 2);
    CHECK_EQ_INT(trace_reader_stops(r, 2, serials, got, 4), 0);
    CHECK_EQ_INT(trace_reader_stops(r, 500, serials, got, 4), 0);

    trace_reader_close(r);
    trace_writer_close(w);
}

/* ---- the rings once they have wrapped ----------------------------------- */

static void test_stop_ring(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_reader_t *r = open_reader();
    static trace_state_t got[64];
    uint64_t serials[64];

    for (uint64_t scan = 0; scan < 80; ++scan) {
        trace_state_t s = scan_of(scan);
        s.diag.state = (scan & 1u) ? PLC_DIAG_STOPPED : PLC_DIAG_RUNNING;
        trace_writer_scan(w, &s);
    }
    CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, 64), 32);
    for (uint64_t k = 0; k < 32; ++k) {
        CHECK_EQ_INT(serials[k], 9 + k);
        CHECK_EQ_INT(got[k].scan, 2 * (9 + k) - 1);
    }

    /* A small buffer gets the oldest first, so the caller can go on from it. */
    CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, 3), 3);
    CHECK_EQ_INT(serials[0], 9);
    CHECK_EQ_INT(serials[2], 11);

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_event_ring(void) {
    trace_writer_t *w = open_writer(100, 0);
    trace_reader_t *r = open_reader();

    for (uint64_t scan = 0; scan < 700; ++scan) {   /* 700 x 100 = 70,000 */
        trace_state_t s = scan_of(scan);
        memset(s.i, (int)(1 + scan % 2), 100);
        trace_writer_scan(w, &s);
    }
    uint64_t lost = 0;
    CHECK_EQ_INT(trace_reader_events(r, 0, g_events, TRACE_EVENTS + 16u, &lost),
                 TRACE_EVENTS);
    CHECK_EQ_INT(lost, 4464);
    for (size_t k = 0; k < TRACE_EVENTS; ++k) {
        if (g_events[k].seq != 4465 + k) {
            CHECK_EQ_INT(g_events[k].seq, 4465 + k);
            break;
        }
    }

    /* The same through a small buffer: the loss is told once, with the first
     * events after it, and the pieces join up. */
    uint64_t after = 100, total = 0, lost_total = 0;
    for (;;) {
        const size_t n = trace_reader_events(r, after, g_events, 999, &lost);
        lost_total += lost;
        if (n == 0) break;
        CHECK_EQ_INT(g_events[0].seq, after + lost + 1);
        after = g_events[n - 1].seq;
        total += n;
    }
    CHECK_EQ_INT(after, 70000);
    CHECK_EQ_INT(total, TRACE_EVENTS);
    CHECK_EQ_INT(lost_total, 4364);

    /* No room is not a loss, and neither is a position from another run. */
    CHECK_EQ_INT(trace_reader_events(r, 0, g_events, 0, &lost), 0);
    CHECK_EQ_INT(lost, 0);
    lost = 7;
    CHECK_EQ_INT(trace_reader_events(r, UINT64_MAX, g_events, 10, &lost), 0);
    CHECK_EQ_INT(lost, 0);

    trace_reader_close(r);
    trace_writer_close(w);
}

static uint32_t xorshift(uint32_t *x) {
    *x ^= *x << 13;
    *x ^= *x >> 17;
    *x ^= *x << 5;
    return *x;
}

static void test_replay_inputs(void) {
    enum { SCANS = 500, BYTES = 11 };
    static uint8_t wrote[SCANS][BYTES];
    static int64_t at[SCANS];
    trace_writer_t *w = open_writer(BYTES, 0);
    trace_reader_t *r = open_reader();

    uint32_t rnd = 2463534242u;
    int64_t now = 123456789;
    uint8_t image[BYTES] = {0};
    for (uint32_t scan = 0; scan < SCANS; ++scan) {
        const uint32_t changes = xorshift(&rnd) % 4u;
        for (uint32_t k = 0; k < changes; ++k) {
            image[xorshift(&rnd) % BYTES] = (uint8_t)xorshift(&rnd);
        }
        now += 1 + xorshift(&rnd) % 20000000u;

        trace_state_t s = scan_of(scan);
        s.mono_ns = now;
        memcpy(s.i, image, BYTES);
        memcpy(wrote[scan], image, BYTES);
        at[scan] = now;
        trace_writer_scan(w, &s);
    }

    const size_t n = all_events(r);
    size_t next = 0;
    memset(image, 0, sizeof(image));
    for (uint32_t scan = 0; scan < SCANS; ++scan) {
        for (; next < n && g_events[next].scan == scan; ++next) {
            image[g_events[next].offset] = (uint8_t)g_events[next].after;
        }
        int64_t mono_ns = 0;
        CHECK_EQ_INT(trace_reader_scan_time(r, scan, &mono_ns), PLC_OK);
        CHECK_EQ_INT(mono_ns, at[scan]);
        CHECK_MEM_EQ(image, wrote[scan], BYTES);
    }
    CHECK_EQ_INT(next, n);

    trace_reader_close(r);
    trace_writer_close(w);
}

static void test_scan_ring(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_reader_t *r = open_reader();
    int64_t t = 0;
    CHECK_EQ_INT(trace_reader_scan_time(r, 0, &t), PLC_ERR_NOTFOUND);

    trace_state_t s = scan_of(0);
    for (uint64_t scan = 0; scan < TRACE_SCANS + 10u; ++scan) {
        s.scan = scan;
        s.mono_ns = 5000 + (int64_t)scan * 10;
        trace_writer_scan(w, &s);
    }
    for (uint64_t scan = 0; scan < 10; ++scan) {
        CHECK_EQ_INT(trace_reader_scan_time(r, scan, &t), PLC_ERR_NOTFOUND);
    }
    CHECK_EQ_INT(trace_reader_scan_time(r, 10, &t), PLC_OK);
    CHECK_EQ_INT(t, 5100);
    CHECK_EQ_INT(trace_reader_scan_time(r, TRACE_SCANS + 9u, &t), PLC_OK);
    CHECK_EQ_INT(t, 5000 + (int64_t)(TRACE_SCANS + 9u) * 10);
    CHECK_EQ_INT(trace_reader_scan_time(r, TRACE_SCANS + 10u, &t), PLC_ERR_NOTFOUND);
    CHECK_EQ_INT(trace_reader_scan_time(r, UINT64_MAX, &t), PLC_ERR_NOTFOUND);

    trace_reader_close(r);
    trace_writer_close(w);
}

/* A scan that was never recorded has no time, rather than the time of
 * whichever scan last used its slot. */
static void test_scan_gap(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_reader_t *r = open_reader();
    int64_t t = 0;

    trace_state_t s = scan_of(5);
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_scan_time(r, 4, &t), PLC_ERR_NOTFOUND);
    CHECK_EQ_INT(trace_reader_scan_time(r, 5, &t), PLC_OK);
    CHECK_EQ_INT(t, s.mono_ns);

    s = scan_of(8);
    trace_writer_scan(w, &s);
    CHECK_EQ_INT(trace_reader_scan_time(r, 6, &t), PLC_ERR_NOTFOUND);
    CHECK_EQ_INT(trace_reader_scan_time(r, 7, &t), PLC_ERR_NOTFOUND);
    CHECK_EQ_INT(trace_reader_scan_time(r, 8, &t), PLC_OK);
    CHECK_EQ_INT(t, s.mono_ns);

    trace_reader_close(r);
    trace_writer_close(w);
}

/* ---- opening what is not, or not yet, a trace ---------------------------- */

static void test_abi_mismatch(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_region_t *m = map_rw();
    CHECK(m != NULL);
    trace_reader_t *r = NULL;
    if (m) {
        m->abi_version = TRACE_ABI_VERSION + 1u;
        CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_PROTO);
        m->abi_version = TRACE_ABI_VERSION;
        m->layout_bytes++;
        CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_PROTO);
        m->layout_bytes--;
        m->info.input_bytes = TRACE_IMAGE_MAX + 1u;
        CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_PROTO);
        CHECK(r == NULL);
        munmap(m, sizeof(*m));
    }
    trace_writer_close(w);
}

/* The states a region passes through while its writer is starting. */
static void test_half_initialised(void) {
    trace_reader_t *r = NULL;
    const int fd = shm_open(g_name, O_CREAT | O_EXCL | O_RDWR, 0600);
    CHECK(fd >= 0);
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_NOTFOUND);   /* empty */

    CHECK_EQ_INT(ftruncate(fd, (off_t)sizeof(trace_region_t)), 0);
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_NOTFOUND);   /* no magic */

    /* Shorter than the layout, yet with a magic: some other version's. Mapping
     * it whole and reading on would be a SIGBUS. */
    CHECK_EQ_INT(ftruncate(fd, 4096), 0);
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_NOTFOUND);
    const uint32_t head[4] = {TRACE_MAGIC, TRACE_ABI_VERSION,
                              (uint32_t)sizeof(trace_region_t), 0};
    CHECK_EQ_INT(pwrite(fd, head, sizeof(head), 0), sizeof(head));
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_ERR_PROTO);
    CHECK(r == NULL);

    close(fd);
    shm_unlink(g_name);
}

static void test_replaced_region(void) {
    trace_writer_t *w = open_writer(1, 1);
    trace_reader_t *old = open_reader();
    CHECK(trace_reader_is_current(old));
    trace_state_t s = scan_of(0);
    trace_writer_scan(w, &s);

    trace_writer_close(w);
    CHECK(!trace_reader_is_current(old));

    info_of(1, 1);
    g_info.boot_id = 78;
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, &g_info), PLC_OK);
    CHECK(!trace_reader_is_current(old));
    trace_reader_t *new = open_reader();
    CHECK(trace_reader_is_current(new));
    CHECK_EQ_INT(trace_reader_info(old)->boot_id, 77);
    CHECK_EQ_INT(trace_reader_info(new)->boot_id, 78);

    /* The old region is gone by name only; what it holds can still be read. */
    trace_state_t got;
    CHECK_EQ_INT(trace_reader_state(old, &got), PLC_OK);
    CHECK_EQ_INT(trace_reader_state(new, &got), PLC_ERR_AGAIN);

    trace_reader_close(old);
    trace_reader_close(new);
    trace_writer_close(w);
}

static void test_reader_is_read_only(void) {
    trace_writer_t *w = open_writer(4, 4);
    for (uint64_t scan = 0; scan < 50; ++scan) {
        trace_reader_t *r = open_reader();
        trace_state_t s = scan_of(scan), got;
        s.i[0] = (uint8_t)scan;
        trace_writer_scan(w, &s);
        CHECK_EQ_INT(trace_reader_state(r, &got), PLC_OK);
        CHECK_EQ_INT(got.scan, scan);
        trace_reader_close(r);
    }

    /* The name is still there, and leads to the same region. */
    trace_reader_t *r = open_reader();
    CHECK(trace_reader_is_current(r));

    /* The kernel's word that the reader could not write if it tried. */
    FILE *maps = fopen("/proc/self/maps", "r");
    CHECK(maps != NULL);
    int read_only = 0;
    char line[512];
    while (maps && fgets(line, sizeof(line), maps)) {
        if (strstr(line, g_name + 1) && strstr(line, " r--s ")) read_only++;
    }
    if (maps) fclose(maps);
    CHECK_EQ_INT(read_only, 1);

    /* An attached reader holds no lock, or the next PLC of this name would be
     * refused as a duplicate. */
    trace_writer_close(w);
    w = open_writer(4, 4);
    trace_reader_close(r);
    trace_writer_close(w);
}

/* ---- reading while the writer writes ------------------------------------- */

#define RACE_BYTES 64u

/* Every value in a scan follows from its number, so one read can be checked
 * without knowing what else the writer has done. */
static void fill_race_scan(trace_state_t *s, uint64_t scan) {
    s->scan    = scan;
    s->mono_ns = (int64_t)scan * 1000 + 7;
    s->wall_ns = (int64_t)scan * 3;
    memset(s->i, (int)(scan & 0xFFu), RACE_BYTES);
    memset(s->q, (int)(scan & 0xFFu), RACE_BYTES);
    s->diag.state = (scan & 1u) ? PLC_DIAG_STOPPED : PLC_DIAG_RUNNING;
    s->diag.step  = (uint16_t)scan;
    /* The counts vary too: they decide how much of a slot is read. */
    s->diag.cond_count = (uint32_t)(scan % (PLC_DIAG_MAX_ACTIVE + 1));
    for (uint32_t k = 0; k < s->diag.cond_count; ++k) {
        s->diag.conds[k].id = (uint16_t)(scan + k);
    }
    s->diag.cause_count = (uint32_t)(scan % (PLC_DIAG_MAX_AT_STOP + 1));
    for (uint32_t k = 0; k < s->diag.cause_count; ++k) {
        s->diag.causes[k] = (uint16_t)(scan + k);
    }
}

static int race_scan_is_whole(const trace_state_t *got) {
    trace_state_t want;
    memset(&want, 0, sizeof(want));
    fill_race_scan(&want, got->scan);
    return memcmp(got, &want, sizeof(want)) == 0;
}

/* A writer in its own process, scanning flat out until it is killed. */
static pid_t start_race_writer(void) {
    const pid_t parent = getpid();
    const pid_t pid = fork();
    if (pid == 0) {
        /* Not to outlive a parent that ctest has timed out. */
        prctl(PR_SET_PDEATHSIG, SIGKILL);
        if (getppid() != parent) _exit(1);
        trace_writer_t *w = NULL;
        if (trace_writer_open(&w, g_instance, info_of(RACE_BYTES, RACE_BYTES)) != PLC_OK) {
            _exit(2);
        }
        trace_state_t s;
        memset(&s, 0, sizeof(s));
        for (uint64_t scan = 0;; ++scan) {
            fill_race_scan(&s, scan);
            trace_writer_scan(w, &s);
        }
    }
    return pid;
}

static int64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static trace_reader_t *wait_for_race_writer(void) {
    const int64_t deadline = now_ms() + 10000;
    trace_reader_t *r = NULL;
    trace_state_t s;
    while (now_ms() < deadline) {
        if (!r) (void)trace_reader_open(&r, g_instance);
        if (r && trace_reader_state(r, &s) == PLC_OK) return r;
        usleep(500);
    }
    trace_reader_close(r);
    return NULL;
}

/* SIGKILL, like a crashed core: no clean-up, and quite possibly mid-write. */
static void kill_race_writer(pid_t pid) {
    kill(pid, SIGKILL);
    int status = 0;
    waitpid(pid, &status, 0);
}

static void test_no_torn_state(void) {
    const pid_t pid = start_race_writer();
    CHECK(pid > 0);
    if (pid <= 0) return;
    trace_reader_t *r = wait_for_race_writer();
    CHECK(r != NULL);

    uint32_t reads = 0, torn = 0, backwards = 0;
    uint64_t first = 0, last = 0;
    const int64_t deadline = now_ms() + 20000;
    while (r && reads < 200000u) {
        trace_state_t s;
        if (trace_reader_state(r, &s) != PLC_OK) {
            /* Allowed while the writer is off the CPU mid-write. */
            if (now_ms() > deadline) break;
            continue;
        }
        if (reads == 0) first = s.scan;
        else if (s.scan < last) backwards++;
        last = s.scan;
        if (!race_scan_is_whole(&s)) torn++;
        reads++;
    }
    CHECK_EQ_INT(reads, 200000);
    CHECK_EQ_INT(torn, 0);
    CHECK_EQ_INT(backwards, 0);
    CHECK(last > first);   /* or the writer was not running and nothing was raced */

    kill_race_writer(pid);
    trace_reader_close(r);
    shm_unlink(g_name);
}

static void test_rings_under_fire(void) {
    const pid_t pid = start_race_writer();
    CHECK(pid > 0);
    if (pid <= 0) return;
    trace_reader_t *r = wait_for_race_writer();
    CHECK(r != NULL);

    uint32_t bad_event = 0, bad_gap = 0, bad_stop = 0, bad_order = 0, bad_time = 0;
    uint64_t events = 0, stops = 0, times = 0, lost_total = 0;
    uint64_t after = 0, stop_after = 0;
    const int64_t end = now_ms() + 700;
    for (uint32_t round = 0; r && now_ms() < end; ++round) {
        /* Every few rounds go back to the oldest end of the ring, which is
         * the end the writer is overwriting. */
        const uint64_t from = (round % 4u == 0) ? 0 : after;
        uint64_t lost = 0;
        const size_t n = trace_reader_events(r, from, g_events, 1u + round % 5000u, &lost);
        if (n == 0 && lost != 0) bad_gap++;
        if (n > 0 && g_events[0].seq != from + lost + 1) bad_gap++;
        for (size_t k = 0; k < n; ++k) {
            const trace_event_t *e = &g_events[k];
            if (e->seq != g_events[0].seq + k) bad_gap++;
            uint32_t want = (uint32_t)(e->scan & 0xFFu);
            if (e->kind == TRACE_EV_STEP) want = (uint16_t)e->scan;
            if (e->kind == TRACE_EV_STATE) {
                want = (e->scan & 1u) ? PLC_DIAG_STOPPED : PLC_DIAG_RUNNING;
            }
            if (e->after != want || e->mono_ns != (int64_t)e->scan * 1000 + 7) bad_event++;
        }
        events += n;
        lost_total += lost;
        if (n > 0 && g_events[n - 1].seq > after) after = g_events[n - 1].seq;

        static trace_state_t got[TRACE_STOPS];
        uint64_t serials[TRACE_STOPS];
        const size_t m = trace_reader_stops(r, stop_after, serials, got, TRACE_STOPS);
        for (size_t k = 0; k < m; ++k) {
            /* The n-th stop is scan 2n - 1. */
            if (got[k].scan != 2 * serials[k] - 1 || !race_scan_is_whole(&got[k])) bad_stop++;
            if (serials[k] <= stop_after) bad_order++;
            stop_after = serials[k];
        }
        stops += m;

        /* Both ends of the time ring: the newest, and the one about to go. */
        trace_state_t s;
        if (trace_reader_state(r, &s) != PLC_OK) continue;
        for (uint64_t k = 0; k < 64; ++k) {
            const uint64_t scan = (s.scan >= TRACE_SCANS) ? s.scan - TRACE_SCANS + k : s.scan;
            int64_t t = 0;
            if (trace_reader_scan_time(r, scan, &t) != PLC_OK) continue;
            if (t != (int64_t)scan * 1000 + 7) bad_time++;
            times++;
        }
    }
    CHECK_EQ_INT(bad_event, 0);
    CHECK_EQ_INT(bad_gap, 0);
    CHECK_EQ_INT(bad_stop, 0);
    CHECK_EQ_INT(bad_order, 0);
    CHECK_EQ_INT(bad_time, 0);
    CHECK(events > 0);
    CHECK(stops > 0);
    CHECK(times > 0);
    CHECK(lost_total > 0);   /* the writer did lap the reader */

    /* Killed wherever it happened to be: every call still returns, and what it
     * returns is still whole. */
    kill_race_writer(pid);
    if (r) {
        trace_state_t s;
        const plc_status_t st = trace_reader_state(r, &s);
        CHECK(st == PLC_ERR_AGAIN || (st == PLC_OK && race_scan_is_whole(&s)));
        uint64_t lost = 0;
        const size_t n = trace_reader_events(r, 0, g_events, TRACE_EVENTS, &lost);
        CHECK(n > 0);
        CHECK_EQ_INT(g_events[0].seq, lost + 1);
        CHECK(trace_reader_is_current(r));   /* the name outlives a crash */
    }
    trace_reader_close(r);
    shm_unlink(g_name);
}

/* The one place a kill rarely lands, staged: dead between the two halves of
 * each write. */
static void test_writer_died_mid_write(void) {
    trace_writer_t *w = open_writer(2, 0);
    trace_reader_t *r = open_reader();
    for (uint64_t scan = 0; scan < 80; ++scan) {
        trace_state_t s = scan_of(scan);
        memset(s.i, (int)scan + 1, 2);
        s.diag.state = (scan & 1u) ? PLC_DIAG_STOPPED : PLC_DIAG_RUNNING;
        trace_writer_scan(w, &s);
    }
    trace_region_t *m = map_rw();
    CHECK(m != NULL);
    if (m) {
        atomic_fetch_add(&m->state.lock, 1);
        atomic_fetch_add(&m->stops[8].lock, 1);       /* serial 9, the oldest */
        atomic_store(&m->events[0].w[0], 0);          /* seq 1, the oldest */

        trace_state_t s;
        CHECK_EQ_INT(trace_reader_state(r, &s), PLC_ERR_AGAIN);

        static trace_state_t got[TRACE_STOPS];
        uint64_t serials[TRACE_STOPS];
        CHECK_EQ_INT(trace_reader_stops(r, 0, serials, got, TRACE_STOPS), 31);
        CHECK_EQ_INT(serials[0], 10);

        uint64_t lost = 0;
        CHECK_EQ_INT(trace_reader_events(r, 0, g_events, 5, &lost), 5);
        CHECK_EQ_INT(lost, 1);
        CHECK_EQ_INT(g_events[0].seq, 2);

        /* A hole further on ends the batch, and is told in the next one. */
        atomic_store(&m->events[3].w[0], 0);
        CHECK_EQ_INT(trace_reader_events(r, 1, g_events, 5, &lost), 2);
        CHECK_EQ_INT(lost, 0);
        CHECK_EQ_INT(trace_reader_events(r, 3, g_events, 5, &lost), 5);
        CHECK_EQ_INT(lost, 1);
        CHECK_EQ_INT(g_events[0].seq, 5);

        /* A time slot that has been claimed no longer has its old scan's time,
         * though the scan claiming it was never completed. */
        int64_t t = 0;
        atomic_store(&m->scan_begin, TRACE_SCANS + 5u + 1u);
        CHECK_EQ_INT(trace_reader_scan_time(r, 5, &t), PLC_ERR_NOTFOUND);
        CHECK_EQ_INT(trace_reader_scan_time(r, 6, &t), PLC_OK);
        CHECK_EQ_INT(t, 5060);
        munmap(m, sizeof(*m));
    }
    trace_reader_close(r);
    trace_writer_close(w);
}

int main(void) {
    snprintf(g_instance, sizeof(g_instance), "trace-test-%d", (int)getpid());
    trace_shm_name(g_name, sizeof(g_name), g_instance);
    shm_unlink(g_name);

    test_absent();
    test_open_arguments();
    test_info();
    test_first_scan();
    test_only_used_slots();
    test_changes_only();
    test_first_scan_baseline();
    test_step_and_state();
    test_stop_snapshot();
    test_stop_ring();
    test_event_ring();
    test_replay_inputs();
    test_scan_ring();
    test_scan_gap();
    test_abi_mismatch();
    test_half_initialised();
    test_replaced_region();
    test_reader_is_read_only();
    test_no_torn_state();
    test_rings_under_fire();
    test_writer_died_mid_write();

    shm_unlink(g_name);
    TEST_REPORT("test_trace");
}
