/* SPDX-License-Identifier: Apache-2.0 */
/**
 * The trace as the PLC process starts, fills and removes it.
 *
 * Most of this runs the real `softplc` and reads its trace from outside. That
 * binary may hold any PLC program: a project that builds this repository with
 * its own SOFTPLC_PROGRAM_DIR runs these tests too, possibly on a slow
 * machine. So nothing here looks at what the program does, and nothing is
 * expected within a given time; the deadlines only end a test that hangs.
 *
 * What depends on a program - which scan an observation belongs to - is
 * checked in-process, with a program of our own.
 */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "softplc/adapter_registry.h"
#include "softplc/plc_config.h"
#include "softplc_trace.h"
#include "test_proc.h"
#include "test_util.h"
#include "trace_reader.h"
#include "trace_writer.h"

void plc_loopback_force_timeouts(plc_protocol_adapter_t *a, unsigned n);

static char g_instance[64];
static char g_shm[128];
static char g_dir[] = "/tmp/softplc-trace-XXXXXX";
static char g_conf[64], g_log[64], g_table[64];

/* ---- running softplc ----------------------------------------------------- */

/** Start `softplc` on @p conf plus the "KEY=value" strings in @p env. */
static pid_t start_plc(const char *conf, char *const *env) {
    char text[2048];
    snprintf(text, sizeof(text), "[core]\ninstance = %s\n%s", g_instance, conf);
    write_file(g_conf, text);

    char config[96];
    snprintf(config, sizeof(config), "SOFTPLC_CONFIG=%s", g_conf);
    char *full[128] = { config };
    for (size_t n = 1; env && *env && n < sizeof(full) / sizeof(full[0]) - 1; ++env) {
        full[n++] = *env;
    }
    char *const argv[] = { (char[]){ SOFTPLC_PATH }, NULL };
    /* SIGTERM, so that a PLC left behind still removes its region. */
    const process_opts_t o = { .env = full, .out_fd = -1, .err_path = g_log,
                               .orphan_sig = SIGTERM };
    return start_process(argv, &o);
}

static const char *plc_log_text(void) {
    static char text[65536];
    size_t n = 0;
    FILE *f = fopen(g_log, "r");
    if (f) {
        n = fread(text, 1, sizeof(text) - 1, f);
        fclose(f);
    }
    text[n] = '\0';
    return text;
}

static int region_exists(void) {
    const int fd = shm_open(g_shm, O_RDONLY, 0);
    if (fd < 0) return 0;
    close(fd);
    return 1;
}

/** The trace of @p pid once it has a scan in it. By then the process is past
 *  its start-up, so a SIGTERM ends it in order. */
static trace_reader_t *wait_trace(pid_t pid, trace_state_t *s) {
    trace_reader_t *r = NULL;
    for (int ms = 0; ms < HANG_MS; ms += 5) {
        if (!r && trace_reader_open(&r, g_instance) != PLC_OK) r = NULL;
        if (r && trace_reader_state(r, s) == PLC_OK) return r;
        pause_ms(5);
    }
    fprintf(stderr, "FATAL: no trace; the PLC's log:\n%s", plc_log_text());
    kill(pid, SIGKILL);
    waitpid(pid, NULL, 0);
    shm_unlink(g_shm);
    exit(EXIT_FAILURE);
}

/** Run far enough to publish its information, copy that, and end the run. */
static const trace_info_t *info_of_run(const char *conf, char *const *env) {
    static trace_info_t info;
    static trace_state_t s;
    const pid_t pid = start_plc(conf, env);
    trace_reader_t *r = wait_trace(pid, &s);
    info = *trace_reader_info(r);
    trace_reader_close(r);
    CHECK_EQ_INT(stop_process(pid), 0);
    return &info;
}

static void check_setting(const trace_info_t *info, const char *key,
                          const char *value, uint32_t source) {
    const trace_setting_t *found = NULL;
    int count = 0;
    for (uint32_t k = 0; k < info->setting_count; ++k) {
        if (strcmp(info->settings[k].key, key) != 0) continue;
        found = &info->settings[k];
        count++;
    }
    g_checks++;
    if (count != 1 || strcmp(found->value, value) != 0 || found->source != source) {
        g_failures++;
        fprintf(stderr, "FAIL %s: recorded %d times as '%s' from %u, "
                        "expected '%s' from %u\n",
                key, count, count ? found->value : "",
                count ? found->source : 0u, value, source);
    }
}

/* ---- the real binary ----------------------------------------------------- */

static void run_without_trace(const char *conf) {
    /* Long enough that a region, had there been one, would be seen. */
    const pid_t pid = start_plc(conf, NULL);
    int status = 0, seen = 0, ended = 0;
    for (int ms = 0; ms < HANG_MS && !ended; ++ms) {
        seen |= region_exists();
        ended = (waitpid(pid, &status, WNOHANG) == pid);
        pause_ms(1);
    }
    if (!ended) {
        kill(pid, SIGKILL);
        waitpid(pid, &status, 0);
    }
    CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    CHECK_EQ_INT(seen, 0);

    CHECK(strstr(plc_log_text(), "stopped after 30 scans") != NULL);
    CHECK(strstr(plc_log_text(), "] trace: ") == NULL);
}

static void test_off_by_default(void) {
    run_without_trace("role = none\ncycle_us = 5000\nmax_scans = 30\n");
    /* Neither yes nor no: off, as if it were not there. */
    run_without_trace("role = none\ncycle_us = 5000\nmax_scans = 30\ntrace = maybe\n");
}

static void test_on_from_file(void) {
    const pid_t pid = start_plc("role = none\ncycle_us = 2000\ntrace = on\n", NULL);
    static trace_state_t first, later;
    trace_reader_t *r = wait_trace(pid, &first);

    const trace_info_t *info = trace_reader_info(r);
    CHECK_EQ_INT(info->cycle_us, 2000);
    CHECK_EQ_INT(info->input_bytes, 32);    /* the loopback adapter's own */
    CHECK_EQ_INT(info->output_bytes, 32);
    CHECK_EQ_INT(info->device_count, 0);
    CHECK(info->boot_id != 0);
    CHECK(info->start_wall_ns > 0);
    CHECK(first.mono_ns >= info->start_mono_ns);

    later = first;
    for (int ms = 0; ms < HANG_MS && later.scan < first.scan + 3; ms += 2) {
        pause_ms(2);
        trace_reader_state(r, &later);
    }
    CHECK(later.scan >= first.scan + 3);
    CHECK(later.mono_ns > first.mono_ns);
    CHECK_EQ_INT(later.stats.scans, later.scan + 1);

    trace_reader_close(r);
    CHECK_EQ_INT(stop_process(pid), 0);

    char line[256];
    snprintf(line, sizeof(line), "trace: recording to %s\n", g_shm);
    CHECK(strstr(plc_log_text(), line) != NULL);
}

static void test_settings_origin(void) {
    char *const env[] = {
        (char[]){ "SOFTPLC_FAILSAFE=clear" },
        (char[]){ "SOFTPLC_EIP_INTERFACE=eth7" },
        (char[]){ "SOFTPLC_SITE=north" },
        (char[]){ "SOFTPLC_EMPTY=" },
        NULL
    };
    const trace_info_t *info = info_of_run(
        "role = none\ncycle_us = 2000\nfailsafe = hold\nmax_scans = 0\ntrace = yes\n"
        "[eip]\ninterface = eth0\ninput_bytes = 16\n", env);

    check_setting(info, "SOFTPLC_ROLE", "none", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_INSTANCE", g_instance, TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_ADAPTERS", "loopback", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_CYCLE_US", "2000", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_FAILSAFE", "clear", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_MAX_SCANS", "0", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_LOG_LEVEL", "info", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_TRACE", "on", TRACE_SRC_FILE);
    /* The rest as written, whichever of the two says it. */
    check_setting(info, "SOFTPLC_EIP_INTERFACE", "eth7", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_EIP_INPUT_BYTES", "16", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_SITE", "north", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_CONFIG", g_conf, TRACE_SRC_ENV);
    /* An empty variable is not a setting anywhere else either. */
    CHECK_EQ_INT(info->setting_count, 12);
}

/** What is recorded is what the PLC runs with, not what somebody typed. */
static void test_settings_replaced_by_default(void) {
    char *const env[] = { (char[]){ "SOFTPLC_LOG_LEVEL=loud" }, NULL };
    const trace_info_t *info = info_of_run(
        "adapters = loopback\ncycle_us = 12ms\nfailsafe = Clear\nmax_scans = few\n"
        "trace = 1\n", env);

    check_setting(info, "SOFTPLC_ROLE", "none", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_ADAPTERS", "loopback", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_CYCLE_US", "10000", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_FAILSAFE", "hold", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_MAX_SCANS", "0", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_LOG_LEVEL", "info", TRACE_SRC_DEFAULT);
    CHECK_EQ_INT(info->cycle_us, 10000);
}

static void test_too_many_settings(void) {
    static char vars[100][400];
    char *env[101];
    for (int k = 0; k < 100; ++k) {
        snprintf(vars[k], sizeof(vars[k]), "SOFTPLC_EXTRA_%d=%d", k, k);
        env[k] = vars[k];
    }
    env[100] = NULL;

    /* Eight of the core's own and SOFTPLC_CONFIG come on top of the hundred. */
    const trace_info_t *info = info_of_run("role = none\ntrace = on\n", env);
    CHECK_EQ_INT(info->setting_count, TRACE_SETTINGS);
    check_setting(info, "SOFTPLC_CYCLE_US", "10000", TRACE_SRC_DEFAULT);
    check_setting(info, "SOFTPLC_TRACE", "on", TRACE_SRC_FILE);
    const char *warning = strstr(plc_log_text(), "trace: 13 settings");
    CHECK(warning != NULL);
    CHECK(warning && strstr(warning + 1, "trace: 13 settings") == NULL);
}

/** softplc-watch prints what is recorded, and its output ends up in logs. */
static void test_secret_values_are_masked(void) {
    char *const env[] = {
        (char[]){ "SOFTPLC_API_TOKEN=s3cret" },
        (char[]){ "SOFTPLC_API_KEY=s3cret" },
        (char[]){ "SOFTPLC_KEY_RATE=5" },
        /* The part that gives it away is beyond what is kept of a name. */
        (char[]){ "SOFTPLC_A_NAME_THAT_IS_LONGER_THAN_THE_SIXTY_THREE_BYTES_WHICH_"
                  "ARE_RECORDED_OF_IT_TOKEN=s3cret" },
        (char[]){ "SOFTPLC_DB_PWD=s3cret" },
        (char[]){ "SOFTPLC_MQTT_AUTH=s3cret" },
        (char[]){ "SOFTPLC_wifi_psk=s3cret" },
        (char[]){ "SOFTPLC_PASSCODE=s3cret" },
        /* Short words inside others are not those words. */
        (char[]){ "SOFTPLC_AUTHOR=line" },
        (char[]){ "SOFTPLC_BYPASS=1" },
        NULL
    };
    const trace_info_t *info = info_of_run(
        "role = none\ntrace = on\n[mqtt]\npassword = s3cret\nuser = line\n", env);
    /* That it is set, and where, is still worth knowing. */
    check_setting(info, "SOFTPLC_API_TOKEN", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_API_KEY", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_MQTT_PASSWORD", "(hidden)", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_MQTT_USER", "line", TRACE_SRC_FILE);
    check_setting(info, "SOFTPLC_KEY_RATE", "5", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_A_NAME_THAT_IS_LONGER_THAN_THE_SIXTY_THREE_BYTES_WHICH_",
                  "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_DB_PWD", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_MQTT_AUTH", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_wifi_psk", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_PASSCODE", "(hidden)", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_AUTHOR", "line", TRACE_SRC_ENV);
    check_setting(info, "SOFTPLC_BYPASS", "1", TRACE_SRC_ENV);
}

static void test_long_value_is_cut(void) {
    char var[320] = "SOFTPLC_LONG=";
    char *value = var + strlen(var);
    memset(value, 'x', 300);
    char *const env[] = { var, NULL };
    const trace_info_t *info = info_of_run("role = none\ntrace = on\n", env);
    value[sizeof(info->settings[0].value) - 1] = '\0';
    check_setting(info, "SOFTPLC_LONG", value, TRACE_SRC_ENV);
}

#if SOFTPLC_WITH_EIP_SCANNER
/** Nothing answers here: the core scans on failsafe inputs, which is all this
 *  needs, and keeps the test off the network. */
static void test_devices(void) {
    write_file(g_table,
        "# ip  cfg o2t t2o o2t_len t2o_len rpi_us tmo_mult failsafe\n"
        "\n"
        "  192.0.2.10\t151  150 100 32 16   10000 2 hold   # left drive\n"
        "192.0.2.11 199 148 101 8 10 20000 3 clear\n");
    char table[128];
    snprintf(table, sizeof(table), "SOFTPLC_SCANNER_DEVICES=%s", g_table);
    char *const env[] = { table, NULL };

    const trace_info_t *info = info_of_run("role = scanner\ntrace = on\n", env);
    CHECK_EQ_INT(info->device_count, 2);
    CHECK(strcmp(info->devices[0], "192.0.2.10 151 150 100 32 16 10000 2 hold") == 0);
    CHECK(strcmp(info->devices[1], "192.0.2.11 199 148 101 8 10 20000 3 clear") == 0);
    CHECK_EQ_INT(info->output_bytes, 40);
    CHECK(info->input_bytes > 26);      /* the devices' own health comes first */

    /* The split deployment names its adapters and leaves the role at none. */
    info = info_of_run("adapters = loopback,ethernet-ip-scanner\ntrace = on\n", env);
    CHECK_EQ_INT(info->device_count, 2);
    CHECK(strcmp(info->devices[1], "192.0.2.11 199 148 101 8 10 20000 3 clear") == 0);

    /* And a list can leave the scanner out, whatever the role says. */
    info = info_of_run("role = scanner\nadapters = loopback\ntrace = on\n", env);
    CHECK_EQ_INT(info->device_count, 0);
}
#endif

static void test_region_removed(void) {
    static trace_state_t s;
    const pid_t pid = start_plc("role = none\ntrace = on\n", NULL);
    trace_reader_t *r = wait_trace(pid, &s);
    CHECK(region_exists());
    CHECK(trace_reader_is_current(r));

    CHECK_EQ_INT(stop_process(pid), 0);
    CHECK(!region_exists());
    CHECK(!trace_reader_is_current(r));
    trace_reader_close(r);
}

/** This process owns the name, as another PLC with the same one would. */
static void test_trace_failure_is_not_fatal(void) {
    static trace_info_t info;
    info.boot_id = 4711;
    trace_writer_t *w = NULL;
    CHECK_EQ_INT(trace_writer_open(&w, g_instance, &info), PLC_OK);

    CHECK_EQ_INT(wait_process(start_plc(
        "role = none\ncycle_us = 1000\nmax_scans = 5\ntrace = on\n", NULL)), 0);
    CHECK(strstr(plc_log_text(), "WARN  [softplc] trace: disabled, ") != NULL);
    CHECK(strstr(plc_log_text(), "; the PLC runs without it\n") != NULL);
    CHECK(strstr(plc_log_text(), "stopped after 5 scans") != NULL);

    trace_reader_t *r = NULL;
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_OK);   /* ours, untouched */
    if (r) CHECK_EQ_INT(trace_reader_info(r)->boot_id, 4711);
    trace_reader_close(r);
    trace_writer_close(w);
}

/* ---- in-process ---------------------------------------------------------- */

typedef struct {
    PLC_TIME now;       /* as the program last saw it */
    int      slow_ms;   /* how long the program takes */
} probe_t;

static void probe_program(plc_pou_ctx_t *ctx) {
    probe_t *p = ctx->user;
    p->now = ctx->now;
    plc_pi_set_byte(ctx->pi, PLC_AREA_Q, 0, (uint8_t)(ctx->scan + 0x40));
    if (p->slow_ms) pause_ms(p->slow_ms);
}

typedef struct {
    int             calls;
    plc_scan_view_t view;    /* the latest; its pointers are not kept */
    uint64_t        scans;
    uint8_t         q0;
    const plc_diag_now_t *diag;
} seen_t;

static void observe(void *user, const plc_scan_view_t *v) {
    seen_t *s = user;
    s->calls++;
    s->view  = *v;
    s->scans = v->stats->scans;
    s->q0    = plc_pi_get_byte(v->pi, PLC_AREA_Q, 0);
    s->diag  = v->diag;
}

static plc_runtime_t *new_runtime(int continue_on_io_fault, plc_protocol_adapter_t **a,
                                  probe_t *probe) {
    plc_adapter_config_t ac;
    plc_adapter_config_init(&ac);
    ac.name = "observed";
    ac.input_bytes = ac.output_bytes = 8;
    *a = plc_adapter_registry_find("loopback")->create();
    CHECK_EQ_INT(plc_adapter_open(*a, &ac), PLC_OK);

    plc_runtime_config_t rc;
    plc_runtime_config_init(&rc);
    rc.continue_on_io_fault = continue_on_io_fault;
    plc_runtime_t *rt = plc_runtime_create(&rc);
    CHECK_EQ_INT(plc_runtime_bind_adapter(rt, *a, 0, 0), PLC_OK);
    CHECK_EQ_INT(plc_runtime_add_program(rt, "probe", probe_program, probe), PLC_OK);
    return rt;
}

static void free_runtime(plc_runtime_t *rt, plc_protocol_adapter_t *a) {
    plc_runtime_destroy(rt);
    plc_adapter_registry_find("loopback")->destroy(a);
}

static void test_observer(void) {
    probe_t probe = { 0 };
    seen_t seen;
    memset(&seen, 0, sizeof(seen));
    plc_protocol_adapter_t *a = NULL;
    plc_runtime_t *rt = new_runtime(1, &a, &probe);
    plc_runtime_set_observer(rt, observe, &seen);

    for (uint64_t n = 0; n < 3; ++n) {
        CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_OK);
        CHECK_EQ_INT(seen.calls, n + 1);
        CHECK_EQ_INT(seen.view.scan, n);
        CHECK_EQ_INT(seen.view.now, probe.now);
        CHECK_EQ_INT(seen.view.io_fault_run, 0);
        CHECK_EQ_INT(seen.scans, n + 1);      /* this scan is counted already */
        CHECK_EQ_INT(seen.q0, 0x40 + n);      /* and its outputs are in place */
    }
    CHECK(seen.diag == &plc_runtime_diag(rt)->now);

    plc_loopback_force_timeouts(a, 3);
    for (uint32_t run = 1; run <= 3; ++run) {
        CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_ERR_TIMEOUT);
        CHECK_EQ_INT(seen.view.io_fault_run, run);
    }
    CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_OK);
    CHECK_EQ_INT(seen.view.io_fault_run, 0);

    plc_runtime_set_observer(rt, NULL, NULL);
    CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_OK);
    CHECK_EQ_INT(seen.calls, 7);
    free_runtime(rt, a);

    /* A scan given up at the I/O phase never completed. */
    rt = new_runtime(0, &a, &probe);
    memset(&seen, 0, sizeof(seen));
    plc_runtime_set_observer(rt, observe, &seen);
    plc_loopback_force_timeouts(a, 1);
    CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_ERR_TIMEOUT);
    CHECK_EQ_INT(seen.calls, 0);
    free_runtime(rt, a);
}

static int64_t clock_ns(clockid_t id) {
    struct timespec ts;
    clock_gettime(id, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

/** A recorded scan is that scan's images, and its two times are one instant:
 *  the start of the scan, not the moment it was written down. */
static void test_recorded_scan(void) {
    probe_t probe = { .slow_ms = 100 };
    plc_protocol_adapter_t *a = NULL;
    plc_runtime_t *rt = new_runtime(1, &a, &probe);
    CHECK_EQ_INT(plc_diag_define_step(plc_runtime_diag(rt), 7, "seven", 0), PLC_OK);

    setenv("SOFTPLC_TRACE", "on", 1);
    softplc_trace_t *t = softplc_trace_start(rt, g_instance, "none", 0, 8, 8);
    CHECK(t != NULL);
    trace_reader_t *r = NULL;
    CHECK_EQ_INT(trace_reader_open(&r, g_instance), PLC_OK);
    if (!t || !r) exit(EXIT_FAILURE);
    CHECK_EQ_INT(trace_reader_info(r)->defs.step_count, 1);
    CHECK_EQ_INT(trace_reader_info(r)->defs.steps[0].id, 7);

    /* Being preempted between reading two clocks looks like the error this is
     * after, but not every time. */
    static trace_state_t s;
    int64_t off = INT64_MAX;
    for (int n = 0; n < 10 && off > 50000000; ++n) {
        plc_runtime_scan_once(rt);
        const int64_t wall_at_zero = clock_ns(CLOCK_REALTIME) - clock_ns(CLOCK_MONOTONIC);
        CHECK_EQ_INT(trace_reader_state(r, &s), PLC_OK);
        CHECK_EQ_INT(s.mono_ns, probe.now);
        CHECK_EQ_INT(s.q[0], 0x40 + s.scan);
        off = llabs((s.wall_ns - s.mono_ns) - wall_at_zero);
    }
    CHECK(off <= 50000000);

    probe.slow_ms = 0;
    plc_runtime_scan_once(rt);
    CHECK_EQ_INT(trace_reader_state(r, &s), PLC_OK);
    CHECK_EQ_INT(s.i[0], s.q[0] - 1);   /* loopback: the previous scan's %Q */

    /* The runtime goes on without it. */
    const uint64_t last = s.scan;
    softplc_trace_stop(t);
    CHECK(!region_exists());
    CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_OK);
    CHECK_EQ_INT(trace_reader_state(r, &s), PLC_OK);
    CHECK_EQ_INT(s.scan, last);
    trace_reader_close(r);

    /* More than a trace can hold: refused, not cut. */
    CHECK(softplc_trace_start(rt, g_instance, "none", 0, TRACE_IMAGE_MAX + 1u, 8) == NULL);
    CHECK(!region_exists());
    CHECK_EQ_INT(plc_runtime_scan_once(rt), PLC_OK);

    unsetenv("SOFTPLC_TRACE");
    CHECK(softplc_trace_start(rt, g_instance, "none", 0, 8, 8) == NULL);
    softplc_trace_stop(NULL);
    free_runtime(rt, a);
}

int main(void) {
    snprintf(g_instance, sizeof(g_instance), "tracert%d", (int)getpid());
    trace_shm_name(g_shm, sizeof(g_shm), g_instance);
    if (!mkdtemp(g_dir)) { perror("mkdtemp"); return EXIT_FAILURE; }
    snprintf(g_conf, sizeof(g_conf), "%s/softplc.conf", g_dir);
    snprintf(g_log, sizeof(g_log), "%s/log", g_dir);
    snprintf(g_table, sizeof(g_table), "%s/devices", g_dir);
    clear_settings();
    plc_adapter_register_builtins();

    test_observer();
    test_recorded_scan();
    test_off_by_default();
    test_on_from_file();
    test_settings_origin();
    test_settings_replaced_by_default();
    test_too_many_settings();
    test_secret_values_are_masked();
    test_long_value_is_cut();
#if SOFTPLC_WITH_EIP_SCANNER
    test_devices();
#endif
    test_region_removed();
    test_trace_failure_is_not_fatal();

    unlink(g_conf);
    unlink(g_log);
    unlink(g_table);
    rmdir(g_dir);
    TEST_REPORT("trace_runtime");
}
