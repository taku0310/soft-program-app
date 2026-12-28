/* SPDX-License-Identifier: Apache-2.0 */
/** @file demo_register.c
 *  @brief Hands the demo program to the core. See softplc/user_program.h. */
#include "demo_program.h"
#include "softplc/user_program.h"

plc_status_t softplc_register_programs(plc_runtime_t *rt) {
    static demo_state_t demo;
    return plc_runtime_add_program(rt, "demo", demo_program, &demo);
}
