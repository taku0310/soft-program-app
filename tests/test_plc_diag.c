/* SPDX-License-Identifier: Apache-2.0 */
/** The registration API a PLC program uses to say which step it is in and what
 *  it waits for. */
#include "softplc/plc_diag.h"
#include "softplc/plc_runtime.h"
#include "test_util.h"

static plc_diag_t d;

/* Fill @p buf with @p len 'a's and terminate it. */
static const char *text_of(char *buf, size_t len) {
    memset(buf, 'a', len);
    buf[len] = '\0';
    return buf;
}

static void test_definitions(void) {
    memset(&d, 0, sizeof d);
    CHECK_EQ_INT(plc_diag_define_step(&d, 7, "下降", PLC_TIME_MS(3200)), PLC_OK);
    CHECK(strcmp(d.defs.steps[0].name, "下降") == 0);
    CHECK_EQ_INT(d.defs.steps[0].limit, PLC_TIME_MS(3200));
    CHECK_EQ_INT(plc_diag_define_step(&d, 7, "again", 0), PLC_ERR_STATE);      /* duplicate id */
    CHECK_EQ_INT(plc_diag_define_step(&d, 8, NULL, 0), PLC_ERR_INVAL);
    char longname[PLC_DIAG_NAME_MAX + 1];
    memset(longname, 'a', sizeof longname); longname[PLC_DIAG_NAME_MAX] = '\0';
    CHECK_EQ_INT(plc_diag_define_cond(&d, 1, longname, "ON"), PLC_ERR_INVAL);   /* never truncated */
    CHECK_EQ_INT(d.defs.cond_count, 0);
    CHECK_EQ_INT(d.defs.step_count, 1);
}

static void test_cond_and_cause_definitions(void) {
    memset(&d, 0, sizeof d);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 1, "clamp closed", "ON"), PLC_OK);
    CHECK_EQ_INT(d.defs.conds[0].id, 1);
    CHECK(strcmp(d.defs.conds[0].name, "clamp closed") == 0);
    CHECK(strcmp(d.defs.conds[0].required, "ON") == 0);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 1, "again", "ON"), PLC_ERR_STATE);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 2, NULL, "ON"), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 2, "c", NULL), PLC_ERR_INVAL);

    CHECK_EQ_INT(plc_diag_define_cause(&d, 1, "clamp timeout", "check the air"), PLC_OK);
    CHECK_EQ_INT(d.defs.causes[0].id, 1);
    CHECK(strcmp(d.defs.causes[0].text, "clamp timeout") == 0);
    CHECK(strcmp(d.defs.causes[0].recovery, "check the air") == 0);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 1, "again", "r"), PLC_ERR_STATE);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 2, NULL, "r"), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 2, "t", NULL), PLC_ERR_INVAL);

    CHECK_EQ_INT(d.defs.cond_count, 1);
    CHECK_EQ_INT(d.defs.cause_count, 1);
}

/* The longest string that fits is kept whole; one byte more is refused. */
static void test_text_lengths(void) {
    memset(&d, 0, sizeof d);
    char fit[PLC_DIAG_TEXT_MAX + 1], over[PLC_DIAG_TEXT_MAX + 1];

    CHECK_EQ_INT(plc_diag_define_step(&d, 1, text_of(over, PLC_DIAG_NAME_MAX), 0), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_step(&d, 1, text_of(fit, PLC_DIAG_NAME_MAX - 1), 0), PLC_OK);
    CHECK_EQ_INT(strlen(d.defs.steps[0].name), PLC_DIAG_NAME_MAX - 1);

    CHECK_EQ_INT(plc_diag_define_cond(&d, 1, "c", text_of(over, PLC_DIAG_VALUE_MAX)), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 1, text_of(fit, PLC_DIAG_NAME_MAX - 1), "ON"), PLC_OK);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 2, "c", text_of(fit, PLC_DIAG_VALUE_MAX - 1)), PLC_OK);
    CHECK_EQ_INT(strlen(d.defs.conds[1].required), PLC_DIAG_VALUE_MAX - 1);

    CHECK_EQ_INT(plc_diag_define_cause(&d, 1, text_of(over, PLC_DIAG_TEXT_MAX), "r"), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 1, "t", over), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 1, text_of(fit, PLC_DIAG_TEXT_MAX - 1), fit), PLC_OK);
    CHECK_EQ_INT(strlen(d.defs.causes[0].text), PLC_DIAG_TEXT_MAX - 1);
    CHECK_EQ_INT(strlen(d.defs.causes[0].recovery), PLC_DIAG_TEXT_MAX - 1);
}

static void test_limits(void) {
    memset(&d, 0, sizeof d);
    for (int i = 0; i < PLC_DIAG_MAX_STEPS; ++i)
        CHECK_EQ_INT(plc_diag_define_step(&d, (uint16_t)i, "s", 0), PLC_OK);
    CHECK_EQ_INT(plc_diag_define_step(&d, 999, "s", 0), PLC_ERR_NOMEM);
    for (int i = 0; i < PLC_DIAG_MAX_CONDS; ++i)
        CHECK_EQ_INT(plc_diag_define_cond(&d, (uint16_t)i, "c", "ON"), PLC_OK);
    CHECK_EQ_INT(plc_diag_define_cond(&d, 999, "c", "ON"), PLC_ERR_NOMEM);
    for (int i = 0; i < PLC_DIAG_MAX_CAUSES; ++i)
        CHECK_EQ_INT(plc_diag_define_cause(&d, (uint16_t)i, "t", "r"), PLC_OK);
    CHECK_EQ_INT(plc_diag_define_cause(&d, 999, "t", "r"), PLC_ERR_NOMEM);

    plc_diag_begin(&d, PLC_DIAG_RUNNING, 0, 0);
    for (int i = 0; i < PLC_DIAG_MAX_ACTIVE + 5; ++i)
        plc_diag_cond(&d, 1, PLC_DIAG_ADVANCE, 0, true, "ON");
    CHECK_EQ_INT(d.now.cond_count, PLC_DIAG_MAX_ACTIVE);                       /* extra ones dropped */
    for (int i = 0; i < PLC_DIAG_MAX_AT_STOP + 5; ++i)
        plc_diag_cause(&d, (uint16_t)i);
    CHECK_EQ_INT(d.now.cause_count, PLC_DIAG_MAX_AT_STOP);
    CHECK_EQ_INT(d.now.causes[PLC_DIAG_MAX_AT_STOP - 1], PLC_DIAG_MAX_AT_STOP - 1);
}

static void test_scan_values(void) {
    memset(&d, 0, sizeof d);
    plc_diag_begin(&d, PLC_DIAG_STOPPED, 42, PLC_TIME_MS(10));                 /* 42 was never defined */
    plc_diag_cond(&d, 99, PLC_DIAG_KEEP, 3, false, "a value that is far longer than 32 bytes");
    plc_diag_cause(&d, 5);
    CHECK_EQ_INT(d.now.state, PLC_DIAG_STOPPED);
    CHECK_EQ_INT(d.now.step, 42);
    CHECK_EQ_INT(d.now.in_step, PLC_TIME_MS(10));
    CHECK_EQ_INT(d.now.conds[0].id, 99);
    CHECK_EQ_INT(d.now.conds[0].kind, PLC_DIAG_KEEP);
    CHECK_EQ_INT(d.now.conds[0].group, 3);
    CHECK_EQ_INT(d.now.conds[0].ok, 0);
    CHECK_EQ_INT(strlen(d.now.conds[0].value), PLC_DIAG_VALUE_MAX - 1);
    CHECK_EQ_INT(d.now.causes[0], 5);
    plc_diag_begin(&d, PLC_DIAG_RUNNING, 1, 0);                                /* begin clears the last scan */
    CHECK_EQ_INT(d.now.cond_count, 0);
    CHECK_EQ_INT(d.now.cause_count, 0);

    plc_diag_cond(&d, 1, PLC_DIAG_ADVANCE, 0, true, NULL);                     /* no value: empty */
    CHECK_EQ_INT(d.now.cond_count, 1);
    CHECK_EQ_INT(d.now.conds[0].ok, 1);
    CHECK(d.now.conds[0].value[0] == '\0');
}

static void test_null_diag(void) {
    CHECK_EQ_INT(plc_diag_define_step(NULL, 1, "s", 0), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cond(NULL, 1, "c", "ON"), PLC_ERR_INVAL);
    CHECK_EQ_INT(plc_diag_define_cause(NULL, 1, "t", "r"), PLC_ERR_INVAL);
    plc_diag_begin(NULL, PLC_DIAG_RUNNING, 0, 0);
    plc_diag_cond(NULL, 1, PLC_DIAG_ADVANCE, 0, true, "ON");
    plc_diag_cause(NULL, 1);
}

static void test_runtime_has_diag(void) {
    plc_runtime_config_t cfg;
    plc_runtime_config_init(&cfg);
    plc_runtime_t *rt = plc_runtime_create(&cfg);
    CHECK(rt != NULL);
    plc_diag_t *diag = plc_runtime_diag(rt);
    CHECK(diag != NULL);
    if (diag) {
        CHECK_EQ_INT(diag->now.state, PLC_DIAG_NONE);
        CHECK_EQ_INT(diag->defs.step_count, 0);
    }
    CHECK(plc_runtime_diag(NULL) == NULL);
    plc_runtime_destroy(rt);
}

int main(void) {
    test_definitions();
    test_cond_and_cause_definitions();
    test_text_lengths();
    test_limits();
    test_scan_values();
    test_null_diag();
    test_runtime_has_diag();
    TEST_REPORT("test_plc_diag");
}
