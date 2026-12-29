/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file json_out.h
 * @brief Trace records as JSON, one line each.
 *
 * Key names and their order are what tools outside this repository read, so
 * they change only together with the "v" every line starts with.
 *
 * Times are whole microseconds. Text comes out as valid UTF-8 whatever went
 * in. Counts and lengths in the records are held to their arrays.
 *
 * Each bool function writes one line and flushes it, and returns false if the
 * stream is in error.
 */
#ifndef SOFTPLC_JSON_OUT_H
#define SOFTPLC_JSON_OUT_H

#include <stdbool.h>
#include <stdio.h>

#include "trace_layout.h"

/** @p s as a JSON string, with the quotes. */
void json_string(FILE *f, const char *s);

bool json_hello(FILE *f, const char *instance, const trace_info_t *info);
bool json_state(FILE *f, const trace_info_t *info, const trace_state_t *s);
bool json_stop(FILE *f, const trace_info_t *info, uint64_t serial, const trace_state_t *s);
bool json_events(FILE *f, const trace_event_t *ev, size_t n, uint64_t lost);

/** A line that only says why there is nothing else: waiting, stalled, error. */
bool json_status(FILE *f, const char *type, const char *reason);

#endif /* SOFTPLC_JSON_OUT_H */
