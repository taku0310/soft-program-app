/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file trace_layout.h
 * @brief What the scan trace records, and the shared region it is kept in.
 *
 * One writer, the PLC's scan thread, and any number of readers that map the
 * region read-only. The writer never waits and never learns whether anyone is
 * reading, so a reader has to notice for itself that what it copied was being
 * overwritten: every state and event slot carries a number that says so, and
 * the scan times are guarded by the bounds of their ring.
 *
 * Everything written after start-up is held in _Atomic words and copied with
 * relaxed loads and stores. A plain memcpy would be a data race even though
 * the copy is thrown away afterwards, and the compiler may assume there is
 * none.
 *
 * The region holds no pointers. It is private to the writer and the reader in
 * this directory, and to C: see the check below.
 */
#ifndef SOFTPLC_TRACE_LAYOUT_H
#define SOFTPLC_TRACE_LAYOUT_H

#ifdef __cplusplus
/* The two languages would have to agree on the layout of an atomic. */
#  error "trace_layout.h is C only"
#endif

#include <assert.h>
#include <stdalign.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>

#include "softplc/plc_diag.h"
#include "softplc/plc_runtime.h"

#define TRACE_MAGIC        0x50545243u
#define TRACE_ABI_VERSION  1u
#define TRACE_IMAGE_MAX    512u
#define TRACE_EVENTS       65536u
#define TRACE_SCANS        360000u
#define TRACE_STOPS        32u
#define TRACE_SETTINGS     96u
#define TRACE_DEVICES      16u

enum { TRACE_EV_I = 1, TRACE_EV_Q = 2, TRACE_EV_STEP = 16, TRACE_EV_STATE = 17 };
enum { TRACE_SRC_DEFAULT = 0, TRACE_SRC_FILE = 1, TRACE_SRC_ENV = 2 };

/* ---- what is recorded ---------------------------------------------------- */

typedef struct { char key[64]; char value[256]; uint32_t source; } trace_setting_t;

typedef struct {               /* fixed before the first scan */
    uint64_t boot_id;
    int64_t  start_mono_ns, start_wall_ns;
    uint32_t cycle_us, input_bytes, output_bytes;
    uint32_t setting_count, device_count;
    trace_setting_t settings[TRACE_SETTINGS];
    char     devices[TRACE_DEVICES][256];   /* the nine columns, single-spaced */
    plc_diag_defs_t defs;
} trace_info_t;

typedef struct {               /* one scan, all from that same scan */
    uint64_t scan;
    int64_t  mono_ns, wall_ns; /* mono_ns is ctx.now, the time the program saw */
    uint32_t io_fault_run;     /* consecutive scans whose exchange failed; 0 = fresh */
    plc_runtime_stats_t stats;
    plc_diag_now_t diag;
    uint8_t  i[TRACE_IMAGE_MAX], q[TRACE_IMAGE_MAX];
} trace_state_t;

typedef struct {
    uint64_t seq;              /* 1, 2, 3 ... */
    uint64_t scan;
    int64_t  mono_ns;
    uint16_t offset;
    uint8_t  kind, size;       /* size 1 for I/Q, 2 for STEP, 4 for STATE */
    uint32_t before, after;
} trace_event_t;

/* ---- how it is kept in the region ---------------------------------------- */

#define TRACE_WORDS(bytes) (((bytes) + 7u) / 8u)

/** The fixed-size part of a trace_state_t. The counts in it say how much of
 *  the rest of the slot is in use. */
typedef struct {
    uint64_t scan;
    int64_t  mono_ns, wall_ns, in_step;
    plc_runtime_stats_t stats;
    uint32_t io_fault_run, state, step, cond_count, cause_count;
    uint32_t reserved;         /* keeps the padding out of the region */
} trace_state_head_t;

/** One trace_state_t behind a sequence lock: odd while it is being written.
 *  Split so that only the bytes in use are copied. */
typedef struct {
    _Atomic uint64_t lock;
    _Atomic uint64_t head[TRACE_WORDS(sizeof(trace_state_head_t))];
    _Atomic uint64_t conds[TRACE_WORDS(PLC_DIAG_MAX_ACTIVE * sizeof(plc_diag_active_t))];
    _Atomic uint64_t causes[TRACE_WORDS(PLC_DIAG_MAX_AT_STOP * sizeof(uint16_t))];
    _Atomic uint64_t i[TRACE_WORDS(TRACE_IMAGE_MAX)];
    _Atomic uint64_t q[TRACE_WORDS(TRACE_IMAGE_MAX)];
} trace_state_slot_t;

/** One trace_event_t. w[0] is its seq, or 0 while it is being written. */
typedef struct {
    _Atomic uint64_t w[TRACE_WORDS(sizeof(trace_event_t))];
} trace_event_slot_t;

typedef struct {
    /* These three stay where they are in every version, so that a reader of
     * another version can tell. The magic is stored last, once info is
     * complete; until then the region does not count as published. */
    _Atomic uint32_t magic;
    uint32_t         abi_version;
    uint64_t         layout_bytes;

    trace_info_t info;

    /* The time of scan n is in scan_ns[n % TRACE_SCANS]. A time alone cannot
     * say whose it is, and a tag beside each would double the largest array,
     * so these bound the scans that are there instead: from scan_first up to
     * but not including scan_end, less what scan_begin has already claimed.
     * begin and end are the scan number plus one; they differ only while a
     * time is being written. */
    alignas(64) _Atomic uint64_t scan_begin;
    _Atomic uint64_t scan_end;
    _Atomic uint64_t scan_first;

    _Atomic uint64_t event_head;   /* seq of the newest event, 0 = none   */
    _Atomic uint64_t stop_head;    /* serial of the newest stop, 0 = none */

    alignas(64) trace_state_slot_t state;
    trace_state_slot_t stops[TRACE_STOPS];     /* serial n: (n - 1) % TRACE_STOPS  */
    trace_event_slot_t events[TRACE_EVENTS];   /* seq n:    (n - 1) % TRACE_EVENTS */
    _Atomic int64_t    scan_ns[TRACE_SCANS];
} trace_region_t;

/** The lock value a stop's slot has once that stop is complete. It follows
 *  from how often the slot has been written, so it identifies the serial. */
static inline uint64_t trace_stop_lock(uint64_t serial) {
    return 2u * ((serial - 1u) / TRACE_STOPS + 1u);
}

/* A lock-backed atomic would put a process-local mutex in shared memory, and
 * could not be loaded through a read-only mapping. */
static_assert(ATOMIC_LLONG_LOCK_FREE == 2, "64-bit atomics must be lock-free");
static_assert(ATOMIC_INT_LOCK_FREE == 2, "32-bit atomics must be lock-free");
static_assert(sizeof(_Atomic uint64_t) == 8, "an atomic word must be a plain word");
static_assert(offsetof(trace_event_t, seq) == 0, "seq must be the slot's first word");
/* The three-container set-up gives /dev/shm 16 MiB, for this and the adapters. */
static_assert(sizeof(trace_region_t) <= 8u * 1024u * 1024u, "trace region too large");

#endif /* SOFTPLC_TRACE_LAYOUT_H */
