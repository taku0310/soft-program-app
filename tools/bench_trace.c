/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file bench_trace.c
 * @brief What recording one scan costs the scan thread.
 *
 * The trace runs inside the PLC's cycle, so its cost has a budget: 20 us on
 * average and 100 us at the 99.9th percentile. This takes the worst ordinary
 * case - 64 bytes each of %I and %Q, all of them changed in every scan, so 128
 * events - and calls the writer back to back.
 *
 * The largest value is printed but not checked. Without a real-time kernel it
 * tells how long the host took the CPU away, not what the writer did. For the
 * same reason, run it with nothing else going on.
 *
 * Usage: bench_trace [--check]     --check: exit 1 if over budget
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "trace_writer.h"

#define SCANS       100000u
#define IMAGE_BYTES 64u
#define CONDITIONS  8u

#define MEAN_BUDGET_US 20.0
#define P999_BUDGET_US 100.0

static int64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static int by_value(const void *a, const void *b) {
    const int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    const int check = (argc == 2 && strcmp(argv[1], "--check") == 0);
    if (argc > 1 && !check) {
        fprintf(stderr, "usage: %s [--check]\n", argv[0]);
        return EXIT_FAILURE;
    }

    static trace_info_t info;
    info.input_bytes = info.output_bytes = IMAGE_BYTES;

    char instance[64];
    snprintf(instance, sizeof(instance), "benchtrace%d", (int)getpid());
    trace_writer_t *w = NULL;
    const plc_status_t st = trace_writer_open(&w, instance, &info);
    if (st != PLC_OK) {
        fprintf(stderr, "cannot open the trace: %s\n", plc_strerror(st));
        return EXIT_FAILURE;
    }

    static trace_state_t s;
    static int64_t took[SCANS];
    s.diag.state = PLC_DIAG_RUNNING;
    s.diag.cond_count = CONDITIONS;
    int64_t sum = 0;
    for (uint32_t n = 0; n < SCANS; ++n) {
        s.scan    = n;
        s.mono_ns = now_ns();
        memset(s.i, (int)(n + 1u) & 0xFF, IMAGE_BYTES);
        memset(s.q, (int)(n + 1u) & 0xFF, IMAGE_BYTES);
        for (uint32_t k = 0; k < CONDITIONS; ++k) {
            plc_diag_active_t *c = &s.diag.conds[k];
            c->id   = (uint16_t)k;
            c->kind = PLC_DIAG_ADVANCE;
            c->ok   = (uint8_t)((n + k) & 1u);
            memcpy(c->value, c->ok ? "ON" : "OFF", c->ok ? 3 : 4);
        }

        const int64_t t0 = now_ns();
        trace_writer_scan(w, &s);
        took[n] = now_ns() - t0;
        sum += took[n];
    }
    trace_writer_close(w);

    qsort(took, SCANS, sizeof(took[0]), by_value);
    const double mean = (double)sum / SCANS / 1000.0;
    /* 999 in 1000 scans took this long or less. */
    const double p999 = (double)took[SCANS / 1000u * 999u - 1u] / 1000.0;
    printf("mean_us=%.1f p99.9_us=%.1f max_us=%.1f\n",
           mean, p999, (double)took[SCANS - 1u] / 1000.0);

    return (check && (mean > MEAN_BUDGET_US || p999 > P999_BUDGET_US))
        ? EXIT_FAILURE : EXIT_SUCCESS;
}
