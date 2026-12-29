/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file test_json_out.c
 * @brief The trace's JSON lines. The shapes are a contract with a tool outside
 *        this repository, so they are compared byte for byte.
 */
#include <stdbool.h>
#include <string.h>

#include "json_out.h"
#include "test_util.h"

#define CHECK_STR(actual, expected)                                          \
    do {                                                                     \
        g_checks++;                                                          \
        if (strcmp((actual), (expected)) != 0) {                             \
            g_failures++;                                                    \
            fprintf(stderr, "FAIL %s:%d:\n  got      %s\n  expected %s\n",   \
                    __FILE__, __LINE__, (actual), (expected));               \
        }                                                                    \
    } while (0)

/* Too big for the stack. */
static trace_info_t  g_info;
static trace_state_t g_state;

static char  *g_out;
static size_t g_len;
static FILE  *g_mem;

static FILE *mem(void) {
    free(g_out);
    g_out = NULL;
    g_mem = open_memstream(&g_out, &g_len);
    if (g_mem == NULL) {
        perror("open_memstream");
        exit(EXIT_FAILURE);
    }
    return g_mem;
}

static const char *taken(void) {
    fclose(g_mem);
    return g_out;
}

static const char *str(const char *s) {
    json_string(mem(), s);
    return taken();
}

static void test_strings(void) {
    CHECK_STR(str(""), "\"\"");
    CHECK_STR(str("下降"), "\"下降\"");
    CHECK_STR(str("a\"b\\c"), "\"a\\\"b\\\\c\"");
    CHECK_STR(str("a\nb\x01"), "\"a\\nb\\u0001\"");
    CHECK_STR(str("\b\f\r\t\x1f\x7f"), "\"\\b\\f\\r\\t\\u001f\x7f\"");

    /* The first and last character of every UTF-8 length, and both sides of
     * the surrogates, go through as they are. */
    CHECK_STR(str("\xC2\x80\xDF\xBF\xE0\xA0\x80\xED\x9F\xBF\xEE\x80\x80"
                  "\xEF\xBF\xBF\xF0\x90\x80\x80\xF4\x8F\xBF\xBF"),
              "\"\xC2\x80\xDF\xBF\xE0\xA0\x80\xED\x9F\xBF\xEE\x80\x80"
              "\xEF\xBF\xBF\xF0\x90\x80\x80\xF4\x8F\xBF\xBF\"");

    /* One U+FFFD for each maximal ill-formed subpart. */
    CHECK_STR(str("\xE4\xB8"), "\"\\ufffd\"");
    CHECK_STR(str("\xFF" "A"), "\"\\ufffdA\"");
    CHECK_STR(str("\xE4\xB8" "A"), "\"\\ufffdA\"");
    CHECK_STR(str("\xF0\x90\x80\"" ), "\"\\ufffd\\\"\"");
    CHECK_STR(str("\x80\xBF"), "\"\\ufffd\\ufffd\"");
    CHECK_STR(str("\xC0\xAF"), "\"\\ufffd\\ufffd\"");                 /* overlong  */
    CHECK_STR(str("\xE0\x9F\xBF"), "\"\\ufffd\\ufffd\\ufffd\"");      /* overlong  */
    CHECK_STR(str("\xF0\x8F\xBF\xBF"),
              "\"\\ufffd\\ufffd\\ufffd\\ufffd\"");                    /* overlong  */
    CHECK_STR(str("\xED\xA0\x80"), "\"\\ufffd\\ufffd\\ufffd\"");      /* surrogate */
    CHECK_STR(str("\xF4\x90\x80\x80"),
              "\"\\ufffd\\ufffd\\ufffd\\ufffd\"");                    /* > 10FFFF  */
    CHECK_STR(str("\xF5\x80"), "\"\\ufffd\\ufffd\"");
    CHECK_STR(str("\xC3\xE4\xB8\x8B"), "\"\\ufffd下\"");
}

static void fill_info(void) {
    memset(&g_info, 0, sizeof g_info);
    g_info.boot_id       = 0x18a4c0f2b7d10e33u;
    g_info.start_mono_ns = 1999;
    g_info.start_wall_ns = 2000;
    g_info.cycle_us      = 10000;
    g_info.input_bytes   = 2;
    g_info.output_bytes  = 1;

    g_info.defs.step_count = 1;
    g_info.defs.steps[0] = (plc_diag_step_t){ .id = 2, .name = "下降", .limit = 3200000000 };
    g_info.defs.cond_count = 1;
    g_info.defs.conds[0] = (plc_diag_cond_t){ .id = 3, .name = "シリンダ下限", .required = "ON" };
    g_info.defs.cause_count = 1;
    g_info.defs.causes[0] = (plc_diag_cause_t){ .id = 5, .text = "...", .recovery = "..." };

    g_info.setting_count = 1;
    g_info.settings[0] = (trace_setting_t){ "SOFTPLC_CYCLE_US", "10000", TRACE_SRC_FILE };
    g_info.device_count = 1;
    strcpy(g_info.devices[0], "192.168.250.1 199 148 100 8 10 10000 2 clear");
}

static void fill_state(void) {
    memset(&g_state, 0, sizeof g_state);
    g_state.scan    = 120;
    g_state.mono_ns = 1999;
    g_state.wall_ns = 2000;
    g_state.stats   = (plc_runtime_stats_t){ 121, 0, 0, 90, 300, 10, 80 };
    g_state.i[0] = 0x01;
    g_state.i[1] = 0x05;
    g_state.q[0] = 0x04;
    g_state.diag.state   = PLC_DIAG_RUNNING;
    g_state.diag.step    = 2;
    g_state.diag.in_step = 1200000000;
    g_state.diag.cond_count = 1;
    g_state.diag.conds[0] =
        (plc_diag_active_t){ .id = 3, .kind = PLC_DIAG_ADVANCE, .value = "OFF" };
}

#define STATE_BODY                                                            \
    "\"scan\":120,\"mono_us\":1,\"wall_us\":2,\"i\":\"0105\",\"q\":\"04\","   \
    "\"io_fault_run\":0,\"stats\":{\"scans\":121,\"overruns\":0,"             \
    "\"io_faults\":0,\"last_scan_us\":90,\"max_scan_us\":300,"                \
    "\"last_jitter_us\":10,\"max_jitter_us\":80},"                            \
    "\"diag\":{\"state\":\"running\",\"step\":2,\"in_step_us\":1200000,"       \
    "\"conds\":[{\"id\":3,\"kind\":\"advance\",\"group\":0,\"ok\":false,"     \
    "\"value\":\"OFF\"}],\"causes\":[]}}\n"

static void test_hello(void) {
    fill_info();
    CHECK(json_hello(mem(), "small-line", &g_info));
    CHECK_STR(taken(),
        "{\"v\":1,\"type\":\"hello\",\"instance\":\"small-line\","
        "\"boot\":\"18a4c0f2b7d10e33\",\"start_mono_us\":1,\"start_wall_us\":2,"
        "\"cycle_us\":10000,\"input_bytes\":2,\"output_bytes\":1,\"vars\":[],"
        "\"steps\":[{\"id\":2,\"name\":\"下降\",\"limit_us\":3200000}],"
        "\"conds\":[{\"id\":3,\"name\":\"シリンダ下限\",\"required\":\"ON\"}],"
        "\"causes\":[{\"id\":5,\"text\":\"...\",\"recovery\":\"...\"}],"
        "\"settings\":[{\"key\":\"SOFTPLC_CYCLE_US\",\"value\":\"10000\","
        "\"source\":\"file\"}],"
        "\"devices\":[\"192.168.250.1 199 148 100 8 10 10000 2 clear\"]}\n");

    /* Nothing registered, a boot id with leading zeros, and names that need
     * escaping. */
    memset(&g_info, 0, sizeof g_info);
    g_info.boot_id = 0x1f;
    CHECK(json_hello(mem(), "a\"b\n\xff", &g_info));
    CHECK_STR(taken(),
        "{\"v\":1,\"type\":\"hello\",\"instance\":\"a\\\"b\\n\\ufffd\","
        "\"boot\":\"000000000000001f\",\"start_mono_us\":0,\"start_wall_us\":0,"
        "\"cycle_us\":0,\"input_bytes\":0,\"output_bytes\":0,\"vars\":[],"
        "\"steps\":[],\"conds\":[],\"causes\":[],\"settings\":[],\"devices\":[]}\n");

    /* Each source, and one this version does not know. */
    g_info.setting_count = 3;
    g_info.settings[0] = (trace_setting_t){ "a", "", TRACE_SRC_DEFAULT };
    g_info.settings[1] = (trace_setting_t){ "b", "", TRACE_SRC_ENV };
    g_info.settings[2] = (trace_setting_t){ "c", "", 9 };
    CHECK(json_hello(mem(), "x", &g_info));
    CHECK(strstr(taken(),
        "\"settings\":[{\"key\":\"a\",\"value\":\"\",\"source\":\"default\"},"
        "{\"key\":\"b\",\"value\":\"\",\"source\":\"env\"},"
        "{\"key\":\"c\",\"value\":\"\",\"source\":9}]") != NULL);
}

static void test_state_and_stop(void) {
    fill_info();
    fill_state();
    CHECK(json_state(mem(), &g_info, &g_state));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"state\"," STATE_BODY);

    CHECK(json_stop(mem(), &g_info, 4, &g_state));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"stop\",\"serial\":4," STATE_BODY);

    /* Several conditions and causes, each state and kind, and numbers no name
     * is known for. */
    g_state.diag.state = PLC_DIAG_STOPPED;
    g_state.diag.cond_count = 2;
    g_state.diag.conds[0] =
        (plc_diag_active_t){ .id = 3, .kind = PLC_DIAG_KEEP, .group = 255, .ok = 1 };
    g_state.diag.conds[1] = (plc_diag_active_t){ .id = 65535, .kind = 7 };
    g_state.diag.cause_count = 2;
    g_state.diag.causes[0] = 5;
    g_state.diag.causes[1] = 6;
    CHECK(json_state(mem(), &g_info, &g_state));
    CHECK(strstr(taken(),
        "\"diag\":{\"state\":\"stopped\",\"step\":2,\"in_step_us\":1200000,"
        "\"conds\":[{\"id\":3,\"kind\":\"keep\",\"group\":255,\"ok\":true,\"value\":\"\"},"
        "{\"id\":65535,\"kind\":7,\"group\":0,\"ok\":false,\"value\":\"\"}],"
        "\"causes\":[5,6]}}\n") != NULL);

    static const struct { uint32_t state; const char *json; } states[] = {
        { PLC_DIAG_NONE,      "\"diag\":{\"state\":\"none\","      },
        { PLC_DIAG_WAIT_LINK, "\"diag\":{\"state\":\"wait_link\"," },
        { 42,                 "\"diag\":{\"state\":42,"           },
    };
    for (size_t k = 0; k < sizeof states / sizeof states[0]; k++) {
        g_state.diag.state = states[k].state;
        CHECK(json_state(mem(), &g_info, &g_state));
        CHECK(strstr(taken(), states[k].json) != NULL);
    }
}

static void test_events(void) {
    const trace_event_t ev[] = {
        { .seq = 4465, .scan = 120, .mono_ns = 1999, .kind = TRACE_EV_I,
          .offset = 1, .size = 1, .before = 5, .after = 7 },
        { .seq = 4466, .scan = 120, .kind = TRACE_EV_Q, .size = 1 },
        { .seq = 4467, .scan = 121, .kind = TRACE_EV_STEP, .size = 2, .after = 2 },
        { .seq = 4468, .scan = 121, .kind = TRACE_EV_STATE, .size = 4, .after = UINT32_MAX },
        { .seq = 4469, .scan = 121, .kind = 99 },
    };
    CHECK(json_events(mem(), ev, 1, 0));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"events\",\"lost\":0,"
                       "\"items\":[[4465,120,1,\"I\",1,1,5,7]]}\n");

    CHECK(json_events(mem(), ev, 5, 3));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"events\",\"lost\":3,\"items\":["
                       "[4465,120,1,\"I\",1,1,5,7],"
                       "[4466,120,0,\"Q\",0,1,0,0],"
                       "[4467,121,0,\"step\",0,2,0,2],"
                       "[4468,121,0,\"state\",0,4,0,4294967295],"
                       "[4469,121,0,99,0,0,0,0]]}\n");

    CHECK(json_events(mem(), NULL, 0, 0));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"events\",\"lost\":0,\"items\":[]}\n");
}

static void test_status(void) {
    CHECK(json_status(mem(), "waiting", "not_found"));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"waiting\",\"reason\":\"not_found\"}\n");
    CHECK(json_status(mem(), "error", "a\"\n"));
    CHECK_STR(taken(), "{\"v\":1,\"type\":\"error\",\"reason\":\"a\\\"\\n\"}\n");
}

static size_t occurrences(const char *hay, const char *needle) {
    size_t n = 0;
    for (const char *p = strstr(hay, needle); p != NULL; p = strstr(p + 1, needle))
        n++;
    return n;
}

/* `"name":"ccc...c"` with exactly @p n of the character. */
static bool has_run(const char *out, const char *name, char c, size_t n) {
    char want[600];
    int  at = snprintf(want, sizeof want, "\"%s\":\"", name);
    memset(want + at, c, n);
    strcpy(want + at + n, "\"");
    return strstr(out, want) != NULL;
}

#define FILL(array, c) memset((array), (c), sizeof(array))

/* Every array full, every text field without its NUL, and every count larger
 * than its array: nothing beyond the arrays may come out. */
static void test_limits(void) {
    memset(&g_info, 0, sizeof g_info);
    g_info.input_bytes = g_info.output_bytes = UINT32_MAX;
    g_info.setting_count = g_info.device_count = UINT32_MAX;
    g_info.defs.step_count = g_info.defs.cond_count = g_info.defs.cause_count = UINT32_MAX;
    for (size_t k = 0; k < PLC_DIAG_MAX_STEPS; k++)
        FILL(g_info.defs.steps[k].name, 'n');
    for (size_t k = 0; k < PLC_DIAG_MAX_CONDS; k++) {
        FILL(g_info.defs.conds[k].name, 'm');
        FILL(g_info.defs.conds[k].required, 'r');
    }
    for (size_t k = 0; k < PLC_DIAG_MAX_CAUSES; k++) {
        FILL(g_info.defs.causes[k].text, 't');
        FILL(g_info.defs.causes[k].recovery, 'y');
    }
    for (size_t k = 0; k < TRACE_SETTINGS; k++) {
        FILL(g_info.settings[k].key, 'k');
        FILL(g_info.settings[k].value, 'v');
    }
    for (size_t k = 0; k < TRACE_DEVICES; k++)
        FILL(g_info.devices[k], 'd');

    CHECK(json_hello(mem(), "x", &g_info));
    const char *out = taken();
    CHECK(strchr(out, '\n') == out + g_len - 1);
    CHECK(strstr(out, "\"input_bytes\":512,\"output_bytes\":512,") != NULL);
    CHECK_EQ_INT(occurrences(out, "\"limit_us\":"), PLC_DIAG_MAX_STEPS);
    CHECK_EQ_INT(occurrences(out, "\"required\":"), PLC_DIAG_MAX_CONDS);
    CHECK_EQ_INT(occurrences(out, "\"recovery\":"), PLC_DIAG_MAX_CAUSES);
    CHECK_EQ_INT(occurrences(out, "\"source\":"), TRACE_SETTINGS);
    CHECK_EQ_INT(occurrences(out, "\"ddd"), TRACE_DEVICES);
    CHECK(has_run(out, "name", 'n', PLC_DIAG_NAME_MAX));
    CHECK(has_run(out, "name", 'm', PLC_DIAG_NAME_MAX));
    CHECK(has_run(out, "required", 'r', PLC_DIAG_VALUE_MAX));
    CHECK(has_run(out, "text", 't', PLC_DIAG_TEXT_MAX));
    CHECK(has_run(out, "recovery", 'y', PLC_DIAG_TEXT_MAX));
    CHECK(has_run(out, "key", 'k', 64));
    CHECK(has_run(out, "value", 'v', 256));

    memset(&g_state, 0, sizeof g_state);
    memset(g_state.i, 0xab, sizeof g_state.i);
    memset(g_state.q, 0xcd, sizeof g_state.q);
    g_state.diag.cond_count = g_state.diag.cause_count = UINT32_MAX;
    for (size_t k = 0; k < PLC_DIAG_MAX_ACTIVE; k++)
        FILL(g_state.diag.conds[k].value, 'w');

    CHECK(json_state(mem(), &g_info, &g_state));
    out = taken();
    CHECK(strchr(out, '\n') == out + g_len - 1);
    CHECK_EQ_INT(occurrences(out, "\"kind\":"), PLC_DIAG_MAX_ACTIVE);
    CHECK(has_run(out, "value", 'w', PLC_DIAG_VALUE_MAX));
    CHECK(strstr(out, "\"causes\":[0,0,0,0,0,0,0,0]}}\n") != NULL);
    const char *i = strstr(out, "\"i\":\"");
    const char *q = strstr(out, "\"q\":\"");
    CHECK(i != NULL && strspn(i + 5, "ab") == 2 * TRACE_IMAGE_MAX && i[5 + 2 * TRACE_IMAGE_MAX] == '"');
    CHECK(q != NULL && strspn(q + 5, "cd") == 2 * TRACE_IMAGE_MAX && q[5 + 2 * TRACE_IMAGE_MAX] == '"');
}

static void test_write_failure(void) {
    FILE *f = fopen("/dev/full", "w");
    CHECK(f != NULL);
    if (f == NULL)
        return;
    setvbuf(f, NULL, _IONBF, 0);
    fill_info();
    fill_state();
    const trace_event_t ev = { .seq = 1 };
    CHECK(!json_hello(f, "x", &g_info));
    clearerr(f);
    CHECK(!json_state(f, &g_info, &g_state));
    clearerr(f);
    CHECK(!json_stop(f, &g_info, 1, &g_state));
    clearerr(f);
    CHECK(!json_events(f, &ev, 1, 0));
    clearerr(f);
    CHECK(!json_status(f, "waiting", "not_found"));
    fclose(f);

    /* Buffered, the failure only shows when the line is flushed. */
    f = fopen("/dev/full", "w");
    CHECK(f != NULL);
    if (f == NULL)
        return;
    CHECK(!json_status(f, "waiting", "not_found"));
    fclose(f);
}

int main(void) {
    test_strings();
    test_hello();
    test_state_and_stop();
    test_events();
    test_status();
    test_limits();
    test_write_failure();
    free(g_out);
    TEST_REPORT("test_json_out");
}
