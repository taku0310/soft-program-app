/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file softplc_trace.h
 * @brief Has every scan of the PLC process recorded, if `[core] trace` is on.
 */
#ifndef SOFTPLC_TRACE_H
#define SOFTPLC_TRACE_H

#include <stddef.h>
#include <stdint.h>

#include "softplc/plc_runtime.h"

typedef struct softplc_trace softplc_trace_t;

/**
 * @brief Collect the settings in force, publish them and start recording.
 *
 * Call it once the program is registered and before the first scan.  @p role
 * is the role in force and @p cycle_us the period; @p i_bytes and @p q_bytes
 * are how much of %I and %Q the adapters use, and only that is recorded.
 *
 * Being unable to record is no reason not to run, so it is logged and that is
 * all.
 *
 * @return NULL when the trace is off or cannot be opened.
 */
softplc_trace_t *softplc_trace_start(plc_runtime_t *rt, const char *instance,
                                     const char *role, uint32_t cycle_us,
                                     size_t i_bytes, size_t q_bytes);

/** Stop recording and remove the region's name.  Call it before the runtime is
 *  destroyed.  NULL does nothing. */
void softplc_trace_stop(softplc_trace_t *t);

#endif /* SOFTPLC_TRACE_H */
