# 段階1-A PLC本体の診断記録 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 代役PLCの工程、条件、停止原因、入出力の変化をスキャンごとに記録し、`softplc-watch` でPLCの外から読めるようにする。

**Architecture:** PLC本体が、スキャンの終わりに専用の共有メモリへ書く。独立した `softplc-watch` がそれを読み取り専用で開き、JSONを1行ずつ流す。PLCは読む側を待たず、記録を制御の判断に使わない。

**Tech Stack:** C11、POSIX共有メモリ、CMake/CTest。新しい依存は足さない。Task 1 だけ Python 3 と Docker。

**Spec:** [段階1の設計書](../specs/2026-12-29-web-tool-stage1-design.md)（この計画は 4章、5章、10〜12章のうち、本体リポジトリのPLC側だけを扱う）

**進め方:** superpowers:subagent-driven-development を使う。Task ごとに新しい担当が実装し、別の担当が確かめてから次へ進む（2026-12-29、ユーザーが選択）。実装は、設計とは別のセッションで行う。

## 計画の分け方

段階1は2つのリポジトリにまたがるので、3つの計画に分ける。

| 計画 | リポジトリ | 内容 | 書く時期 |
|---|---|---|---|
| **1-A（この文書）** | soft-program-app | Macでの確認、診断の記録、登録口、`softplc-watch` | 今 |
| 1-B | virtual-commissioning | 小型設備の登録、信号名ファイル | Task 1 の結果が出て、1-A がマージされたら |
| 1-C | soft-program-app、最後に virtual-commissioning | ツール（モニタ、リプレイ、設定）、通しの試験 | Task 1 の結果が出て、1-A がマージされたら |

1-B と 1-C は、Task 1 の結果（案1で進めるか、ファイルの置き換え方）で中身が変わる。そのため、先に書かない。1-A は案1でも案2でも同じものが要る。

## Global Constraints

- 記録は `[core] trace`（環境変数 `SOFTPLC_TRACE`）で有効にする。省略時は `off` で、共有メモリを作らず、今と同じ動作にする。
- 共有メモリの名前は `/softplc.<instance>.trace`。EtherNet/IP用の共有メモリの形と版は変えない。
- PLC本体は読む側を待たない。記録の内容を制御の判断に使わない。
- 共有メモリを作れないときは、警告を出し、記録なしで運転を続ける。
- 記録の負荷: `%I`・`%Q` 各64バイトを毎スキャンすべて変える条件で、平均20マイクロ秒以下、99.9%点で100マイクロ秒以下。
- 変化の記録は65,536件、スキャンの時刻は360,000件、停止の記録は32件。
- `softplc-watch` は100ミリ秒ごとに出す。
- 本体リポジトリに、特定の設備の信号名や工程名を入れない。
- GPLv3のソフトを使わない。すべてのソースの先頭に `SPDX-License-Identifier: Apache-2.0` を置く。
- `-DSOFTPLC_WERROR=ON` で警告なし。今ある試験の期待値は変えない。
- コードのコメント、ログ、JSONのキーは英語（今のコードに合わせる）。

## Review Focus

設計書に明記がなく、使う人が困りやすいもの。それぞれ、受け持つ Task に試験を入れた。

1. PLCが強制終了され、共有メモリだけが残った → 古い値を「動いている値」として流さず、`stalled` と知らせる（Task 6）
2. 起動直後や動作中に、読む側がスキャンの途中で読む → 違うスキャンの値が混ざったものを出さない（Task 3）
3. 名前に `"`、改行、壊れたUTF-8が入っている → JSONとして正しい1行を出す（Task 5）
4. `softplc-watch` の出力先が読まれず、詰まる → PLCのスキャンは遅れない（Task 6）
5. プログラムが、登録していない番号の工程や条件を渡す → 落ちず、その番号のまま記録する（Task 2）

## ファイルの分担

| ファイル | 役割 |
|---|---|
| `include/softplc/plc_diag.h`、`src/core/plc_diag.c` | PLCプログラム向けの診断の登録口 |
| `src/trace/trace_layout.h` | 共有メモリの形。書く側と読む側だけが使う |
| `src/trace/trace_writer.h/.c` | 記録を書く。PLC本体だけが使う |
| `src/trace/trace_reader.h/.c` | 記録を矛盾なく読む |
| `src/trace/json_out.h/.c` | JSON 1行の組み立て |
| `src/app/softplc_watch.c` | `softplc-watch` の本体 |
| `src/app/softplc_trace.h/.c` | 動いている設定を集め、記録を始める。`softplc_main.c` を太らせないため |
| `tools/bench_trace.c` | 記録の負荷の計測 |

---

### Task 1: Macでの確認（使い捨て）

コードは残さない。結果だけを設計書に書く。**ユーザーの M1 Mac で動かす**ので、クラウド環境では実行できない。Task 2 以降はこの結果を待たずに進めてよい。1-B と 1-C の計画は、結果が出てから書く。

**Files:**
- Modify: `docs/superpowers/specs/2026-12-29-web-tool-stage1-design.md`（12章に結果を足す）

- [x] **Step 1: 今の起動方法を聞く**

2026-12-30 に確認した。ユーザーの Mac では、VCリポジトリの一番上で4つのコンテナが動いている。

- compose ファイル: `compose.yml`、`compose.oip.yml`、`compose.mac.yml`。`.env` もすでにある。
- サービス: `softplc`、`eic202-line1-adapter`（パネル、`127.0.0.1:8080`）、`eic202-line1-service`、`oip-web`（OIPの3D画面、`127.0.0.1:8081`）。
- 仮想リモートI/Oは、OIPからの書き込みが1秒途切れるとPLCとの接続をやめる。つながるのは、`http://127.0.0.1:8081/` でOIPを実行している間だけ。

- [x] **Step 2: 確認用の構成を作る → しない**

Mac用の構成がすでにあり、パネルも開けるため。**`compose.mac.yml` と `.env` は、作らない、上書きしない、消さない。** 前の版の手順は、ユーザーの `compose.mac.yml` を上書きし、後片付けで消すものだった。

- [x] **Step 3: 次の内容を `mac_check.py` として置き、動かす**

**OIPを実行したまま動かす。** 止まっていると、代役PLCがつながらない。途中で代役PLCを2回再起動する。設定ファイルは最後に元へ戻る。

```python
#!/usr/bin/env python3
"""使い捨て。VCリポジトリの一番上で動かす: python3 mac_check.py"""
import json, os, subprocess, time, urllib.request
from pathlib import Path

CONF = Path("machines/small-line/softplc.conf")
MARK = "# mac_check"

def compose(*a):
    return subprocess.run(["docker", "compose", *a], capture_output=True, text=True, timeout=60)

def replace(data: bytes):
    tmp = CONF.with_name(CONF.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, CONF)

def online():
    for _ in range(60):
        try:
            if json.loads(compose("exec", "-T", "softplc", "softplc", "--status").stdout)["devices"]["online"] == 1:
                return True
        except (ValueError, KeyError, TypeError):
            pass
        time.sleep(0.5)
    return False

def round_trip_ms():
    p = subprocess.Popen(["docker", "compose", "exec", "-T", "softplc", "cat"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    worst = 0.0
    try:
        for i in range(101):
            t = time.monotonic()
            p.stdin.write(b"x" * 2000 + b"\n"); p.stdin.flush()
            assert p.stdout.readline(), "exec が切れた"
            if i:  # 1回目は起動の時間を含むので数えない
                worst = max(worst, (time.monotonic() - t) * 1000)
            time.sleep(0.1)
    finally:
        p.stdin.close(); p.wait(timeout=10)
    return worst

def replaced_file_is_seen():
    before = CONF.read_bytes()
    try:
        replace(before + f"\n{MARK}\n".encode())
        compose("restart", "softplc")
        return online() and MARK in compose("exec", "-T", "softplc", "cat", "/etc/softplc/softplc.conf").stdout
    finally:
        replace(before)
        compose("restart", "softplc")

def panel():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/api/state", timeout=3) as r:
            return bool(json.load(r)["status"]["adapter_alive"])
    except OSError:
        return False

results = {"代役PLCがつながる": online(), "Macでパネルが開く": panel()}
ms = round_trip_ms()
results[f"往復の最大 {ms:.0f} ms（500 ms以内）"] = ms <= 500
results["置き換えたファイルが見える"] = replaced_file_is_seen()
for name, ok in results.items():
    print("OK  " if ok else "NG  ", name)
```

Run: `python3 mac_check.py`
Expected: 4行とも `OK`

- [x] **Step 4: 後片付けをする**

Run: `rm mac_check.py` を実行してから `git status --short`
Expected: 動かす前と同じ表示。`compose.mac.yml` と `.env` は消さない

- [x] **Step 5: 結果を設計書の12章に書き、コミットする**

日付、Mac の機種、Docker Desktop の版、4つの結果と測った値を書く。NG があれば次のとおりにする。

| NG の項目 | すること |
|---|---|
| 往復が500 msを超える | 1-C を書く前に、案2へ切り替えるかをユーザーに相談する |
| 置き換えたファイルが見えない | 1-C は、同じファイルに上書きする方式にする |
| つながらない、パネルが開かない | 原因を調べ、設計書の 6.1 を直す案をユーザーに示す |

```bash
git add docs/superpowers/specs/2026-12-29-web-tool-stage1-design.md
git commit -m "docs: record the Mac feasibility check"
```

---

### Task 2: 診断の登録口

**Files:**
- Create: `include/softplc/plc_diag.h`、`src/core/plc_diag.c`、`tests/test_plc_diag.c`
- Modify: `include/softplc/plc_runtime.h`、`src/core/plc_runtime.c`、`CMakeLists.txt`（`softplc_core` に追加）、`tests/CMakeLists.txt`

**Interfaces:**
- Consumes: `PLC_TIME`、`plc_status_t`（今ある型）
- Produces: 次の宣言。`plc_diag_t` の中身は `plc_diag.h` で公開し、Task 3 が `defs` と `now` を読む。

```c
#define PLC_DIAG_MAX_STEPS   64
#define PLC_DIAG_MAX_CONDS  128
#define PLC_DIAG_MAX_CAUSES  64
#define PLC_DIAG_MAX_ACTIVE  32   /* conditions passed in one scan */
#define PLC_DIAG_MAX_AT_STOP  8   /* causes passed in one scan     */
#define PLC_DIAG_NAME_MAX    64   /* bytes, with the NUL */
#define PLC_DIAG_TEXT_MAX   192
#define PLC_DIAG_VALUE_MAX   32

typedef enum { PLC_DIAG_NONE = 0, PLC_DIAG_WAIT_LINK, PLC_DIAG_RUNNING, PLC_DIAG_STOPPED } plc_diag_state_t;
typedef enum { PLC_DIAG_ADVANCE = 1, PLC_DIAG_KEEP = 2 } plc_diag_kind_t;

typedef struct { uint16_t id; char name[PLC_DIAG_NAME_MAX]; PLC_TIME limit; } plc_diag_step_t;
typedef struct { uint16_t id; char name[PLC_DIAG_NAME_MAX]; char required[PLC_DIAG_VALUE_MAX]; } plc_diag_cond_t;
typedef struct { uint16_t id; char text[PLC_DIAG_TEXT_MAX]; char recovery[PLC_DIAG_TEXT_MAX]; } plc_diag_cause_t;
typedef struct {
    uint32_t step_count, cond_count, cause_count;
    plc_diag_step_t  steps[PLC_DIAG_MAX_STEPS];
    plc_diag_cond_t  conds[PLC_DIAG_MAX_CONDS];
    plc_diag_cause_t causes[PLC_DIAG_MAX_CAUSES];
} plc_diag_defs_t;

typedef struct { uint16_t id; uint8_t kind, group, ok; char value[PLC_DIAG_VALUE_MAX]; } plc_diag_active_t;
typedef struct {
    uint32_t state;            /* plc_diag_state_t */
    uint16_t step;
    PLC_TIME in_step;
    uint32_t cond_count, cause_count;
    plc_diag_active_t conds[PLC_DIAG_MAX_ACTIVE];
    uint16_t causes[PLC_DIAG_MAX_AT_STOP];
} plc_diag_now_t;
typedef struct plc_diag { plc_diag_defs_t defs; plc_diag_now_t now; } plc_diag_t;

/* limit 0 = no limit. */
plc_status_t plc_diag_define_step (plc_diag_t *d, uint16_t id, const char *name, PLC_TIME limit);
plc_status_t plc_diag_define_cond (plc_diag_t *d, uint16_t id, const char *name, const char *required);
plc_status_t plc_diag_define_cause(plc_diag_t *d, uint16_t id, const char *text, const char *recovery);
/* Every scan: begin, then any number of cond and cause. */
void plc_diag_begin(plc_diag_t *d, plc_diag_state_t state, uint16_t step, PLC_TIME in_step);
void plc_diag_cond (plc_diag_t *d, uint16_t id, plc_diag_kind_t kind, uint8_t group, bool ok, const char *value);
void plc_diag_cause(plc_diag_t *d, uint16_t id);

plc_diag_t *plc_runtime_diag(plc_runtime_t *rt);   /* in plc_runtime.h; never NULL for a valid rt */
```

- `group` は、0なら「必ず成立が要る」、1〜255なら「同じ番号のうち1つが成立すればよい」。
- `state` が `PLC_DIAG_STOPPED` のときの `step` は、止まる直前の工程。
- `plc_runtime_diag()` は、記録が `off` でも使える。プログラム側に場合分けを書かせないため。

- [x] **Step 1: 失敗する試験を書く** — `tests/test_plc_diag.c`

```c
static plc_diag_t d;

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
}

static void test_limits(void) {
    memset(&d, 0, sizeof d);
    for (int i = 0; i < PLC_DIAG_MAX_STEPS; ++i)
        CHECK_EQ_INT(plc_diag_define_step(&d, (uint16_t)i, "s", 0), PLC_OK);
    CHECK_EQ_INT(plc_diag_define_step(&d, 999, "s", 0), PLC_ERR_NOMEM);
    plc_diag_begin(&d, PLC_DIAG_RUNNING, 0, 0);
    for (int i = 0; i < PLC_DIAG_MAX_ACTIVE + 5; ++i)
        plc_diag_cond(&d, 1, PLC_DIAG_ADVANCE, 0, true, "ON");
    CHECK_EQ_INT(d.now.cond_count, PLC_DIAG_MAX_ACTIVE);                       /* extra ones dropped */
}

static void test_scan_values(void) {
    memset(&d, 0, sizeof d);
    plc_diag_begin(&d, PLC_DIAG_STOPPED, 42, PLC_TIME_MS(10));                 /* 42 was never defined */
    plc_diag_cond(&d, 99, PLC_DIAG_KEEP, 3, false, "a value that is far longer than 32 bytes");
    plc_diag_cause(&d, 5);
    CHECK_EQ_INT(d.now.step, 42);
    CHECK_EQ_INT(d.now.conds[0].id, 99);
    CHECK_EQ_INT(d.now.conds[0].group, 3);
    CHECK_EQ_INT(strlen(d.now.conds[0].value), PLC_DIAG_VALUE_MAX - 1);
    CHECK_EQ_INT(d.now.causes[0], 5);
    plc_diag_begin(&d, PLC_DIAG_RUNNING, 1, 0);                                /* begin clears the last scan */
    CHECK_EQ_INT(d.now.cond_count, 0);
    CHECK_EQ_INT(d.now.cause_count, 0);
}
```

加えて `test_runtime_has_diag`: `plc_runtime_create()` 直後の `plc_runtime_diag(rt)` が `NULL` でなく、`now.state == PLC_DIAG_NONE`。

- [x] **Step 2: 失敗を確かめる**

Run: `cmake -S . -B build -DSOFTPLC_WERROR=ON && cmake --build build -j`
Expected: `plc_diag.h` がなくビルドに失敗

- [x] **Step 3: `plc_diag.c` と `plc_runtime_diag()` を実装する**

`plc_diag_t` は `struct plc_runtime` に値で持つ。`value` は `PLC_DIAG_VALUE_MAX - 1` バイトで切る（UTF-8の途中で切れた分は、Task 5 の出力側で直す）。`plc_diag_t *` が `NULL` のとき、`define` は `PLC_ERR_INVAL`、ほかは何もしない。

- [x] **Step 4: 試験が通ることを確かめる**

Run: `cmake --build build -j && ctest --test-dir build --output-on-failure`
Expected: 今ある試験も含め、すべて PASS

- [x] **Step 5: コミット**

```bash
git add include src/core tests CMakeLists.txt
git commit -m "Let a PLC program say which step it is in and what it waits for"
```

---

### Task 3: 記録の形と、書く側・読む側

**Files:**
- Create: `src/trace/trace_layout.h`、`src/trace/trace_writer.h`、`src/trace/trace_writer.c`、`src/trace/trace_reader.h`、`src/trace/trace_reader.c`、`tests/test_trace.c`
- Modify: `CMakeLists.txt`（書く側は `softplc_core`、読む側は新しい静的ライブラリ `softplc_trace_reader` に入れ、どちらも `src/trace` を PUBLIC のインクルードに足す）、`tests/CMakeLists.txt`

**Interfaces:**
- Consumes: `plc_diag_defs_t`、`plc_diag_now_t`（Task 2）、`plc_runtime_stats_t`、`plc_shm_create`、`plc_shm_close`
- Produces:

```c
/* trace_layout.h */
#define TRACE_MAGIC        0x50545243u
#define TRACE_ABI_VERSION  1u
#define TRACE_IMAGE_MAX    512u
#define TRACE_EVENTS       65536u
#define TRACE_SCANS        360000u
#define TRACE_STOPS        32u
#define TRACE_SETTINGS     96u
#define TRACE_DEVICES      16u

enum { TRACE_EV_I = 1, TRACE_EV_Q = 2, TRACE_EV_STEP = 16, TRACE_EV_STATE = 17 };
enum { TRACE_SRC_DEFAULT = 0, TRACE_SRC_FILE = 1, TRACE_SRC_ENV = 2 };

typedef struct { char key[64]; char value[256]; uint32_t source; } trace_setting_t;

typedef struct {               /* fixed before the first scan */
    uint64_t boot_id;
    int64_t  start_mono_ns, start_wall_ns;
    uint32_t cycle_us, input_bytes, output_bytes;
    uint32_t setting_count, device_count;
    trace_setting_t settings[TRACE_SETTINGS];
    char     devices[TRACE_DEVICES][256];   /* the nine columns, single-spaced */
    plc_diag_defs_t defs;
} trace_info_t;

typedef struct {               /* one scan, all from that same scan */
    uint64_t scan;
    int64_t  mono_ns, wall_ns; /* mono_ns is ctx.now, the time the program saw */
    uint32_t io_fault_run;     /* consecutive scans whose exchange failed; 0 = fresh */
    plc_runtime_stats_t stats;
    plc_diag_now_t diag;
    uint8_t  i[TRACE_IMAGE_MAX], q[TRACE_IMAGE_MAX];
} trace_state_t;

typedef struct {
    uint64_t seq;              /* 1, 2, 3 ... */
    uint64_t scan;
    int64_t  mono_ns;
    uint16_t offset;
    uint8_t  kind, size;       /* size 1 for I/Q, 2 for STEP, 4 for STATE */
    uint32_t before, after;
} trace_event_t;

/* trace_writer.h */
typedef struct trace_writer trace_writer_t;
void         trace_shm_name(char *buf, size_t len, const char *instance);
plc_status_t trace_writer_open(trace_writer_t **out, const char *instance, const trace_info_t *info);
void         trace_writer_scan(trace_writer_t *w, const trace_state_t *s);
void         trace_writer_close(trace_writer_t *w);

/* trace_reader.h */
typedef struct trace_reader trace_reader_t;
plc_status_t trace_reader_open(trace_reader_t **out, const char *instance);
bool         trace_reader_is_current(const trace_reader_t *r);  /* the name still leads to this region */
const trace_info_t *trace_reader_info(const trace_reader_t *r);
plc_status_t trace_reader_state(trace_reader_t *r, trace_state_t *out);
size_t       trace_reader_events(trace_reader_t *r, uint64_t after, trace_event_t *out, size_t cap, uint64_t *lost);
size_t       trace_reader_stops(trace_reader_t *r, uint64_t after, uint64_t *serials, trace_state_t *out, size_t cap);
plc_status_t trace_reader_scan_time(trace_reader_t *r, uint64_t scan, int64_t *mono_ns);
void         trace_reader_close(trace_reader_t *r);
```

返り値の決まり:
- `trace_reader_open`: 名前がない、または `magic` がまだない → `PLC_ERR_NOTFOUND`。版かサイズが違う → `PLC_ERR_PROTO`。ほかのエラー → `PLC_ERR_IO`。
- `trace_reader_state`: 1回もスキャンしていない → `PLC_ERR_AGAIN`。書き込みと重なったら読み直し、100回続いたら `PLC_ERR_AGAIN`。
- `trace_reader_events`: `seq > after` のものを古い順に返す。上書きで消えた件数を `*lost` に入れる。
- `trace_reader_scan_time`: 輪から消えた、または未来のスキャン → `PLC_ERR_NOTFOUND`。

- [x] **Step 1: 失敗する試験を書く** — `tests/test_trace.c`（`instance` は `trace-test-<pid>`）

| 試験 | 確かめること |
|---|---|
| `test_absent` | ない名前の `open` は `PLC_ERR_NOTFOUND` |
| `test_first_scan` | `open` 直後の `state` は `PLC_ERR_AGAIN`。1スキャン書くと、同じ `scan`、`i`、`q`、`diag` が読める |
| `test_changes_only` | 11バイトの `%I` のうち、バイト1を 0x05→0x07 に変えたスキャンで、増えるイベントは1件（`kind=TRACE_EV_I, offset=1, size=1, before=5, after=7`）。変えないスキャンでは0件 |
| `test_first_scan_baseline` | 1回目のスキャンは、全バイト0からの変化として記録する。全部のイベントを順に当てると、最後の `state` の `i`・`q` と一致する |
| `test_step_and_state` | 工程 2→3 で `TRACE_EV_STEP`（before=2, after=3）、状態 運転中→停止 で `TRACE_EV_STATE` が1件ずつ |
| `test_stop_snapshot` | `STOPPED` に変わったスキャンだけが停止の記録になり、`diag.causes`、`conds`、`i` がそのスキャンの値。止まっている間は増えない。再び動いて止まると2件目 |
| `test_stop_ring` | 40回止めると、読めるのは直近32件で、`serials` は 9〜40 |
| `test_event_ring` | 70,000件書くと、`after=0` の読み出しは65,536件、`lost == 4464`、`seq` に抜けがない |
| `test_replay_inputs` | 500スキャン、入力と間隔を擬似乱数で変える。変化の記録と `trace_reader_scan_time` から戻した各スキャンの `i` と時刻が、書いた値と全件一致 |
| `test_scan_ring` | 360,010スキャン後、`scan` 0〜9 は `PLC_ERR_NOTFOUND`、10 は読める |
| `test_no_torn_state` | 子プロセスが、毎スキャン `i`・`q` の全バイトを `scan & 0xFF` にして全速で書く。親が20万回 `state` を読み、全バイトが `scan & 0xFF` と一致 |
| `test_abi_mismatch` | 共有メモリの版を書き換えると `PLC_ERR_PROTO` |
| `test_replaced_region` | 書く側を閉じて開き直すと、古い reader の `is_current` は `false`、新しい reader の `boot_id` は別の値 |
| `test_reader_is_read_only` | 書く側が動いている間に reader を開閉しても、書く側の再 `open` 以外の動作に影響せず、名前が消えない |

- [x] **Step 2: 失敗を確かめる**

Run: `cmake -S . -B build && cmake --build build -j`
Expected: `trace_layout.h` がなくビルドに失敗

- [x] **Step 3: 形と書く側を実装する**

試験と宣言だけでは決まらない点:

- 領域の先頭は `magic`、`abi_version`、`layout_bytes`。`magic` は `trace_info_t` を書き終えてから、release で最後に書く。全体が8 MiB以下であることを `_Static_assert` で確かめる（3コンテナ構成の `/dev/shm` は16 MiB）。
- `state` と停止の各枠は seqlock にする。通し番号を奇数にして書き、偶数に戻す。イベントの各枠は、`seq` を0にしてから中身を書き、最後に `seq` を release で書く。
- 共有する中身は `_Atomic uint64_t` の配列に置き、`memory_order_relaxed` で写す。普通の `memcpy` で読むとデータ競合になるため。写す範囲は、実際に使うバイト数までにする。

```c
/* writer */                                   /* reader */
seq = s->lock + 1;  store_relaxed(lock, seq);  a = load_acquire(lock); if (a & 1) retry;
fence_release();    copy_in_relaxed(...);      copy_out_relaxed(...);  fence_acquire();
store_release(lock, seq + 1);                  if (load_relaxed(lock) != a) retry;
```

- 書く側は、前のスキャンの `i`・`q`・工程・状態を自分のメモリに持ち、共有メモリから読み戻さない。
- `trace_writer_scan` は、メモリの確保、ログ、システムコールをしない。
- `input_bytes` か `output_bytes` が `TRACE_IMAGE_MAX` を超える `open` は `PLC_ERR_INVAL`。

- [x] **Step 4: 読む側を実装する**

- `O_RDONLY` と `PROT_READ` で開く。`plc_shm_attach` は読み書きで開くので使わない。
- **共有メモリに `flock` をかけない。** `plc_shm_create` は、ほかの者がロックを持つと「同じ名前のPLCが動いている」と判断する。読む側が一瞬でもロックすると、PLCの起動を失敗させるおそれがある。
- `is_current` は、名前から開き直した `st_ino` と、開いている領域の `st_ino` を比べる。

- [x] **Step 5: 試験が通ることを確かめる**

Run: `cmake --build build -j && ctest --test-dir build -R test_trace --repeat until-fail:20 --output-on-failure`
Expected: 20回とも PASS

- [x] **Step 6: コミット**

```bash
git add src/trace tests CMakeLists.txt
git commit -m "Record every scan in a region a reader cannot disturb"
```

---

### Task 4: PLC本体で記録を有効にする

**Files:**
- Create: `src/app/softplc_trace.h`、`src/app/softplc_trace.c`、`tests/test_trace_runtime.c`、`tools/bench_trace.c`
- Modify: `include/softplc/plc_runtime.h`、`src/core/plc_runtime.c`、`include/softplc/plc_config.h`、`src/core/plc_config.c`、`src/app/softplc_main.c`、`tests/test_plc_config.c`、`tests/CMakeLists.txt`、`CMakeLists.txt`

**Interfaces:**
- Consumes: Task 2 と Task 3 の宣言
- Produces:

```c
/* plc_runtime.h: called at the end of every completed scan. NULL detaches. */
typedef struct plc_scan_view {
    uint64_t scan; PLC_TIME now; uint32_t io_fault_run;
    const plc_process_image_t *pi; const plc_runtime_stats_t *stats; const plc_diag_now_t *diag;
} plc_scan_view_t;
typedef void (*plc_scan_observer_fn)(void *user, const plc_scan_view_t *v);
void plc_runtime_set_observer(plc_runtime_t *rt, plc_scan_observer_fn fn, void *user);

/* plc_config.h */
typedef enum { PLC_CFG_DEFAULT = 0, PLC_CFG_FILE = 1, PLC_CFG_ENV = 2 } plc_cfg_origin_t;
plc_cfg_origin_t plc_cfg_origin(const char *key);   /* same precedence as plc_cfg_str */

/* softplc_trace.h: returns NULL when trace is off or cannot be opened. */
typedef struct softplc_trace softplc_trace_t;
softplc_trace_t *softplc_trace_start(plc_runtime_t *rt, const char *instance, const char *role,
                                     uint32_t cycle_us, size_t i_bytes, size_t q_bytes);
void softplc_trace_stop(softplc_trace_t *t);
```

- [x] **Step 1: 失敗する試験を書く**

`tests/test_plc_config.c` に足す: 環境変数だけ、ファイルだけ、両方（環境変数が勝つ）、空の環境変数（ファイルが勝つ）、どちらもない、の5通りの `plc_cfg_origin`。

`tests/test_trace_runtime.c` は実際の `softplc`（`SOFTPLC_PATH`）を子プロセスで動かす。`SOFTPLC_CONFIG` に一時ファイルを渡し、`role = none` とする。

| 試験 | 確かめること |
|---|---|
| `test_off_by_default` | `trace` なしでは `/softplc.<instance>.trace` ができず、終了コードは0 |
| `test_on_from_file` | ファイルの `trace = on` で読める。スキャンが進む。`cycle_us` がファイルの値 |
| `test_settings_origin` | ファイルの `cycle_us` は `TRACE_SRC_FILE`、環境変数の `SOFTPLC_FAILSAFE` は `TRACE_SRC_ENV`、書いていない `SOFTPLC_LOG_LEVEL` は値 `info` で `TRACE_SRC_DEFAULT` |
| `test_devices` | `role = scanner` で、機器表の各行が空白1つ区切りの9項目で入る（コメントは入らない）。`SOFTPLC_WITH_EIP_SCANNER` のときだけ動かす |
| `test_region_removed` | `SIGTERM` で終わると、名前が消える |
| `test_trace_failure_is_not_fatal` | 先に別プロセスが同じ名前の領域を `trace_writer_open` で持っていると、警告を出し、運転は続いて終了コード0 |

プロセス内の試験 `test_observer`: `plc_runtime_scan_once()` を3回呼び、`scan` が 0、1、2、`now` がプログラムの受け取った `ctx->now` と一致。交換が失敗するアダプタでは `io_fault_run` が 1、2、3 と増え、成功すると0に戻る。

- [x] **Step 2: 失敗を確かめる**

Run: `cmake -S . -B build && cmake --build build -j`
Expected: `plc_cfg_origin` などがなくビルドに失敗

- [x] **Step 3: 実装する**

- 観測の呼び出しは、`plc_runtime_scan_once` の統計を更新した後に置く。
- 記録する設定は、`ROLE`、`INSTANCE`、`ADAPTERS`、`CYCLE_US`、`FAILSAFE`、`MAX_SCANS`、`LOG_LEVEL`、`TRACE` の有効な値と、設定ファイルのほかの項目、`SOFTPLC_` で始まる環境変数。重なりは除く。`CYCLE_US` は、不正な値が既定値に置き換わった後の、実際に使う数字にする。
- 機器表は `eip_scanner_config_load` で読み直し、9項目に組み立てる。スキャナのアダプタが組み込まれているときだけ（レビューで変更。3コンテナ構成は `role` を書かず `SOFTPLC_ADAPTERS` だけでスキャナを使うため、`role` では判断できない）。
- 名前が秘密らしい設定（`TOKEN`、`PASSWORD`、`SECRET`、`AUTH`、末尾の `KEY` など。切る前の名前で判定する）は、値を `(hidden)` にして記録する。`softplc-watch` の出力はログに残りやすいため（レビューで追加）。
- `boot_id` は、起動の実時刻（ナノ秒）と `getpid()` から作り、0を避ける。
- 本体の設定（上の行の `ROLE` から `TRACE` まで）は、不正な値が既定値に置き換わったら、出どころを「既定値」として記録する。ほかの設定は、書かれたとおりに記録する。理由: 設計書 5.1 は、有効な値とその出どころを残すと決めている。ほかの設定は、何が有効かを本体が知らない。
- `wall_ns` は、そのスキャンの開始の実時刻にする。理由: `mono_ns` と同じ瞬間を指すため。
- 96件を超える設定は記録せず、件数を示す警告を1回出す。理由: 黙って落とさないため。
- `softplc_main.c` では、プログラムの登録が済んだ後、最初のスキャンの前に `softplc_trace_start` を呼ぶ。工程の名前が登録された後でないと、情報に入らないためである。`i_bytes`・`q_bytes` には、アダプタを並べた合計（`i_offset`、`q_offset`）を渡す。終了の経路（失敗を含む）で `softplc_trace_stop` を呼ぶ。
- ログは1行: 成功 `trace: recording to <name>`、失敗 `trace: disabled, <reason>; the PLC runs without it`。

- [x] **Step 4: 計測プログラムを書く** — `tools/bench_trace.c`

`trace_writer_scan` を、`%I`・`%Q` 各64バイトを毎回すべて変え、条件8個で100,000回呼ぶ。1行で出す: `mean_us=<x.x> p99.9_us=<x.x> max_us=<x.x>`。`--check` を付けると、平均20または99.9%点100を超えたとき終了コード1。CMakeには `bench_exchange` と同じ条件で足すが、`SOFTPLC_WITH_EIP` には依存させない。

- [x] **Step 5: 試験と計測をする**

Run: `cmake --build build -j && ctest --test-dir build --output-on-failure && ./build/bench_trace --check`
Expected: すべて PASS、`bench_trace` は終了コード0。出た数字と機械の名前をコミットの本文に書く

- [x] **Step 6: コミット**

```bash
git add include src tests tools CMakeLists.txt
git commit -m "Record scans when [core] trace is on"
```

---

### Task 5: JSONの出力

**Files:**
- Create: `src/trace/json_out.h`、`src/trace/json_out.c`、`tests/test_json_out.c`
- Modify: `CMakeLists.txt`（`softplc_trace_reader` に追加）、`tests/CMakeLists.txt`

**Interfaces:**
- Consumes: Task 3 の型
- Produces: 1回の呼び出しで、改行で終わるJSONを1行書く関数。書き込みに失敗したら `false`。

```c
void json_string(FILE *f, const char *s);                       /* with the quotes */
bool json_hello (FILE *f, const char *instance, const trace_info_t *info);
bool json_state (FILE *f, const trace_info_t *info, const trace_state_t *s);
bool json_stop  (FILE *f, const trace_info_t *info, uint64_t serial, const trace_state_t *s);
bool json_events(FILE *f, const trace_event_t *ev, size_t n, uint64_t lost);
bool json_status(FILE *f, const char *type, const char *reason); /* waiting, stalled, error */
```

出力の形。これは 1-C のツールとの約束になるので、このとおりにする。時刻はマイクロ秒の整数、`boot` は16桁の16進の文字列（JavaScriptの数の桁を超えるため）、`i`・`q` は使用範囲だけの16進。

```json
{"v":1,"type":"hello","instance":"small-line","boot":"18a4c0f2b7d10e33","start_mono_us":1,"start_wall_us":2,"cycle_us":10000,"input_bytes":11,"output_bytes":8,"vars":[],"steps":[{"id":2,"name":"下降","limit_us":3200000}],"conds":[{"id":3,"name":"シリンダ下限","required":"ON"}],"causes":[{"id":5,"text":"...","recovery":"..."}],"settings":[{"key":"SOFTPLC_CYCLE_US","value":"10000","source":"file"}],"devices":["192.168.250.1 199 148 100 8 10 10000 2 clear"]}
{"v":1,"type":"state","scan":120,"mono_us":1,"wall_us":2,"i":"0105","q":"04","io_fault_run":0,"stats":{"scans":121,"overruns":0,"io_faults":0,"last_scan_us":90,"max_scan_us":300,"last_jitter_us":10,"max_jitter_us":80},"diag":{"state":"running","step":2,"in_step_us":1200000,"conds":[{"id":3,"kind":"advance","group":0,"ok":false,"value":"OFF"}],"causes":[]}}
{"v":1,"type":"stop","serial":4,"scan":440, "...":"以下は state と同じ項目"}
{"v":1,"type":"events","lost":0,"items":[[4465,120,1,"I",1,1,5,7]]}
{"v":1,"type":"waiting","reason":"not_found"}
```

- `diag.state` は `none`、`wait_link`、`running`、`stopped`。`source` は `default`、`file`、`env`。
- 条件の `kind` の2つ目は `keep` と書く。理由: `PLC_DIAG_KEEP` に合わせる（上の例には `advance` しかない）。
- `diag.causes` は、番号だけの配列にする（例: `[1]`）。理由: 文言と復旧方法は `hello` の `causes` にある。
- `items` は `[seq, scan, mono_us, kind, offset, size, before, after]`。`kind` は `I`、`Q`、`step`、`state`。知らない種類は数字のまま出す。

- [x] **Step 1: 失敗する試験を書く**

`json_string` の入力と出力:

| 入力（C文字列） | 出力 |
|---|---|
| `下降` | `"下降"` |
| `a"b\\c` | `"a\"b\\c"`（JSONとして `a"b\c`） |
| `a\nb\x01` | `"a\nb\u0001"`（JSONのエスケープ） |
| `\xE4\xB8`（途中で切れたUTF-8） | `"\ufffd"` |
| `\xFF` + `A` | `"\ufffdA"` |

ほかに、`json_hello`、`json_state`、`json_stop`、`json_events` を `open_memstream` に書き、上の形と文字列で完全一致すること。書けない `FILE *`（`/dev/full` を `setvbuf` で無バッファにしたもの）では `false` を返すこと。

- [x] **Step 2: 失敗を確かめる**

Run: `cmake -S . -B build && cmake --build build -j`
Expected: `json_out.h` がなくビルドに失敗

- [x] **Step 3: 実装する**

壊れたUTF-8は、最大の不正な並びごとに `\ufffd` 1つへ置き換える。長すぎる符号化とサロゲートも不正とする。各関数は最後に `fflush` し、`ferror` で判定する。

- [x] **Step 4: 試験が通ることを確かめる**

Run: `cmake --build build -j && ctest --test-dir build -R test_json_out --output-on-failure`
Expected: PASS

- [x] **Step 5: コミット**

```bash
git add src/trace tests CMakeLists.txt
git commit -m "Write trace records as JSON lines"
```

---

### Task 6: softplc-watch

**Files:**
- Create: `src/app/softplc_watch.c`、`tests/test_softplc_watch.c`
- Modify: `CMakeLists.txt`、`tests/CMakeLists.txt`、`docker/Dockerfile.softplc`、`docker/Dockerfile.plc-core`、`.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `trace_reader_*`（Task 3）、`json_*`（Task 5）、`plc_config_bootstrap`、`plc_cfg_str`
- Produces: `softplc-watch [--once] [--until-stdin-closes] [INSTANCE]`（`--until-stdin-closes` はレビューで追加。標準入力が閉じたら終了コード0で終わる）

動作の決まり:

- `INSTANCE` を省くと `SOFTPLC_INSTANCE` の値、なければ `default`。知らないオプションと余分な引数は、使い方を標準エラーに出して終了コード2。
- つながったら `hello` → 残っている `stop`（古い順）→ 残っている `events`（1行1,000件まで）→ `state`。その後は100ミリ秒ごとに、新しい `stop`、新しい `events`（あれば）、`state` を出す。
- 領域がなければ `waiting`（`reason` は `not_found`）を1回だけ出し、200ミリ秒ごとに試す。版が違えば `error`（`reason` は `incompatible`）を出して終了コード5。
- スキャンが、1秒と周期の10倍の長い方のあいだ進まなければ、`stalled`（`reason` は `no_scan`）を1回出す。止まっている間は `state` を出さない。進んだら `state` を再開する。
- `is_current` が `false` になったら `waiting` に戻り、つながったら `hello` から出し直す。
- `--once` は `hello`、`stop`、`state` を出して終わる。終了コードは、出せたら0、領域がなければ4、版が違えば5。
- 標準出力に書けなくなったら終わる（`SIGPIPE` は既定の動作のまま）。

実装で変えた点:

- 新しさは、最後のスキャンの終わり（`mono_ns` + `last_scan_us`）から判断する。上の上限より古ければ、つないだ直後でも `stalled` を出し、`state` は出さない。`--once` は `hello`、`stop`、`stalled` を書いて終了コード4。理由: 設計書は、古い値を今の値として見せることを禁じている。
- 領域が読めないときは `error`（`reason` は `io`）を出して終了コード1。理由: 「PLCが動いていない」と区別するため。
- 試験で周期超過を比べる相手のPLCは、見ている側のPLCと同時に動かす。理由: 機械の揺れが両方に同じように出るため。

- [x] **Step 1: 失敗する試験を書く** — 実際の `softplc` と `softplc-watch` を子プロセスで動かす

| 試験 | 確かめること |
|---|---|
| `test_once_absent` | 終了コード4、出力は `waiting` の1行 |
| `test_bad_option` | `--nope` は終了コード2、標準出力は空 |
| `test_stream_order` | 下の `softplc_watch_fixture` を相手に、最初の行が `hello`、次に `events`、`state`。1秒で `state` が8〜11行 |
| `test_restart` | PLCを `SIGTERM` で止めて起動し直すと、`waiting` のあと、別の `boot` の `hello` が出る |
| `test_killed_core_is_stalled` | PLCを `SIGKILL` すると、2秒以内に `stalled` が1行だけ出て、その後1秒間 `state` が出ない |
| `test_incompatible` | 版の違う領域で終了コード5 |
| `test_stuck_reader_does_not_slow_the_core` | `softplc-watch` の出力パイプを読まずに3秒置き、次に `SIGSTOP`、最後に `SIGKILL` する。その間、PLCのスキャンが進み続け、`overruns` が、`softplc-watch` を動かさない同じ長さの運転より増えない。周期は10 ms。共有のCIで揺れるので、増えたら最大10回までやり直し、毎回増えたら失敗とする（3回では、混んだ機械で偶然失敗しうるため、レビューで変更。このリポジトリを使うイメージの作成も止めてしまう） |

停止と日本語の名前を通しで確かめるため、試験用のPLCプログラム `tests/watch_program/stopper.c` を足し、`SOFTPLC_PROGRAM_DIR` と同じ作りの別の実行ファイル `softplc_watch_fixture` を作る。このプログラムは、工程1「準備」を0.1秒、工程2「確認待ち」を制限0.3秒で待ち、時間切れで原因1「時間切れ」で止まる。設備の名前は使わない。`test_stop_record` は、`stop` の行に `"step":2`、`"causes":[1]` があり、`hello` に `確認待ち` があることを確かめる。

- [x] **Step 2: 失敗を確かめる**

Run: `cmake -S . -B build && cmake --build build -j`
Expected: `softplc_watch.c` がなくビルドに失敗

- [x] **Step 3: 実装する**

`softplc-watch` は `softplc_trace_reader` と `softplc_core` だけにリンクする。アダプタは要らない。待ちは `clock_nanosleep` の絶対時刻で、100ミリ秒の間隔をずらさない。

- [x] **Step 4: 試験が通ることを確かめる**

Run: `cmake --build build -j && ctest --test-dir build -R softplc_watch --repeat until-fail:5 --output-on-failure`
Expected: 5回とも PASS

- [x] **Step 5: イメージとCIに入れる**

- `Dockerfile.softplc` と `Dockerfile.plc-core` に `COPY --from=build /src/build/softplc-watch /usr/local/bin/softplc-watch` を足す。
- CIの `images` に、記録を有効にしたコンテナを起動し、`docker exec <name> softplc-watch --once` の終了コードが0で、出力に `"type":"state"` があることを確かめる Step を足す。最後にコンテナを消す。
- CIの `build-and-test` に `./build/bench_trace` を足す。`--check` は付けない（共有の機械の数字で合否を決めないため）。

- [x] **Step 6: コミット**

```bash
git add src tests docker CMakeLists.txt .github
git commit -m "Add softplc-watch, which streams the trace as JSON"
```

---

### Task 7: 文書と、最後の確認

**Files:**
- Create: `docs/adr/0011-trace-is-observation-only.md`
- Modify: `docs/adr/README.md`、`README.md`、`docker/README.md`、`docs/architecture.md`、`examples/config/softplc.conf`、`include/softplc/user_program.h`（診断の登録口への案内）

**Interfaces:**
- Consumes: Task 2〜6 で決めた名前と動作
- Produces: なし

- [x] **Step 1: ADR 0011 を書く**

今あるADRと同じ見出しと英語で、次を残す。決定: 記録は観測専用で、制御の判断に使わず、既定で無効。理由: ADR 0002（PLCのメモリを共有しない）との違いは、写しを一方向に出すだけで、読む側は書けないこと。結果: `softplc` のオプションでなく別の実行ファイルにした理由、読む側が `flock` を使わない理由、再起動で記録が消えること。

- [x] **Step 2: ほかの文書を直す**

- `README.md`: PLC core の表に `SOFTPLC_TRACE`（既定 `off`）を足す。`softplc-watch` の使い方と、プログラムから診断を登録する短い例を足す。
- `examples/config/softplc.conf`: `# trace = off` を、共有メモリを約6 MB使うことの説明と一緒に、コメントで足す。
- `docker/README.md`: 共有メモリの名前の一覧に `/softplc.<instance>.trace` を足す。
- `docs/architecture.md`: 記録の流れを1節足す。

- [x] **Step 3: 全体を確かめる**

Run: `cmake -S . -B build -DSOFTPLC_WITH_OPENER=OFF -DSOFTPLC_WERROR=ON && cmake --build build -j && ctest --test-dir build --output-on-failure && SOFTPLC_CONFIG=examples/config/softplc.conf ./build/softplc --show-config && tests/program_dir_check.sh && tools/entrypoint_restart_check.sh build`
Expected: すべて成功

- [x] **Step 4: 使わない人への影響がないことを確かめる**

Run: `git diff origin/main --stat -- src/adapters docker/entrypoint.sh docker/docker-compose.yml docker/docker-compose.single.yml`
Expected: 何も出ない

- [x] **Step 5: ユーザーの Mac で負荷を測る**

ユーザーに、実装したブランチで次を動かしてもらい、出た1行を設計書の12章に書く。

Run: `docker build -f docker/Dockerfile.softplc --target build -t softplc-bench . && docker run --rm softplc-bench /src/build/bench_trace --check`
Expected: 終了コード0。超えたら、マージの前にユーザーへ数字を示して相談する

- [x] **Step 6: コミットし、PRを出す**

```bash
git add docs README.md docker/README.md examples include
git commit -m "Document the trace and record why it is observation only"
```

---

## 1-C の計画に引き継ぐこと

- イベント1より前のイメージは全て0、ステップは0、状態は `none`。イベントが失われた所は、後のイベントの `before` を使う。その後に変化がない所は、次の `state` の行で直す。
- `state` と `stop` の行は、それまでに出た `events` より新しいことがある。イベントは行の順でなく、スキャン番号で当てる。
- 知らない行の種類とイベントの種類は読み飛ばす。
- `settings` のうち本体の設定は効いている値。ほかは書かれたままと出所なので、誤った値とは分からず、既定のままのものは出ない。
- `--once` の終了コード4は、記録がないか、動いているスキャンがないかのどちらか。最後の行（`waiting` か `stalled`）で見分ける。
- **`softplc-watch` は、標準入力をつないだまま、`--until-stdin-closes` を付けて呼ぶ。** `docker compose exec -T` は標準入力をつなぐ（`docker exec` なら `-i`）。`docker exec` は、クライアントだけが終わってもコンテナの中のプロセスを終わらせない。実際のコンテナで確かめた（2026-12-30）: オプションなしでは、SIGKILL、SIGTERM、SIGINT のどれでも残り、オプションを付けると残らない。
- 記録を読めないときの `error` の理由は `io`（終了コード1）。
- スキャンごとの時刻の表は共有メモリにだけあり、JSONには出ない。入力の再生（段階3）には新しい行の種類が要るので、知らない種類は読み飛ばせるようにする。

## 設計書との対応

| 設計書 | 受け持つ所 |
|---|---|
| 5.1 診断の記録 | Task 3、4 |
| 5.2 診断の登録口 | Task 2 |
| 5.3 softplc-watch | Task 5、6 |
| 8.1 拡張への備え（種類の番号、`vars` の場所、同じスキャンの値） | Task 3、5 |
| 8.2 入力を再生するための記録 | Task 3 の `test_replay_inputs` |
| 10章 PLCへの影響、切り離し | Task 4 の計測、Task 6 の `test_stuck_reader_does_not_slow_the_core`、Task 7 の Mac での計測 |
| 12章 小さな確認 | Task 1、Task 7 の Step 5 |
| 6章（小型設備。6.1 の追加はやめた） | 計画 1-B |
| 7章〜9章（画面、設定、安全）、10章の残り | 計画 1-C |
