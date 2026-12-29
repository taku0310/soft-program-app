/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file trace_writer.h
 * @brief Records every scan into shared memory. Used by the PLC core only.
 *
 * One thread writes. Nothing here waits for a reader or depends on one.
 */
#ifndef SOFTPLC_TRACE_WRITER_H
#define SOFTPLC_TRACE_WRITER_H

#include "softplc/plc_status.h"
#include "trace_layout.h"

typedef struct trace_writer trace_writer_t;

/** The region's name, for the writer and the reader alike. */
void trace_shm_name(char *buf, size_t len, const char *instance);

/**
 * @brief Create the region and publish @p info in it.
 *
 * @return ::PLC_OK; ::PLC_ERR_INVAL if an image is larger than
 *         ::TRACE_IMAGE_MAX or a count is beyond its array; ::PLC_ERR_STATE if
 *         a running process already owns the name; otherwise as
 *         plc_shm_create(). @p out is NULL on failure.
 */
plc_status_t trace_writer_open(trace_writer_t **out, const char *instance, const trace_info_t *info);

/**
 * @brief Record one scan, on the scan thread.
 *
 * Does not allocate, log or make a system call. The first scan is recorded as
 * a change from all zeroes, so the events alone rebuild the images. Only the
 * conditions, causes and image bytes in use are recorded.
 *
 * Scan numbers are expected to go up by one. After a jump, the times of the
 * scans before it are no longer available.
 */
void trace_writer_scan(trace_writer_t *w, const trace_state_t *s);

/** Remove the region's name. A reader keeps what it has mapped. */
void trace_writer_close(trace_writer_t *w);

#endif /* SOFTPLC_TRACE_WRITER_H */
