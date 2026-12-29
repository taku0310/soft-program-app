/* SPDX-License-Identifier: Apache-2.0 */
#include "trace_writer.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "softplc/ipc/shm.h"

struct trace_writer {
    plc_shm_t       shm;
    trace_region_t *region;
    uint32_t        input_bytes, output_bytes;

    /* The previous scan and the cursors, kept here so that nothing the scan
     * thread does depends on what is in shared memory. */
    uint8_t  i[TRACE_IMAGE_MAX], q[TRACE_IMAGE_MAX];
    uint16_t step;
    uint32_t state;
    uint64_t events, stops, states;
    uint64_t scan_end;
};

void trace_shm_name(char *buf, size_t len, const char *instance) {
    if (!buf || len == 0) return;
    if (!instance || !*instance) instance = "default";
    snprintf(buf, len, "/softplc.%s.trace", instance);
}

plc_status_t trace_writer_open(trace_writer_t **out, const char *instance, const trace_info_t *info) {
    if (!out) return PLC_ERR_INVAL;
    *out = NULL;
    if (!info ||
        info->input_bytes > TRACE_IMAGE_MAX || info->output_bytes > TRACE_IMAGE_MAX ||
        info->setting_count > TRACE_SETTINGS || info->device_count > TRACE_DEVICES ||
        info->defs.step_count > PLC_DIAG_MAX_STEPS ||
        info->defs.cond_count > PLC_DIAG_MAX_CONDS ||
        info->defs.cause_count > PLC_DIAG_MAX_CAUSES) {
        return PLC_ERR_INVAL;
    }

    trace_writer_t *w = calloc(1, sizeof(*w));
    if (!w) return PLC_ERR_NOMEM;

    char name[sizeof(w->shm.name)];
    trace_shm_name(name, sizeof(name), instance);
    const plc_status_t st = plc_shm_create(&w->shm, name, sizeof(trace_region_t));
    if (st != PLC_OK) {
        free(w);
        return st;
    }

    trace_region_t *g = w->shm.base;
    w->region       = g;
    w->input_bytes  = info->input_bytes;
    w->output_bytes = info->output_bytes;

    /* The region has a name already, so a reader may be looking at it. It
     * goes by the magic alone, and the release makes the rest visible first. */
    g->abi_version  = TRACE_ABI_VERSION;
    g->layout_bytes = sizeof(*g);
    memcpy(&g->info, info, sizeof(g->info));
    atomic_store_explicit(&g->magic, TRACE_MAGIC, memory_order_release);

    *out = w;
    return PLC_OK;
}

/* Whole words, the last one padded with zeroes. The bytes in between are the
 * reader's business only once the slot's number says they are complete. */
static void copy_in(_Atomic uint64_t *dst, const void *src, size_t bytes) {
    const uint8_t *p = src;
    for (; bytes >= 8; bytes -= 8, p += 8) {
        uint64_t v;
        memcpy(&v, p, 8);
        atomic_store_explicit(dst++, v, memory_order_relaxed);
    }
    if (bytes > 0) {
        uint64_t v = 0;
        memcpy(&v, p, bytes);
        atomic_store_explicit(dst, v, memory_order_relaxed);
    }
}

/* @p lock is the even value to leave behind; the slot holds lock - 2 now. */
static void write_state(const trace_writer_t *w, trace_state_slot_t *slot,
                        uint64_t lock, const trace_state_t *s) {
    trace_state_head_t head = {
        .scan         = s->scan,
        .mono_ns      = s->mono_ns,
        .wall_ns      = s->wall_ns,
        .in_step      = s->diag.in_step,
        .stats        = s->stats,
        .io_fault_run = s->io_fault_run,
        .state        = s->diag.state,
        .step         = s->diag.step,
        .cond_count   = s->diag.cond_count,
        .cause_count  = s->diag.cause_count,
    };
    if (head.cond_count > PLC_DIAG_MAX_ACTIVE)   head.cond_count = PLC_DIAG_MAX_ACTIVE;
    if (head.cause_count > PLC_DIAG_MAX_AT_STOP) head.cause_count = PLC_DIAG_MAX_AT_STOP;

    atomic_store_explicit(&slot->lock, lock - 1, memory_order_relaxed);
    /* A reader that sees any word written below also sees the odd lock when
     * it looks again. Pairs with the acquire fence in the reader. */
    atomic_thread_fence(memory_order_release);
    copy_in(slot->head, &head, sizeof(head));
    copy_in(slot->conds, s->diag.conds, head.cond_count * sizeof(s->diag.conds[0]));
    copy_in(slot->causes, s->diag.causes, head.cause_count * sizeof(s->diag.causes[0]));
    copy_in(slot->i, s->i, w->input_bytes);
    copy_in(slot->q, s->q, w->output_bytes);
    atomic_store_explicit(&slot->lock, lock, memory_order_release);
}

static void write_scan_time(trace_writer_t *w, uint64_t scan, int64_t mono_ns) {
    trace_region_t *g = w->region;
    const int restart = (scan != w->scan_end || scan == 0);
    w->scan_end = scan + 1;

    /* Claim the slot before overwriting it: the scan that had it is gone from
     * here on, even to a reader that has already decided it is in range. */
    atomic_store_explicit(&g->scan_begin, scan + 1, memory_order_relaxed);
    if (restart) atomic_store_explicit(&g->scan_first, scan, memory_order_relaxed);
    atomic_thread_fence(memory_order_release);
    atomic_store_explicit(&g->scan_ns[scan % TRACE_SCANS], mono_ns, memory_order_relaxed);
    atomic_store_explicit(&g->scan_end, scan + 1, memory_order_release);
}

static void write_event(trace_writer_t *w, const trace_state_t *s, uint8_t kind,
                        uint8_t size, uint32_t offset, uint32_t before, uint32_t after) {
    trace_event_t e;
    memset(&e, 0, sizeof(e));   /* the padding goes into the region too */
    e.seq     = ++w->events;
    e.scan    = s->scan;
    e.mono_ns = s->mono_ns;
    e.offset  = (uint16_t)offset;
    e.kind    = kind;
    e.size    = size;
    e.before  = before;
    e.after   = after;

    trace_event_slot_t *slot = &w->region->events[(e.seq - 1) % TRACE_EVENTS];
    atomic_store_explicit(&slot->w[0], 0, memory_order_relaxed);
    atomic_thread_fence(memory_order_release);
    copy_in(&slot->w[1], (const uint8_t *)&e + 8, sizeof(e) - 8);
    atomic_store_explicit(&slot->w[0], e.seq, memory_order_release);
}

static void write_image_changes(trace_writer_t *w, const trace_state_t *s, uint8_t kind,
                                uint8_t *prev, const uint8_t *now, uint32_t bytes) {
    if (memcmp(prev, now, bytes) == 0) return;   /* most scans */
    for (uint32_t k = 0; k < bytes; ++k) {
        if (prev[k] != now[k]) write_event(w, s, kind, 1, k, prev[k], now[k]);
    }
    memcpy(prev, now, bytes);
}

void trace_writer_scan(trace_writer_t *w, const trace_state_t *s) {
    if (!w || !s) return;
    trace_region_t *g = w->region;

    /* The state goes last. A reader that has seen scan n there finds n's
     * time, events and stop already in place, and one that has seen an event
     * finds the time of its scan. */
    write_scan_time(w, s->scan, s->mono_ns);

    const uint64_t events_before = w->events;
    write_image_changes(w, s, TRACE_EV_I, w->i, s->i, w->input_bytes);
    write_image_changes(w, s, TRACE_EV_Q, w->q, s->q, w->output_bytes);
    if (s->diag.step != w->step) {
        write_event(w, s, TRACE_EV_STEP, 2, 0, w->step, s->diag.step);
    }
    if (s->diag.state != w->state) {
        write_event(w, s, TRACE_EV_STATE, 4, 0, w->state, s->diag.state);
    }
    /* Once per scan, so that a reader gets a scan's changes together. */
    if (w->events != events_before) {
        atomic_store_explicit(&g->event_head, w->events, memory_order_release);
    }

    if (s->diag.state == PLC_DIAG_STOPPED && w->state != PLC_DIAG_STOPPED) {
        const uint64_t serial = ++w->stops;
        write_state(w, &g->stops[(serial - 1) % TRACE_STOPS], trace_stop_lock(serial), s);
        atomic_store_explicit(&g->stop_head, serial, memory_order_release);
    }
    w->step  = s->diag.step;
    w->state = s->diag.state;

    write_state(w, &g->state, 2 * ++w->states, s);
}

void trace_writer_close(trace_writer_t *w) {
    if (!w) return;
    plc_shm_close(&w->shm);
    free(w);
}
