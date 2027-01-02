/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file toggle.c
 * @brief A program whose output keeps changing, for the tests of the browser tool.
 *
 * Every 43 scans it adds 1 to %QB0. At a cycle of 10 ms that is every 430 ms,
 * which does not keep step with the 200 ms between two updates of the page.
 */
#include "softplc/user_program.h"

#define SCANS_PER_CHANGE 43

static void toggle(plc_pou_ctx_t *ctx) {
    if (ctx->first || ctx->scan % SCANS_PER_CHANGE != 0) return;
    const PLC_BYTE count = plc_pi_get_byte(ctx->pi, PLC_AREA_Q, 0);
    plc_pi_set_byte(ctx->pi, PLC_AREA_Q, 0, (PLC_BYTE)(count + 1));
}

plc_status_t softplc_register_programs(plc_runtime_t *rt) {
    return plc_runtime_add_program(rt, "toggle", toggle, NULL);
}
