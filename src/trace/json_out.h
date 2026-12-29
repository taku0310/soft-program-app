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
 *
 * What a consumer of the lines has to know:
 *  - Before event 1 the image is all zero, the step 0 and the state "none".
 *    Where events were lost, go by each later event's "before", and
 *    for what did not change again, by the next "state" line.
 *  - A "state" or "stop" line can be newer than the "events" written so far,
 *    as they are read one after another: apply events by scan number, not by
 *    line order.
 *  - Skip line types and event kinds you do not know.
 *  - In "settings", the core's own are the values in force. Any other is as
 *    written, with its origin, so a bad value does not show as one; those left
 *    at their default are absent. The value is "(hidden)" where the name looks
 *    like that of a secret (a token, password, key and so on).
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
