/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file probe.c
 * @brief A program from outside examples/, for checking SOFTPLC_PROGRAM_DIR.
 *
 * Built only when SOFTPLC_PROGRAM_DIR points here. It says which program the
 * core is running; CI looks for the line. It also does two ordinary things that
 * must not break the build: calls libm, and has a header named like a system one.
 */
#include "signal.h"
#include "softplc/user_program.h"

#include <math.h>
#include <stdio.h>

static void probe_program(plc_pou_ctx_t *ctx) {
    const float x = plc_pi_get_real(ctx->pi, PLC_AREA_I, 0); /* 0.0 at start */
    if (ctx->first && cosf(x) == PROBE_SIGNAL) fputs("probe program running\n", stderr);
}

plc_status_t softplc_register_programs(plc_runtime_t *rt) {
    return plc_runtime_add_program(rt, "probe", probe_program, NULL);
}
