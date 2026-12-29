/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file user_program.h
 * @brief The one function a PLC program supplies to the core executable.
 *
 * The core knows nothing about the program it runs: `softplc` calls this once,
 * after the adapters are bound and before the first scan, and whichever
 * directory SOFTPLC_PROGRAM_DIR named at build time defines it.
 * examples/demo_register.c is the default and the pattern to copy.
 *
 * To record which step the program is in, what it waits for and why it
 * stopped, see softplc/plc_diag.h: register the names here, on
 * plc_runtime_diag(rt), and report from the program each scan.
 */
#ifndef SOFTPLC_USER_PROGRAM_H
#define SOFTPLC_USER_PROGRAM_H

#include "softplc/plc_runtime.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Register every program with plc_runtime_add_program().
 *
 * State passed as @c user must outlive the runtime, so make it static.
 *
 * @return ::PLC_OK, or the first failure; the core then refuses to start.
 */
plc_status_t softplc_register_programs(plc_runtime_t *rt);

#ifdef __cplusplus
}
#endif
#endif /* SOFTPLC_USER_PROGRAM_H */
