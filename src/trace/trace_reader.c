/* SPDX-License-Identifier: Apache-2.0 */
#include "trace_reader.h"

#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include "trace_writer.h"   /* trace_shm_name() */

/* How often to try again after meeting a write in progress. */
#define READ_ATTEMPTS 100

struct trace_reader {
    const trace_region_t *region;
    trace_info_t          info;     /* a copy, so its counts stay as checked */
    dev_t                 dev;      /* the mapping keeps the inode, so its */
    ino_t                 ino;      /* number cannot be reused meanwhile   */
    char                  name[128];
};

static plc_status_t map_region(int fd, const trace_region_t **out, struct stat *st) {
    if (fstat(fd, st) != 0) return PLC_ERR_IO;
    /* The creator names the region first and sizes it afterwards. */
    if ((size_t)st->st_size < sizeof(uint32_t)) return PLC_ERR_NOTFOUND;

    /* A first look without the mapping. The writer reserves the pages between
     * sizing the region and storing the magic; touching one before that would
     * have the reader allocate it, and take SIGBUS on a full /dev/shm. */
    uint32_t magic = 0;
    if (pread(fd, &magic, sizeof(magic), 0) != (ssize_t)sizeof(magic)) return PLC_ERR_IO;
    if (magic == 0) return PLC_ERR_NOTFOUND;
    if (magic != TRACE_MAGIC || (size_t)st->st_size < sizeof(trace_region_t)) {
        return PLC_ERR_PROTO;
    }

    void *p = mmap(NULL, sizeof(trace_region_t), PROT_READ, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) return PLC_ERR_IO;
    const trace_region_t *g = p;
    plc_status_t status = PLC_OK;
    /* The acquire is what makes everything stored before the magic visible;
     * the pread above promises no such thing. */
    if (atomic_load_explicit(&g->magic, memory_order_acquire) != TRACE_MAGIC) {
        status = PLC_ERR_NOTFOUND;
    } else if (g->abi_version != TRACE_ABI_VERSION ||
               g->layout_bytes != sizeof(trace_region_t)) {
        status = PLC_ERR_PROTO;
    }
    if (status != PLC_OK) {
        munmap(p, sizeof(trace_region_t));
        return status;
    }
    *out = g;
    return PLC_OK;
}

plc_status_t trace_reader_open(trace_reader_t **out, const char *instance) {
    if (!out) return PLC_ERR_INVAL;
    *out = NULL;
    trace_reader_t *r = calloc(1, sizeof(*r));
    if (!r) return PLC_ERR_IO;
    trace_shm_name(r->name, sizeof(r->name), instance);

    /* Not plc_shm_attach(), which maps for writing. And no flock() here, not
     * even for a moment: plc_shm_create() takes a held lock to mean that a PLC
     * of this name is running, and would refuse to start a new one. */
    const int fd = shm_open(r->name, O_RDONLY, 0);
    if (fd < 0) {
        const plc_status_t st = (errno == ENOENT) ? PLC_ERR_NOTFOUND : PLC_ERR_IO;
        free(r);
        return st;
    }
    struct stat sb;
    plc_status_t st = map_region(fd, &r->region, &sb);
    close(fd);
    if (st != PLC_OK) {
        free(r);
        return st;
    }
    r->dev = sb.st_dev;
    r->ino = sb.st_ino;

    memcpy(&r->info, &r->region->info, sizeof(r->info));
    if (r->info.input_bytes > TRACE_IMAGE_MAX || r->info.output_bytes > TRACE_IMAGE_MAX ||
        r->info.setting_count > TRACE_SETTINGS || r->info.device_count > TRACE_DEVICES ||
        r->info.defs.step_count > PLC_DIAG_MAX_STEPS ||
        r->info.defs.cond_count > PLC_DIAG_MAX_CONDS ||
        r->info.defs.cause_count > PLC_DIAG_MAX_CAUSES) {
        trace_reader_close(r);
        return PLC_ERR_PROTO;
    }
    *out = r;
    return PLC_OK;
}

bool trace_reader_is_current(const trace_reader_t *r) {
    if (!r) return false;
    const int fd = shm_open(r->name, O_RDONLY, 0);
    if (fd < 0) return false;
    struct stat sb;
    const bool same = fstat(fd, &sb) == 0 && sb.st_dev == r->dev && sb.st_ino == r->ino;
    close(fd);
    return same;
}

const trace_info_t *trace_reader_info(const trace_reader_t *r) {
    return r ? &r->info : NULL;
}

static void copy_out(void *dst, const _Atomic uint64_t *src, size_t bytes) {
    uint8_t *p = dst;
    for (; bytes > 0; ++src) {
        const uint64_t v = atomic_load_explicit(src, memory_order_relaxed);
        const size_t n = bytes < 8 ? bytes : 8;
        memcpy(p, &v, n);
        p += n;
        bytes -= n;
    }
}

/* One attempt. On success *out is whole and *lock is the slot's number. */
static bool read_state(const trace_reader_t *r, const trace_state_slot_t *slot,
                       trace_state_t *out, uint64_t *lock) {
    const uint64_t before = atomic_load_explicit(&slot->lock, memory_order_acquire);
    if (before == 0 || (before & 1u)) return false;

    trace_state_head_t head;
    copy_out(&head, slot->head, sizeof(head));
    /* Not checked yet, so not to be trusted yet: this may be a mixture. */
    if (head.cond_count > PLC_DIAG_MAX_ACTIVE)   head.cond_count = PLC_DIAG_MAX_ACTIVE;
    if (head.cause_count > PLC_DIAG_MAX_AT_STOP) head.cause_count = PLC_DIAG_MAX_AT_STOP;

    memset(out, 0, sizeof(*out));
    copy_out(out->diag.conds, slot->conds, head.cond_count * sizeof(out->diag.conds[0]));
    copy_out(out->diag.causes, slot->causes, head.cause_count * sizeof(out->diag.causes[0]));
    copy_out(out->i, slot->i, r->info.input_bytes);
    copy_out(out->q, slot->q, r->info.output_bytes);

    /* If any load above met a newer write, this one sees that write's lock. */
    atomic_thread_fence(memory_order_acquire);
    if (atomic_load_explicit(&slot->lock, memory_order_relaxed) != before) return false;

    out->scan             = head.scan;
    out->mono_ns          = head.mono_ns;
    out->wall_ns          = head.wall_ns;
    out->io_fault_run     = head.io_fault_run;
    out->stats            = head.stats;
    out->diag.state       = head.state;
    out->diag.step        = (uint16_t)head.step;
    out->diag.in_step     = head.in_step;
    out->diag.cond_count  = head.cond_count;
    out->diag.cause_count = head.cause_count;
    *lock = before;
    return true;
}

plc_status_t trace_reader_state(trace_reader_t *r, trace_state_t *out) {
    if (!r || !out) return PLC_ERR_INVAL;
    trace_state_t got;
    uint64_t lock;
    for (int k = 0; k < READ_ATTEMPTS; ++k) {
        if (read_state(r, &r->region->state, &got, &lock)) {
            memcpy(out, &got, sizeof(got));
            return PLC_OK;
        }
        if (atomic_load_explicit(&r->region->state.lock, memory_order_relaxed) == 0) break;
        /* A write takes longer than looking at the lock a hundred times. */
        sched_yield();
    }
    return PLC_ERR_AGAIN;
}

static bool read_event(const trace_reader_t *r, uint64_t seq, trace_event_t *out) {
    const trace_event_slot_t *slot = &r->region->events[(seq - 1) % TRACE_EVENTS];
    if (atomic_load_explicit(&slot->w[0], memory_order_acquire) != seq) return false;
    trace_event_t e;
    e.seq = seq;
    copy_out((uint8_t *)&e + 8, &slot->w[1], sizeof(e) - 8);
    atomic_thread_fence(memory_order_acquire);
    if (atomic_load_explicit(&slot->w[0], memory_order_relaxed) != seq) return false;
    *out = e;
    return true;
}

size_t trace_reader_events(trace_reader_t *r, uint64_t after, trace_event_t *out, size_t cap, uint64_t *lost) {
    if (lost) *lost = 0;
    if (!r || !out || cap == 0) return 0;

    /* More than one attempt only if the writer laps this loop entirely. */
    for (int k = 0; k < READ_ATTEMPTS; ++k) {
        const uint64_t head = atomic_load_explicit(&r->region->event_head, memory_order_acquire);
        if (after >= head) return 0;
        uint64_t seq = after + 1;
        if (head - after > TRACE_EVENTS) seq = head - TRACE_EVENTS + 1;

        /* Everything up to head was complete, so a slot that does not hold its
         * event is being, or has been, overwritten. Before the first event
         * that is a loss to report. After it, end the batch: the next call
         * starts at the hole and reports it. */
        size_t n = 0;
        for (; seq <= head && n < cap; ++seq) {
            if (read_event(r, seq, &out[n])) n++;
            else if (n > 0) break;
        }
        if (n > 0) {
            if (lost) *lost = out[0].seq - after - 1;
            return n;
        }
    }
    return 0;
}

size_t trace_reader_stops(trace_reader_t *r, uint64_t after, uint64_t *serials, trace_state_t *out, size_t cap) {
    if (!r || !serials || !out) return 0;
    const uint64_t head = atomic_load_explicit(&r->region->stop_head, memory_order_acquire);
    if (after >= head) return 0;
    uint64_t serial = after + 1;
    if (head - after > TRACE_STOPS) serial = head - TRACE_STOPS + 1;

    size_t n = 0;
    for (; serial <= head && n < cap; ++serial) {
        /* One attempt is enough: a published slot is only written again to
         * put another stop there. */
        uint64_t lock;
        if (read_state(r, &r->region->stops[(serial - 1) % TRACE_STOPS], &out[n], &lock) &&
            lock == trace_stop_lock(serial)) {
            serials[n++] = serial;
        }
    }
    return n;
}

plc_status_t trace_reader_scan_time(trace_reader_t *r, uint64_t scan, int64_t *mono_ns) {
    if (!r || !mono_ns) return PLC_ERR_INVAL;
    const trace_region_t *g = r->region;
    if (scan >= atomic_load_explicit(&g->scan_end, memory_order_acquire)) return PLC_ERR_NOTFOUND;
    const int64_t t = atomic_load_explicit(&g->scan_ns[scan % TRACE_SCANS], memory_order_relaxed);

    /* Checked after the load: if that met a newer time, the claim made before
     * storing it is visible here. */
    atomic_thread_fence(memory_order_acquire);
    if (scan < atomic_load_explicit(&g->scan_first, memory_order_relaxed) ||
        atomic_load_explicit(&g->scan_begin, memory_order_relaxed) - scan > TRACE_SCANS) {
        return PLC_ERR_NOTFOUND;
    }
    *mono_ns = t;
    return PLC_OK;
}

void trace_reader_close(trace_reader_t *r) {
    if (!r) return;
    if (r->region) {
        /* munmap() takes a pointer to non-const; the mapping stays read-only. */
        munmap((void *)(uintptr_t)r->region, sizeof(*r->region));
    }
    free(r);
}
