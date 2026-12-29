/* SPDX-License-Identifier: Apache-2.0 */
#include "json_out.h"

#include <inttypes.h>
#include <string.h>

/* ---- strings ------------------------------------------------------------- */

/**
 * The bytes at @p s (@p n > 0 of them) that make one UTF-8 character, or, if
 * they make none, the longest start of one - at least a byte - so that each
 * such piece is replaced once. The ranges are those of Unicode table 3-7:
 * narrowing the second byte is what rejects overlong forms, surrogates and
 * values past U+10FFFF.
 */
static size_t utf8_take(const unsigned char *s, size_t n, bool *valid) {
    const unsigned char lead = s[0];
    unsigned char lo = 0x80, hi = 0xBF;
    size_t len;

    *valid = false;
    if (lead < 0x80) {
        *valid = true;
        return 1;
    }
    if (lead >= 0xC2 && lead <= 0xDF) {
        len = 2;
    } else if (lead >= 0xE0 && lead <= 0xEF) {
        len = 3;
        if (lead == 0xE0) lo = 0xA0;
        if (lead == 0xED) hi = 0x9F;
    } else if (lead >= 0xF0 && lead <= 0xF4) {
        len = 4;
        if (lead == 0xF0) lo = 0x90;
        if (lead == 0xF4) hi = 0x8F;
    } else {
        return 1;
    }
    for (size_t k = 1; k < len; k++) {
        if (k >= n || s[k] < lo || s[k] > hi)
            return k;
        lo = 0x80;
        hi = 0xBF;
    }
    *valid = true;
    return len;
}

/* At most @p cap bytes of @p s: a field of the region need not end in a NUL. */
static void put_string(FILE *f, const char *s, size_t cap) {
    const unsigned char *p = (const unsigned char *)s;
    const size_t n = strnlen(s, cap);

    fputc('"', f);
    for (size_t at = 0; at < n;) {
        bool valid;
        const size_t len = utf8_take(p + at, n - at, &valid);
        const unsigned char c = p[at];

        if (!valid)
            fputs("\\ufffd", f);
        else if (c == '"' || c == '\\')
            fprintf(f, "\\%c", c);
        else if (c == '\n')
            fputs("\\n", f);
        else if (c == '\r')
            fputs("\\r", f);
        else if (c == '\t')
            fputs("\\t", f);
        else if (c == '\b')
            fputs("\\b", f);
        else if (c == '\f')
            fputs("\\f", f);
        else if (c < 0x20)
            fprintf(f, "\\u%04x", c);
        else
            fwrite(p + at, 1, len, f);
        at += len;
    }
    fputc('"', f);
}

#define PUT_FIELD(f, field) put_string((f), (field), sizeof(field))

void json_string(FILE *f, const char *s) {
    put_string(f, s, SIZE_MAX);
}

/* ---- pieces -------------------------------------------------------------- */

static size_t at_most(size_t n, size_t max) {
    return n < max ? n : max;
}

/* The name of @p v, or the number itself if this version knows none. */
static void put_name(FILE *f, uint32_t v, const char *const *names, size_t count) {
    if (v < count && names[v] != NULL)
        fprintf(f, "\"%s\"", names[v]);
    else
        fprintf(f, "%" PRIu32, v);
}

#define PUT_NAME(f, v, names) \
    put_name((f), (v), (names), sizeof(names) / sizeof((names)[0]))

static const char *const k_sources[] = {
    [TRACE_SRC_DEFAULT] = "default", [TRACE_SRC_FILE] = "file", [TRACE_SRC_ENV] = "env",
};
static const char *const k_states[] = {
    [PLC_DIAG_NONE] = "none",       [PLC_DIAG_WAIT_LINK] = "wait_link",
    [PLC_DIAG_RUNNING] = "running", [PLC_DIAG_STOPPED] = "stopped",
};
static const char *const k_cond_kinds[] = {
    [PLC_DIAG_ADVANCE] = "advance", [PLC_DIAG_KEEP] = "keep",
};
static const char *const k_event_kinds[] = {
    [TRACE_EV_I] = "I",       [TRACE_EV_Q] = "Q",
    [TRACE_EV_STEP] = "step", [TRACE_EV_STATE] = "state",
};

static void begin_line(FILE *f, const char *type) {
    fputs("{\"v\":1,\"type\":", f);
    json_string(f, type);
}

/* Flushed here so that a reader gets the line now, and so that a failure to
 * write is seen by the call that wrote. */
static bool end_line(FILE *f) {
    fputs("}\n", f);
    return fflush(f) == 0 && !ferror(f);
}

/* ---- hello --------------------------------------------------------------- */

static void put_defs(FILE *f, const plc_diag_defs_t *d) {
    size_t n = at_most(d->step_count, PLC_DIAG_MAX_STEPS);
    fputs(",\"steps\":[", f);
    for (size_t k = 0; k < n; k++) {
        const plc_diag_step_t *s = &d->steps[k];
        fprintf(f, "%s{\"id\":%u,\"name\":", k ? "," : "", (unsigned)s->id);
        PUT_FIELD(f, s->name);
        fprintf(f, ",\"limit_us\":%" PRId64 "}", s->limit / 1000);
    }

    n = at_most(d->cond_count, PLC_DIAG_MAX_CONDS);
    fputs("],\"conds\":[", f);
    for (size_t k = 0; k < n; k++) {
        const plc_diag_cond_t *c = &d->conds[k];
        fprintf(f, "%s{\"id\":%u,\"name\":", k ? "," : "", (unsigned)c->id);
        PUT_FIELD(f, c->name);
        fputs(",\"required\":", f);
        PUT_FIELD(f, c->required);
        fputc('}', f);
    }

    n = at_most(d->cause_count, PLC_DIAG_MAX_CAUSES);
    fputs("],\"causes\":[", f);
    for (size_t k = 0; k < n; k++) {
        const plc_diag_cause_t *c = &d->causes[k];
        fprintf(f, "%s{\"id\":%u,\"text\":", k ? "," : "", (unsigned)c->id);
        PUT_FIELD(f, c->text);
        fputs(",\"recovery\":", f);
        PUT_FIELD(f, c->recovery);
        fputc('}', f);
    }
    fputc(']', f);
}

bool json_hello(FILE *f, const char *instance, const trace_info_t *info) {
    begin_line(f, "hello");
    fputs(",\"instance\":", f);
    json_string(f, instance);
    /* The boot id is a string: a JavaScript number cannot hold 64 bits. */
    fprintf(f, ",\"boot\":\"%016" PRIx64 "\"", info->boot_id);
    fprintf(f, ",\"start_mono_us\":%" PRId64 ",\"start_wall_us\":%" PRId64,
            info->start_mono_ns / 1000, info->start_wall_ns / 1000);
    fprintf(f, ",\"cycle_us\":%" PRIu32 ",\"input_bytes\":%zu,\"output_bytes\":%zu",
            info->cycle_us, at_most(info->input_bytes, TRACE_IMAGE_MAX),
            at_most(info->output_bytes, TRACE_IMAGE_MAX));
    fputs(",\"vars\":[]", f);   /* reserved: nothing records variables yet */
    put_defs(f, &info->defs);

    size_t n = at_most(info->setting_count, TRACE_SETTINGS);
    fputs(",\"settings\":[", f);
    for (size_t k = 0; k < n; k++) {
        const trace_setting_t *s = &info->settings[k];
        fprintf(f, "%s{\"key\":", k ? "," : "");
        PUT_FIELD(f, s->key);
        fputs(",\"value\":", f);
        PUT_FIELD(f, s->value);
        fputs(",\"source\":", f);
        PUT_NAME(f, s->source, k_sources);
        fputc('}', f);
    }

    n = at_most(info->device_count, TRACE_DEVICES);
    fputs("],\"devices\":[", f);
    for (size_t k = 0; k < n; k++) {
        if (k)
            fputc(',', f);
        PUT_FIELD(f, info->devices[k]);
    }
    fputc(']', f);
    return end_line(f);
}

/* ---- state and stop ------------------------------------------------------ */

static void put_hex(FILE *f, const uint8_t *bytes, size_t n) {
    fputc('"', f);
    for (size_t k = 0; k < n; k++)
        fprintf(f, "%02x", bytes[k]);
    fputc('"', f);
}

/* Everything a state and a stop have in common: a stop is the state of the
 * scan that stopped. */
static void put_scan(FILE *f, const trace_info_t *info, const trace_state_t *s) {
    fprintf(f, ",\"scan\":%" PRIu64 ",\"mono_us\":%" PRId64 ",\"wall_us\":%" PRId64,
            s->scan, s->mono_ns / 1000, s->wall_ns / 1000);
    fputs(",\"i\":", f);
    put_hex(f, s->i, at_most(info->input_bytes, TRACE_IMAGE_MAX));
    fputs(",\"q\":", f);
    put_hex(f, s->q, at_most(info->output_bytes, TRACE_IMAGE_MAX));
    fprintf(f, ",\"io_fault_run\":%" PRIu32, s->io_fault_run);

    const plc_runtime_stats_t *t = &s->stats;
    fprintf(f, ",\"stats\":{\"scans\":%" PRIu64 ",\"overruns\":%" PRIu64
               ",\"io_faults\":%" PRIu64 ",\"last_scan_us\":%" PRIu64
               ",\"max_scan_us\":%" PRIu64 ",\"last_jitter_us\":%" PRIu64
               ",\"max_jitter_us\":%" PRIu64 "}",
            t->scans, t->overruns, t->io_faults, t->last_scan_us,
            t->max_scan_us, t->last_jitter_us, t->max_jitter_us);

    const plc_diag_now_t *d = &s->diag;
    fputs(",\"diag\":{\"state\":", f);
    PUT_NAME(f, d->state, k_states);
    fprintf(f, ",\"step\":%u,\"in_step_us\":%" PRId64, (unsigned)d->step, d->in_step / 1000);

    size_t n = at_most(d->cond_count, PLC_DIAG_MAX_ACTIVE);
    fputs(",\"conds\":[", f);
    for (size_t k = 0; k < n; k++) {
        const plc_diag_active_t *c = &d->conds[k];
        fprintf(f, "%s{\"id\":%u,\"kind\":", k ? "," : "", (unsigned)c->id);
        PUT_NAME(f, c->kind, k_cond_kinds);
        fprintf(f, ",\"group\":%u,\"ok\":%s,\"value\":", (unsigned)c->group,
                c->ok ? "true" : "false");
        PUT_FIELD(f, c->value);
        fputc('}', f);
    }

    n = at_most(d->cause_count, PLC_DIAG_MAX_AT_STOP);
    fputs("],\"causes\":[", f);
    for (size_t k = 0; k < n; k++)
        fprintf(f, "%s%u", k ? "," : "", (unsigned)d->causes[k]);
    fputs("]}", f);
}

bool json_state(FILE *f, const trace_info_t *info, const trace_state_t *s) {
    begin_line(f, "state");
    put_scan(f, info, s);
    return end_line(f);
}

bool json_stop(FILE *f, const trace_info_t *info, uint64_t serial, const trace_state_t *s) {
    begin_line(f, "stop");
    fprintf(f, ",\"serial\":%" PRIu64, serial);
    put_scan(f, info, s);
    return end_line(f);
}

/* ---- events and status --------------------------------------------------- */

bool json_events(FILE *f, const trace_event_t *ev, size_t n, uint64_t lost) {
    begin_line(f, "events");
    fprintf(f, ",\"lost\":%" PRIu64 ",\"items\":[", lost);
    for (size_t k = 0; k < n; k++) {
        const trace_event_t *e = &ev[k];
        fprintf(f, "%s[%" PRIu64 ",%" PRIu64 ",%" PRId64 ",", k ? "," : "",
                e->seq, e->scan, e->mono_ns / 1000);
        PUT_NAME(f, e->kind, k_event_kinds);
        fprintf(f, ",%u,%u,%" PRIu32 ",%" PRIu32 "]", (unsigned)e->offset,
                (unsigned)e->size, e->before, e->after);
    }
    fputc(']', f);
    return end_line(f);
}

bool json_status(FILE *f, const char *type, const char *reason) {
    begin_line(f, type);
    fputs(",\"reason\":", f);
    json_string(f, reason);
    return end_line(f);
}
