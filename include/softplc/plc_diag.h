/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file plc_diag.h
 * @brief Diagnostics a PLC program reports about itself: which step it is in,
 *        what it is waiting for, and why it stopped.
 *
 * Register every step, condition and cause once, then report the current ones
 * each scan:
 *
 *     plc_diag_begin(d, state, step, in_step);
 *     plc_diag_cond (d, ...);      any number of times
 *     plc_diag_cause(d, id);       any number of times
 *
 * The runtime owns one instance, see plc_runtime_diag().  Reporting never
 * fails and never feeds back into control.  An id that was not registered is
 * recorded as it is.
 *
 * The instance has room for one report per scan, so only one program should
 * report: a second plc_diag_begin() in a scan discards the conditions and
 * causes of the first.
 *
 * Text is never truncated at registration: a NULL or over-long string is
 * refused with ::PLC_ERR_INVAL.  The *_MAX sizes are bytes including the NUL.
 */
#ifndef SOFTPLC_PLC_DIAG_H
#define SOFTPLC_PLC_DIAG_H

#include "softplc/plc_status.h"
#include "softplc/plc_types.h"

#ifdef __cplusplus
extern "C" {
#endif

#define PLC_DIAG_MAX_STEPS   64
#define PLC_DIAG_MAX_CONDS  128
#define PLC_DIAG_MAX_CAUSES  64
#define PLC_DIAG_MAX_ACTIVE  32   /* conditions passed in one scan */
#define PLC_DIAG_MAX_AT_STOP  8   /* causes passed in one scan     */
#define PLC_DIAG_NAME_MAX    64   /* bytes, with the NUL */
#define PLC_DIAG_TEXT_MAX   192
#define PLC_DIAG_VALUE_MAX   32

/** What the program is doing in this scan. */
typedef enum {
    PLC_DIAG_NONE = 0,      /**< the program has not reported anything */
    PLC_DIAG_WAIT_LINK,     /**< waiting for the I/O link              */
    PLC_DIAG_RUNNING,
    PLC_DIAG_STOPPED
} plc_diag_state_t;

/** What a condition is needed for. */
typedef enum {
    PLC_DIAG_ADVANCE = 1,   /**< needed to leave the step  */
    PLC_DIAG_KEEP    = 2    /**< needed to keep running    */
} plc_diag_kind_t;

typedef struct {
    uint16_t id;
    char     name[PLC_DIAG_NAME_MAX];
    PLC_TIME limit;                       /**< 0 = no limit */
} plc_diag_step_t;

typedef struct {
    uint16_t id;
    char     name[PLC_DIAG_NAME_MAX];
    char     required[PLC_DIAG_VALUE_MAX];  /**< the value that satisfies it */
} plc_diag_cond_t;

typedef struct {
    uint16_t id;
    char     text[PLC_DIAG_TEXT_MAX];
    char     recovery[PLC_DIAG_TEXT_MAX];   /**< what the operator should do */
} plc_diag_cause_t;

/** Everything registered, in registration order. */
typedef struct {
    uint32_t         step_count, cond_count, cause_count;
    plc_diag_step_t  steps[PLC_DIAG_MAX_STEPS];
    plc_diag_cond_t  conds[PLC_DIAG_MAX_CONDS];
    plc_diag_cause_t causes[PLC_DIAG_MAX_CAUSES];
} plc_diag_defs_t;

/** One condition as reported in a scan. */
typedef struct {
    uint16_t id;
    uint8_t  kind;                        /**< plc_diag_kind_t */
    uint8_t  group;                       /**< see plc_diag_cond() */
    uint8_t  ok;
    char     value[PLC_DIAG_VALUE_MAX];   /**< current value, may be cut */
} plc_diag_active_t;

/** What the latest scan reported. */
typedef struct {
    uint32_t          state;              /**< plc_diag_state_t */
    uint16_t          step;
    PLC_TIME          in_step;
    uint32_t          cond_count, cause_count;
    plc_diag_active_t conds[PLC_DIAG_MAX_ACTIVE];
    uint16_t          causes[PLC_DIAG_MAX_AT_STOP];
} plc_diag_now_t;

typedef struct plc_diag {
    plc_diag_defs_t defs;
    plc_diag_now_t  now;
} plc_diag_t;

/**
 * @brief Register a step, condition or cause under an id of the program's
 *        choosing.  Each of the three has its own id space.
 *
 * @return ::PLC_OK; ::PLC_ERR_INVAL for a NULL @p d or a NULL or over-long
 *         string; ::PLC_ERR_STATE if the id is already registered;
 *         ::PLC_ERR_NOMEM if the table is full.
 */
plc_status_t plc_diag_define_step(plc_diag_t *d, uint16_t id,
                                  const char *name, PLC_TIME limit);
plc_status_t plc_diag_define_cond(plc_diag_t *d, uint16_t id,
                                  const char *name, const char *required);
plc_status_t plc_diag_define_cause(plc_diag_t *d, uint16_t id,
                                   const char *text, const char *recovery);

/**
 * @brief Start this scan's report, discarding the previous scan's conditions
 *        and causes.  Call once per scan, before cond and cause.
 *
 * @param step    the current step; with ::PLC_DIAG_STOPPED, the step the
 *                program was in just before it stopped.
 * @param in_step time spent in that step.
 */
void plc_diag_begin(plc_diag_t *d, plc_diag_state_t state,
                    uint16_t step, PLC_TIME in_step);

/**
 * @brief Report one condition.  Beyond ::PLC_DIAG_MAX_ACTIVE per scan they are
 *        dropped.
 *
 * @param group 0 = this condition is required; 1..255 = one of the conditions
 *              sharing that number is enough.
 * @param value current value as text, cut to ::PLC_DIAG_VALUE_MAX - 1 bytes;
 *              NULL means empty.
 */
void plc_diag_cond(plc_diag_t *d, uint16_t id, plc_diag_kind_t kind,
                   uint8_t group, bool ok, const char *value);

/** Report one stop cause.  Beyond ::PLC_DIAG_MAX_AT_STOP per scan they are
 *  dropped. */
void plc_diag_cause(plc_diag_t *d, uint16_t id);

#ifdef __cplusplus
}
#endif
#endif /* SOFTPLC_PLC_DIAG_H */
