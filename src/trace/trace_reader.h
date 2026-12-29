/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file trace_reader.h
 * @brief Reads the scan trace of a running PLC without being able to touch it.
 *
 * The region is mapped read-only and never locked, so a reader that is slow,
 * stopped or killed is nothing to the PLC. No call here blocks, whatever state
 * the writer is in, and none returns a mixture of two scans.
 *
 * A PLC that has exited or been replaced stays readable through the reader
 * that had it open; trace_reader_is_current() tells.
 */
#ifndef SOFTPLC_TRACE_READER_H
#define SOFTPLC_TRACE_READER_H

#include <stdbool.h>

#include "softplc/plc_status.h"
#include "trace_layout.h"

typedef struct trace_reader trace_reader_t;

/**
 * @brief Open the trace of @p instance. Does not log: it is meant to be polled.
 *
 * @return ::PLC_OK; ::PLC_ERR_NOTFOUND if there is none or it is still being
 *         set up; ::PLC_ERR_PROTO if it has another version or size;
 *         ::PLC_ERR_IO for anything else. @p out is NULL on failure.
 */
plc_status_t trace_reader_open(trace_reader_t **out, const char *instance);

bool trace_reader_is_current(const trace_reader_t *r);  /* the name still leads to this region */

/** Valid until trace_reader_close(). Its counts are within their arrays. */
const trace_info_t *trace_reader_info(const trace_reader_t *r);

/**
 * @brief The latest scan. Conditions, causes and image bytes that are not in
 *        use are zero.
 *
 * @return ::PLC_OK; ::PLC_ERR_AGAIN if no scan has been recorded yet, or if
 *         every attempt met a write in progress - for good, if the writer died
 *         in one. @p out is written only on ::PLC_OK.
 */
plc_status_t trace_reader_state(trace_reader_t *r, trace_state_t *out);

/**
 * @brief Up to @p cap events after @p after, oldest first and without a gap.
 *
 * To go on, pass the seq of the last event returned. @p lost is how many
 * events between @p after and out[0] have been overwritten, so it is 0 when
 * nothing is returned, and adding it up over such calls counts each once.
 */
size_t trace_reader_events(trace_reader_t *r, uint64_t after, trace_event_t *out, size_t cap, uint64_t *lost);

/**
 * @brief Up to @p cap stops with a serial after @p after, oldest first: the
 *        scan in which the program stopped. A gap in @p serials is a stop that
 *        has been overwritten.
 */
size_t trace_reader_stops(trace_reader_t *r, uint64_t after, uint64_t *serials, trace_state_t *out, size_t cap);

/** @return ::PLC_OK, or ::PLC_ERR_NOTFOUND if @p scan has left the ring or has
 *          not been recorded. */
plc_status_t trace_reader_scan_time(trace_reader_t *r, uint64_t scan, int64_t *mono_ns);

void trace_reader_close(trace_reader_t *r);

#endif /* SOFTPLC_TRACE_READER_H */
