/* SPDX-License-Identifier: Apache-2.0 */
#define _GNU_SOURCE   /* environ */
#include "softplc_trace.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <unistd.h>

#include "softplc/adapter_registry.h"
#include "softplc/plc_config.h"
#include "softplc/plc_log.h"
#include "trace_writer.h"
#if SOFTPLC_WITH_EIP_SCANNER
#  include "eip_scanner_config.h"
#endif

struct softplc_trace {
    plc_runtime_t  *rt;
    trace_writer_t *writer;
    size_t          i_bytes, q_bytes;
    trace_state_t   state;      /* 2 KB, reused rather than put on the stack */
};

static_assert((int)PLC_CFG_DEFAULT == TRACE_SRC_DEFAULT &&
              (int)PLC_CFG_FILE == TRACE_SRC_FILE &&
              (int)PLC_CFG_ENV == TRACE_SRC_ENV, "an origin is recorded as it is");

static int64_t clock_ns(clockid_t id) {
    struct timespec ts;
    clock_gettime(id, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

/* ---- the settings in force ----------------------------------------------- */

typedef struct {
    trace_info_t *info;
    unsigned      dropped;
} settings_t;

/** Record @p key unless it is there already: the first to name it wins. */
static void add(settings_t *s, const char *key, const char *value,
                plc_cfg_origin_t origin) {
    trace_info_t *info = s->info;
    char cut[sizeof(info->settings[0].key)];
    snprintf(cut, sizeof(cut), "%s", key);
    for (uint32_t k = 0; k < info->setting_count; ++k) {
        if (strcmp(info->settings[k].key, cut) == 0) return;
    }
    if (info->setting_count == TRACE_SETTINGS) {
        s->dropped++;
        return;
    }
    trace_setting_t *e = &info->settings[info->setting_count++];
    memcpy(e->key, cut, sizeof(cut));
    snprintf(e->value, sizeof(e->value), "%s", value);
    e->source = (uint32_t)origin;
}

/**
 * Record what the PLC made of a setting that takes one of a few words.
 *
 * It falls back to a default without a word when it does not know the text it
 * was given, so the text and the value in force differ exactly then.
 */
static void add_word(settings_t *s, const char *key, const char *in_force) {
    const int as_given = strcmp(plc_cfg_str(key, ""), in_force) == 0;
    add(s, key, in_force, as_given ? plc_cfg_origin(key) : PLC_CFG_DEFAULT);
}

static void add_number(settings_t *s, const char *key, uint32_t in_force) {
    char value[16];
    snprintf(value, sizeof(value), "%u", in_force);
    /* plc_cfg_u32() turns down 0 along with everything unreadable. Where 0 is
     * what is in force, though, a 0 that was asked for is not a fallback. */
    const char *given = plc_cfg_str(key, "");
    const int zero = *given && strspn(given, "0") == strlen(given);
    const int as_given = plc_cfg_u32(key, 0) == in_force && (in_force != 0 || zero);
    add(s, key, value, as_given ? plc_cfg_origin(key) : PLC_CFG_DEFAULT);
}

static const char *log_level_word(void) {
    switch (plc_log_level()) {
        case PLC_LOG_LEVEL_ERROR: return "error";
        case PLC_LOG_LEVEL_WARN:  return "warn";
        case PLC_LOG_LEVEL_DEBUG: return "debug";
        case PLC_LOG_LEVEL_INFO:  break;
    }
    return "info";
}

/** Judged by the name, which is all there is to go by. */
static int looks_secret(const char *key) {
    /* Long enough to mean nothing else, so also as a part of a word. */
    static const char *const anywhere[] = {
        "TOKEN", "PASSWORD", "PASSWD", "PASSPHRASE", "PASSCODE", "SECRET", "CREDENTIAL"
    };
    /* These turn up in AUTHOR and BYPASS, so only between underscores. */
    static const char *const words[] = { "PASS", "PWD", "AUTH", "PSK" };

    for (size_t k = 0; k < sizeof(anywhere) / sizeof(anywhere[0]); ++k) {
        if (strcasestr(key, anywhere[k])) return 1;
    }
    for (const char *w = key; *w; ) {
        const size_t n = strcspn(w, "_");
        for (size_t k = 0; k < sizeof(words) / sizeof(words[0]); ++k) {
            if (strlen(words[k]) == n && strncasecmp(w, words[k], n) == 0) return 1;
        }
        w += n + (w[n] == '_');
    }
    const size_t len = strlen(key);
    return len >= 3 && strcasecmp(key + len - 3, "KEY") == 0;
}

/** Record a setting that is not the core's. The region is private, but what
 *  softplc-watch prints from it is not, and ends up in logs. */
static void add_other(settings_t *s, const char *key, const char *value,
                      plc_cfg_origin_t origin) {
    add(s, key, looks_secret(key) ? "(hidden)" : value, origin);
}

static void collect_settings(trace_info_t *info, const char *instance,
                             const char *role, uint32_t cycle_us) {
    settings_t s = { .info = info };

    /* The core's own first, so that they are never among the dropped ones. The
     * rules for the values are those of main(). */
    const char *of_role = plc_adapter_role_adapters(role);
    add(&s, "SOFTPLC_ROLE", role, plc_cfg_origin("SOFTPLC_ROLE"));
    add(&s, "SOFTPLC_INSTANCE", instance, plc_cfg_origin("SOFTPLC_INSTANCE"));
    add(&s, "SOFTPLC_ADAPTERS",
        plc_cfg_str("SOFTPLC_ADAPTERS", of_role ? of_role : ""),
        plc_cfg_origin("SOFTPLC_ADAPTERS"));
    add_number(&s, "SOFTPLC_CYCLE_US", cycle_us);
    add_word(&s, "SOFTPLC_FAILSAFE",
             strcmp(plc_cfg_str("SOFTPLC_FAILSAFE", "hold"), "clear") == 0
                 ? "clear" : "hold");
    add_number(&s, "SOFTPLC_MAX_SCANS", plc_cfg_u32("SOFTPLC_MAX_SCANS", 0));
    add_word(&s, "SOFTPLC_LOG_LEVEL", log_level_word());
    /* "1" and "yes" are "on" too, and nothing else gets here. */
    add(&s, "SOFTPLC_TRACE", "on", plc_cfg_origin("SOFTPLC_TRACE"));

    /* The others belong to an adapter, a stack or the program, and only they
     * know what is valid, so these go in as written, secrets aside. An empty one counts as
     * not set, as it does everywhere else. */
    for (size_t i = 0; i < plc_config_count(); ++i) {
        const char *key = NULL;
        plc_config_entry_at(i, &key, NULL);
        const plc_cfg_origin_t origin = plc_cfg_origin(key);
        if (origin != PLC_CFG_DEFAULT) add_other(&s, key, plc_cfg_str(key, ""), origin);
    }
    for (char *const *e = environ; e && *e; ++e) {
        const char *eq = strchr(*e, '=');
        if (!eq || !eq[1] || strncmp(*e, "SOFTPLC_", 8) != 0) continue;
        /* Whole: add() cuts it, but what makes it a secret may be at its end. */
        char *key = strndup(*e, (size_t)(eq - *e));
        if (!key) continue;
        add_other(&s, key, eq + 1, PLC_CFG_ENV);
        free(key);
    }

    if (s.dropped) {
        PLC_LOG_WARN("trace: %u settings beyond the first %u are not recorded",
                     s.dropped, TRACE_SETTINGS);
    }
}

/* ---- the device table ---------------------------------------------------- */

#if SOFTPLC_WITH_EIP_SCANNER
static_assert(TRACE_DEVICES >= EIP_SCANNER_MAX_DEVICES, "every device has a row");

/** Asked of what is bound, not of the role: SOFTPLC_ADAPTERS can bring the
 *  scanner in with no role set, or leave it out whatever the role. */
static int scanner_is_bound(const plc_runtime_t *rt) {
    for (size_t k = 0; k < plc_runtime_binding_count(rt); ++k) {
        const plc_io_binding_t *b = plc_runtime_binding_at(rt, k);
        if (strcmp(b->caps.protocol, "ethernet-ip-scanner") == 0) return 1;
    }
    return 0;
}

static void collect_devices(trace_info_t *info) {
    eip_scanner_config_t table;
    char err[160];
    const char *path = plc_cfg_str("SOFTPLC_SCANNER_DEVICES",
                                   "/etc/softplc/scanner-devices.conf");
    if (eip_scanner_config_load(&table, path, err, sizeof(err)) != PLC_OK) {
        /* The adapter has read it, so it has changed or gone since. */
        PLC_LOG_WARN("trace: device table %s is not recorded: %s", path, err);
        return;
    }
    for (uint32_t k = 0; k < table.device_count; ++k) {
        const eip_scanner_device_t *d = &table.devices[k];
        snprintf(info->devices[k], sizeof(info->devices[k]),
                 "%s %u %u %u %u %u %u %u %s", d->address,
                 d->config_assembly, d->o2t_assembly, d->t2o_assembly,
                 d->o2t_bytes, d->t2o_bytes, d->o2t_rpi_us,
                 d->timeout_multiplier,
                 d->failsafe_policy == PLC_FAILSAFE_CLEAR ? "clear" : "hold");
    }
    info->device_count = table.device_count;
}
#endif

/* ---- recording ----------------------------------------------------------- */

static void on_scan(void *user, const plc_scan_view_t *v) {
    softplc_trace_t *t = user;
    trace_state_t *s = &t->state;

    s->scan    = v->scan;
    s->mono_ns = v->now;
    /* The wall time of that same instant, which is over: what the clock says
     * now, less the time since. Done each scan, so it follows a clock that is
     * being set. */
    const int64_t since = clock_ns(CLOCK_MONOTONIC) - v->now;
    s->wall_ns = clock_ns(CLOCK_REALTIME) - since;

    s->io_fault_run = v->io_fault_run;
    s->stats = *v->stats;
    s->diag  = *v->diag;
    plc_pi_read(v->pi, PLC_AREA_I, 0, s->i, t->i_bytes);
    plc_pi_read(v->pi, PLC_AREA_Q, 0, s->q, t->q_bytes);
    trace_writer_scan(t->writer, s);
}

static plc_status_t open_trace(softplc_trace_t *t, const char *instance,
                               const char *role, uint32_t cycle_us) {
    /* Checked here as well as by the writer, before the sizes are narrowed. */
    if (t->i_bytes > TRACE_IMAGE_MAX || t->q_bytes > TRACE_IMAGE_MAX) {
        return PLC_ERR_INVAL;
    }
    trace_info_t *info = calloc(1, sizeof(*info));   /* 78 KB */
    if (!info) return PLC_ERR_NOMEM;

    info->start_mono_ns = clock_ns(CLOCK_MONOTONIC);
    info->start_wall_ns = clock_ns(CLOCK_REALTIME);
    /* The pid keeps two starts apart that a coarse clock puts at one time, and
     * 0 is left to mean none. */
    info->boot_id = (uint64_t)info->start_wall_ns ^ ((uint64_t)getpid() << 40);
    if (info->boot_id == 0) info->boot_id = 1;
    info->cycle_us     = cycle_us;
    info->input_bytes  = (uint32_t)t->i_bytes;
    info->output_bytes = (uint32_t)t->q_bytes;
    info->defs         = plc_runtime_diag(t->rt)->defs;
    collect_settings(info, instance, role, cycle_us);
#if SOFTPLC_WITH_EIP_SCANNER
    if (scanner_is_bound(t->rt)) collect_devices(info);
#endif

    const plc_status_t st = trace_writer_open(&t->writer, instance, info);
    free(info);
    return st;
}

softplc_trace_t *softplc_trace_start(plc_runtime_t *rt, const char *instance,
                                     const char *role, uint32_t cycle_us,
                                     size_t i_bytes, size_t q_bytes) {
    if (!rt || !plc_cfg_bool("SOFTPLC_TRACE", 0)) return NULL;

    plc_status_t st = PLC_ERR_NOMEM;
    softplc_trace_t *t = calloc(1, sizeof(*t));
    if (t) {
        t->rt      = rt;
        t->i_bytes = i_bytes;
        t->q_bytes = q_bytes;
        st = open_trace(t, instance, role, cycle_us);
    }
    if (st != PLC_OK) {
        PLC_LOG_WARN("trace: disabled, %s; the PLC runs without it", plc_strerror(st));
        free(t);
        return NULL;
    }

    plc_runtime_set_observer(rt, on_scan, t);
    char name[128];
    trace_shm_name(name, sizeof(name), instance);
    PLC_LOG_INFO("trace: recording to %s", name);
    return t;
}

void softplc_trace_stop(softplc_trace_t *t) {
    if (!t) return;
    plc_runtime_set_observer(t->rt, NULL, NULL);
    trace_writer_close(t->writer);
    free(t);
}
