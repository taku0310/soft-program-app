/* SPDX-License-Identifier: Apache-2.0 */
#include "softplc/plc_diag.h"

#include <string.h>

static int fits(const char *s, size_t size) {
    return s && strnlen(s, size) < size;
}

/* Only for a string that fits() has accepted for this destination. */
static void copy_text(char *dst, const char *src) {
    memcpy(dst, src, strlen(src) + 1);
}

plc_status_t plc_diag_define_step(plc_diag_t *d, uint16_t id,
                                  const char *name, PLC_TIME limit) {
    if (!d || !fits(name, PLC_DIAG_NAME_MAX)) return PLC_ERR_INVAL;

    plc_diag_defs_t *defs = &d->defs;
    for (uint32_t i = 0; i < defs->step_count; ++i) {
        if (defs->steps[i].id == id) return PLC_ERR_STATE;
    }
    if (defs->step_count >= PLC_DIAG_MAX_STEPS) return PLC_ERR_NOMEM;

    plc_diag_step_t *s = &defs->steps[defs->step_count++];
    s->id    = id;
    s->limit = limit;
    copy_text(s->name, name);
    return PLC_OK;
}

plc_status_t plc_diag_define_cond(plc_diag_t *d, uint16_t id,
                                  const char *name, const char *required) {
    if (!d || !fits(name, PLC_DIAG_NAME_MAX) ||
        !fits(required, PLC_DIAG_VALUE_MAX)) {
        return PLC_ERR_INVAL;
    }

    plc_diag_defs_t *defs = &d->defs;
    for (uint32_t i = 0; i < defs->cond_count; ++i) {
        if (defs->conds[i].id == id) return PLC_ERR_STATE;
    }
    if (defs->cond_count >= PLC_DIAG_MAX_CONDS) return PLC_ERR_NOMEM;

    plc_diag_cond_t *c = &defs->conds[defs->cond_count++];
    c->id = id;
    copy_text(c->name, name);
    copy_text(c->required, required);
    return PLC_OK;
}

plc_status_t plc_diag_define_cause(plc_diag_t *d, uint16_t id,
                                   const char *text, const char *recovery) {
    if (!d || !fits(text, PLC_DIAG_TEXT_MAX) ||
        !fits(recovery, PLC_DIAG_TEXT_MAX)) {
        return PLC_ERR_INVAL;
    }

    plc_diag_defs_t *defs = &d->defs;
    for (uint32_t i = 0; i < defs->cause_count; ++i) {
        if (defs->causes[i].id == id) return PLC_ERR_STATE;
    }
    if (defs->cause_count >= PLC_DIAG_MAX_CAUSES) return PLC_ERR_NOMEM;

    plc_diag_cause_t *c = &defs->causes[defs->cause_count++];
    c->id = id;
    copy_text(c->text, text);
    copy_text(c->recovery, recovery);
    return PLC_OK;
}

void plc_diag_begin(plc_diag_t *d, plc_diag_state_t state,
                    uint16_t step, PLC_TIME in_step) {
    if (!d) return;
    d->now.state       = (uint32_t)state;
    d->now.step        = step;
    d->now.in_step     = in_step;
    d->now.cond_count  = 0;
    d->now.cause_count = 0;
}

void plc_diag_cond(plc_diag_t *d, uint16_t id, plc_diag_kind_t kind,
                   uint8_t group, bool ok, const char *value) {
    if (!d || d->now.cond_count >= PLC_DIAG_MAX_ACTIVE) return;

    plc_diag_active_t *a = &d->now.conds[d->now.cond_count++];
    a->id    = id;
    a->kind  = (uint8_t)kind;
    a->group = group;
    a->ok    = ok;

    /* The slot is reused every scan: clear it so no old text is left behind. */
    memset(a->value, 0, sizeof(a->value));
    if (value) memcpy(a->value, value, strnlen(value, sizeof(a->value) - 1));
}

void plc_diag_cause(plc_diag_t *d, uint16_t id) {
    if (!d || d->now.cause_count >= PLC_DIAG_MAX_AT_STOP) return;
    d->now.causes[d->now.cause_count++] = id;
}
