/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file stopper.c
 * @brief A program that stops, for the tests of softplc-watch.
 *
 * It prepares for 0.1 s, waits for a confirmation that never comes, gives up
 * at that step's limit of 0.3 s and stays stopped. The names are Japanese
 * because names are UTF-8 and have to survive the way to the reader.
 */
#include "softplc/user_program.h"

enum { STEP_PREPARE = 1, STEP_CONFIRM = 2 };
enum { COND_CONFIRMED = 1 };
enum { CAUSE_TIMEOUT = 1 };

#define MS            ((PLC_TIME)1000000)
#define PREPARE_TIME  (100 * MS)
#define CONFIRM_LIMIT (300 * MS)

typedef struct {
    plc_diag_t *diag;
    uint16_t    step;
    PLC_TIME    entered;
    PLC_TIME    stopped_after;   /* time in the step when it stopped, 0 = running */
} stopper_t;

static void stopper(plc_pou_ctx_t *ctx) {
    stopper_t *s = ctx->user;
    if (ctx->first) {
        s->step    = STEP_PREPARE;
        s->entered = ctx->now;
    }
    if (s->step == STEP_PREPARE && ctx->now - s->entered >= PREPARE_TIME) {
        s->step    = STEP_CONFIRM;
        s->entered = ctx->now;
    }
    if (s->step == STEP_CONFIRM && !s->stopped_after &&
        ctx->now - s->entered >= CONFIRM_LIMIT) {
        s->stopped_after = ctx->now - s->entered;
    }

    if (s->stopped_after) {
        plc_diag_begin(s->diag, PLC_DIAG_STOPPED, s->step, s->stopped_after);
        plc_diag_cause(s->diag, CAUSE_TIMEOUT);
    } else {
        plc_diag_begin(s->diag, PLC_DIAG_RUNNING, s->step, ctx->now - s->entered);
    }
    if (s->step == STEP_CONFIRM) {
        plc_diag_cond(s->diag, COND_CONFIRMED, PLC_DIAG_ADVANCE, 0, false, "OFF");
    }
}

plc_status_t softplc_register_programs(plc_runtime_t *rt) {
    static stopper_t s;
    s.diag = plc_runtime_diag(rt);

    plc_status_t st = plc_diag_define_step(s.diag, STEP_PREPARE, "準備", 0);
    if (st == PLC_OK) st = plc_diag_define_step(s.diag, STEP_CONFIRM, "確認待ち", CONFIRM_LIMIT);
    if (st == PLC_OK) st = plc_diag_define_cond(s.diag, COND_CONFIRMED, "確認", "ON");
    if (st == PLC_OK) st = plc_diag_define_cause(s.diag, CAUSE_TIMEOUT, "時間切れ", "再起動する");
    if (st == PLC_OK) st = plc_runtime_add_program(rt, "stopper", stopper, &s);
    return st;
}
