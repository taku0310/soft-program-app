/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file probe.c
 * @brief A program from outside examples/, for checking SOFTPLC_PROGRAM_DIR.
 *
 * Built only when SOFTPLC_PROGRAM_DIR points here. It says which program the
 * core is running; CI looks for the line.
 */
#include "softplc/user_program.h"

#include <stdio.h>

static void probe_program(plc_pou_ctx_t *ctx) {
    if (ctx->first) fputs("probe program running\n", stderr);
}

plc_status_t softplc_register_programs(plc_runtime_t *rt) {
    return plc_runtime_add_program(rt, "probe", probe_program, NULL);
}
