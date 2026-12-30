# 段階1-C1 ツールのモニタとリプレイ 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 自分のPCのブラウザで、代役PLCの今の状態と、止まった工程・原因・その瞬間の値を見て、止まった前後をさかのぼれるようにする。

**Architecture:** 自分のPCで動く Python のツールが、`docker compose exec -T` で `softplc-watch` を動かし、JSONの行を読む。ツールの中で変化を時間軸に組み立て、`127.0.0.1` のHTTPとWebSocketでブラウザに渡す。PLCには何も書かない。

**Tech Stack:** Python 3.12以上、aiohttp、ビルド不要の HTML/CSS/JavaScript（ESモジュール）。試験は pytest と Playwright（Python版）。

**Spec:** [段階1の設計書](../specs/2026-12-29-web-tool-stage1-design.md)（この計画は 7.1〜7.3、8.1の画面と記録、8.2の段階1分、9章、10〜12章のうちモニタとリプレイ）。画面の配置は[見本](../specs/2026-12-29-web-tool-stage1-mockup.html)に合わせる。

**承認と進め方:** 2026-12-30 にユーザーが承認した。superpowers:subagent-driven-development を使い、Task ごとに新しい担当が実装し、別の担当が確かめてから次へ進む（1-A と同じ）。実装は、計画とは別のセッションで行う。

## 計画の分け方

1-C を2つに分ける。モニタとリプレイだけで「なぜ止まったか」がわかる道具になり、設定がなくても使える。設定はファイルを書き、PLCを再起動するので、危険の種類が違い、分けてレビューするほうがよい。

| 計画 | 動くもの |
|---|---|
| **1-C1（この文書）** | モニタとリプレイ。小型設備で動かし、停止の表示を通しで試す |
| [1-C2](2026-12-30-web-tool-stage1c2-settings.md) | 設定の変更と反映。小型設備で通しで試す |

通しの試験は、それぞれの計画の最後に、対応する分を置く。順番（モニタとリプレイ → 設定 → 通し）は変わらず、1-C1 の時点で使い始められる。

### PRの順番と依存

| 順 | リポジトリ | 内容 | 始める条件 |
|---|---|---|---|
| 1 | soft-program-app | この計画の Task 1〜7 と Task S | この計画書の承認。1-B を待たない |
| 2 | virtual-commissioning | Task 8 | 1-B（PR #5）と、上の1のPRがマージ済み |
| 3 | soft-program-app | 1-C2 の Task 1〜7 | 上の1がマージ済み。2は待たない |
| 4 | virtual-commissioning | 1-C2 の Task 8 | 上の2と3がマージ済み |

- VCリポジトリの `claude/stop-record`（1-B）には push しない。
- VC側の Step のチェックもこの計画書に付ける。Task 8 のチェックは、soft-program-app の次のPR（1-C2）に入れる。

## Global Constraints

- Python 3.12以上。実行に要る依存は `aiohttp>=3.9,<4` だけ（仮想リモートI/Oと同じ範囲）。ほかは標準ライブラリ。
- 待ち受けは `127.0.0.1` だけ。ほかのアドレスで待つ引数や設定を作らない。ポートの初期値は 8100（8080、8081、8090 は使用中）。
- すべての要求で `Host` を、GET と HEAD 以外の要求と WebSocket で `Origin` を調べる。
- Dockerの操作は、状態、ログ、再起動、`softplc-watch` の4つだけを決まった引数で呼ぶ（1-C1 で使うのは、状態と `softplc-watch` だけ）。画面から来た文字列をコマンドに入れない。シェルを通さない。
- 画面の部品はすべて同梱し、外部を参照しない。変換の手順を作らない。横幅1024px以上。
- 値の書き換え、強制、一時停止は作らない。PLC本体、`softplc-watch`、イメージの中身は変えない。
- 古い値、わからない値を、今の正しい値のように見せない。わからないものは「不明」か「記録なし」と書き、OFF と書かない。
- ツールに設備の信号名、工程名、番地を入れない（試験の材料にも、小型設備の名前を使わない）。
- キーエンスのロゴ、アイコン、製品名を使わない。有償ソフトとGPLv3のソフトを使わない。
- 自作のソースの先頭に `SPDX-License-Identifier: Apache-2.0`。コード、コメント、ログ、JSONのキーは英語。画面の文は日本語。
- 1関数50行、複雑さ10まで（`ruff`。VCリポジトリの上限と同じ）。試験の期待値は決め打ちで書く。外部への呼び出しには必ず時間切れを付ける。
- ユーザーの `.env` と `compose.mac.yml` を変えさせない。

## 品質の目標と、確かめる Step

| 目標（設計書10章） | CI で確かめる | ユーザーの Mac で確かめる |
|---|---|---|
| PLC内の変化が500ミリ秒以内に画面に出る（100回の最大値） | Task 7 Step 1（本物のPLCからDOMまで）、Task 8 Step 4（コンテナ越し） | Task 8 Step 7 |
| 工程、原因、その瞬間の値がすべて正しい | Task 8 Step 3（5つの原因と、時間切れ5つ） | Task 8 Step 7（安全ドアの1件） |
| ツールを止める、固める、強制終了しても、スキャンの停止と周期超過の増加が0回 | 1-A の `test_stuck_reader_does_not_slow_the_core`（済み）、Task 7 Step 1 の `test_tool_does_not_disturb_the_plc` | — |
| 知らない種類の記録を受け取っても、ほかの値の表示が続く | Task 3 Step 1、Task 5 Step 1 | — |

「PLCへの影響（記録の負荷）」は 1-A で確認済み。設定に関する2つの目標は 1-C2 で確かめる。

## Review Focus

1. PCのスリープなどで `docker compose exec` が生きたまま黙る → 1秒で灰色にし、5秒でつなぎ直す（Task 2 `test_silent_watch_is_restarted`）。
2. 停止を見ている間にPLCが再起動する → 見ていた停止は消えず、新しいPLCの値と混ざらない（Task 3 `test_restart_starts_a_new_run`）。
3. `failsafe = hold` で通信プロセスだけが止まる → 接続状態のバイトは「接続中」のまま固まる。それでも「入力の値は信用できない」と出す（Task 5 `test_frozen_health_byte`）。
4. 工程や信号の名前に `<`、`&`、とても長い文字列が入っている → 文字として出し、配置を崩さない（Task 5 `test_names_are_text`）。
5. 画面を2つ開く、開いたままツールを起動し直す → どちらも正しく更新され、自動でつながり直す（Task 4 `test_two_pages`、Task 5 `test_page_reconnects`）。

## ファイルの分担

すべて `webtool/` の下。Dockerfile は決まったフォルダだけを写すので、イメージは変わらない。

| ファイル | 役割 |
|---|---|
| `pyproject.toml` | パッケージ `softplc-tool`、`[dev]` の依存、`ruff` と `pytest` の設定 |
| `softplc_tool/__main__.py` | 引数を読み、起動する |
| `softplc_tool/equipment.py` | 設備フォルダの `plc-tool.toml` を読む |
| `softplc_tool/signals.py` | 信号名ファイルを読み、動いているPLCと合うかを答える |
| `softplc_tool/docker.py` | Dockerを呼ぶ唯一の場所 |
| `softplc_tool/watcher.py` | `softplc-watch` を動かし続け、つながりの状態を決める |
| `softplc_tool/timeline.py` | 変化の列から、任意のスキャンの値を復元する |
| `softplc_tool/session.py` | 届いた行をまとめて持つ（今の状態、停止の履歴、時間軸） |
| `softplc_tool/server.py` | HTTPとWebSocket、`Host` と `Origin` の検査 |
| `softplc_tool/static/index.html`、`app.css` | 画面の枠 |
| `softplc_tool/static/js/app.js` | 起動、WebSocket、モードとツリー、中央の画面の差し替え |
| `softplc_tool/static/js/model.js` | 番地と値の読み取り、信用できるかの判定。DOMに触らない |
| `softplc_tool/static/js/views/monitor.js`、`replay.js` | 中央の画面 |
| `softplc_tool/static/js/panels/watchlist.js`、`history.js`、`statusbar.js` | 登録モニタ、停止の履歴、一番下の表示 |
| `tests/fake_docker.py` | `docker` の代わりに置く実行ファイル |

依存の向きは `server → session → timeline`、`watcher → docker`。逆向きに使わない。

---

### Task 1: パッケージと、設備フォルダの読み取り

**Files:**
- Create: `webtool/pyproject.toml`、`webtool/softplc_tool/__init__.py`、`equipment.py`、`signals.py`、`webtool/tests/test_equipment.py`、`webtool/tests/test_signals.py`、`webtool/tests/data/equipment/`（`plc-tool.toml`、`softplc.conf`、`scanner-devices.conf`、`signals.json`）
- Modify: `.github/workflows/ci.yml`、`.gitignore`（`__pycache__/`、`*.egg-info/`、`.venv/`、`.pytest_cache/`、`.ruff_cache/`）、`tests/test_proc.c`

**Interfaces:**
- Produces:

```python
class EquipmentError(Exception): ...          # 文は日本語。何が悪く、どう直すか

@dataclass(frozen=True)
class Equipment:
    folder: Path; id: str; name: str; compose_dir: Path; service: str
    settings: Path; devices: Path; signals: Path | None
def load_equipment(folder: Path) -> Equipment

@dataclass(frozen=True)
class Signal:
    area: str; byte: int; bit: int; name: str; desc: str     # area は "I" か "Q"
@dataclass(frozen=True)
class SignalNames:
    input_bytes: int; output_bytes: int; signals: tuple[Signal, ...]
def load_signals(path: Path) -> SignalNames                  # 読めなければ EquipmentError
def mismatch(names: SignalNames, hello: dict) -> str | None  # 合わない理由（日本語）。合えば None
```

設備フォルダの `plc-tool.toml`。場所は設備フォルダからの相対で書く:

```toml
version = 1
name = "試験設備"
compose_dir = "../.."              # docker compose を呼ぶフォルダ
service = "softplc"
settings = "softplc.conf"
devices = "scanner-devices.conf"
signals = "signals.json"           # 省略できる。省略すると番地だけで出す
```

決まり:

- `id` は「フォルダ名-絶対パスのSHA-256の先頭8桁」。ブラウザに残す選択の名前に使う。
- 知らないキー、足りないキー、`version` が1でないものはエラー。文に、ファイル名とキーの名前を入れる。
- `settings` と `devices` は、シンボリックリンクをたどった先も設備フォルダの中にあること。外ならエラー。
- `service` は `[A-Za-z0-9][A-Za-z0-9_.-]*` だけを通す（`-` で始まる名前がオプションとして読まれないようにする）。
- `signals.json` は 1-B の形（`version` 1、`input_bytes`、`output_bytes`、`signals[]` の `area`、`byte`、`bit`、`name`、`desc`）。知らないキーは無視する。壊れていてもツールは起動し、番地だけで出して理由を示す。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_load` | 上の見本で、`service == "softplc"`、`settings` が絶対パス、`compose_dir` が2つ上 |
| `test_missing_file` | `plc-tool.toml` がないフォルダで、文にそのパスが入る |
| `test_unknown_key`、`test_wrong_version`、`test_missing_key` | 文に `portt`、`version`、`service` がそれぞれ入る |
| `test_settings_outside_the_folder` | `settings = "../x.conf"` と、外を指すシンボリックリンクの両方がエラー |
| `test_service_looks_like_an_option` | `service = "--privileged"` がエラー |
| `test_signals_match` | `input_bytes` 3・`output_bytes` 2 の見本と、同じ値の `hello` で `None` |
| `test_signals_mismatch` | `hello` の `input_bytes` が4なら、文に `3` と `4` が入る |
| `test_broken_signals` | JSONでないファイルで `EquipmentError` |

- [x] **Step 2: 失敗を確かめる**

Run: `python3 -m venv .venv && .venv/bin/pip install -e 'webtool[dev]' && .venv/bin/pytest webtool`
Expected: `softplc_tool.equipment` がなく FAIL

- [x] **Step 3: 実装する**

`tomllib` を使う。`[dev]` は `pytest`、`pytest-asyncio`、`playwright==1.66.1`、`ruff==0.17.8`（どちらもVCリポジトリと同じ版）。`ruff` の規則と上限は VCリポジトリの `ruff.toml` と同じにする。`pytest` の印（marker）を2つ登録する: `plc`（ビルドした `softplc` が要る。フォルダは環境変数 `SOFTPLC_BUILD_DIR`。ないときは飛ばさず失敗にする）と `docker`。既定は `-m "not plc and not docker"`。

- [x] **Step 4: CI に `webtool` のジョブを足す**

`ubuntu-latest` と `macos-latest` の両方で、Python 3.12 を入れ、`pip install -e 'webtool[dev]'`、`ruff check webtool`、`playwright install chromium`（Ubuntuだけ `--with-deps`）、`pytest webtool` を動かす。

- [x] **Step 5: 片付け**

`tests/test_proc.c` の `start_process()` にある `if (o->in_fd > 0) dup2(o->in_fd, STDIN_FILENO);` を消し、戻り値を調べている前の行を残す。
Run: `cmake -S . -B build -DSOFTPLC_WITH_OPENER=OFF -DSOFTPLC_WERROR=ON && cmake --build build -j && ctest --test-dir build -R 'softplc_watch|trace_runtime' --output-on-failure`
Expected: PASS

- [x] **Step 6: 試験を通し、コミットする**

Run: `.venv/bin/ruff check webtool && .venv/bin/pytest webtool`
Expected: PASS

```bash
git add webtool .github .gitignore tests/test_proc.c
git commit -m "Read what a tool needs to know about a machine"
```

**計画からの変更**

- `webtool/tests/conftest.py` を足した。`plc` の印の「ビルドのフォルダがないときは飛ばさず失敗にする」は、印の登録だけではできないため。

---

### Task 2: softplc-watch を動かし続ける

**Files:**
- Create: `webtool/softplc_tool/docker.py`、`watcher.py`、`webtool/tests/fake_docker.py`、`webtool/tests/conftest.py`、`webtool/tests/test_docker.py`、`webtool/tests/test_watcher.py`

**Interfaces:**
- Consumes: `Equipment`
- Produces:

```python
class DockerError(Exception): ...                     # str() は Docker の出した文
class Compose:
    def __init__(self, directory: Path, service: str) -> None
    async def container_state(self) -> str | None     # "running" など。コンテナがなければ None
    async def open_watch(self) -> asyncio.subprocess.Process

@dataclass(frozen=True)
class Connection:
    kind: str; message: str; command: str | None = None; detail: str | None = None

class Watcher:
    def __init__(self, compose: Compose, on_line: Callable[[dict], None],
                 on_connection: Callable[[Connection], None]) -> None
    async def run(self) -> None                       # 取り消されるまで続ける
```

呼び出しは `docker compose exec -T <service> softplc-watch --until-stdin-closes` と `docker compose ps -a --format json <service>` の2つ。どちらも `cwd` は `compose_dir`、環境変数はそのまま渡す（`.env` の `COMPOSE_FILE` が効くように）。`ps` の時間切れは10秒。

つながりの状態。左の3列は、本物の Docker（29.10.2、Compose 5.8.1）で確かめた動きである:

| `exec` の終わり方 | `ps` の結果 | そのほか | `kind` | 画面の文 | コマンド |
|---|---|---|---|---|---|
| 続いている | — | 最後の行が `hello`、`events`、`stop`、`state` | `live` | （なし） | — |
| 続いている | — | `stalled` | `stalled` | PLCのスキャンが止まっています | — |
| 続いている | — | `waiting` が3秒続く | `no_trace` | PLCの記録が見つかりません。起動の途中か、設定に trace = on がありません | — |
| 終了コード127 | `running` | — | `no_watch` | PLCの版が古く、記録を読む道具が入っていません。イメージを作り直してください | `docker compose up -d --build` |
| 終了コード5 | `running` | `error` の `incompatible` | `incompatible` | ツールとPLCの版が合いません。イメージを作り直してください | `docker compose up -d --build` |
| 終了コード1 | `running` | `error` の `io` | `unreadable` | PLCの記録を読めません（`detail` に標準エラー） | — |
| 0以外 | `restarting` | 標準エラーに `is restarting` | `crash_loop` | PLCが起動できず、再起動を繰り返しています | `docker compose logs --tail 20 <service>` |
| 1（`service "…" is not running`） | 空、または `exited` など | — | `stopped` | PLCは停止しています | `docker compose up -d` |
| 137 など | `running` | — | `connecting` | PLCにつなぎ直しています | — |
| 1 | `ps` も失敗 | — | `docker_error` | Dockerを使えません（`detail` に標準エラー） | — |
| `docker` がない | — | `FileNotFoundError` | `docker_error` | docker コマンドが見つかりません | — |

- 標準入力はパイプでつなぎ、書かずに開けておく。取り消されたら閉じ、2秒待って残っていれば強制終了する。
- `asyncio` の1行の上限は既定の64 KiB では足りないので、4 MiB にする（名前を上限まで登録すると `hello` だけで41 KBあり、設定の値の分が足される）。
- `exec` が終わったら `ps` で理由を決め、1秒待ってからやり直す。
- 最後の行が `state` なのに5秒間なにも来なければ、`exec` を終わらせてやり直す。`waiting` と `stalled` のあとは、黙るのが正しいので待つ。
- JSONとして読めない行は、1回だけ警告を出して読み飛ばす。

`tests/fake_docker.py` は、試験のフォルダに `docker` という名前で置き、`PATH` の先頭に入れる。フォルダの `scenario.json`（`container`、`watch`: `lines` / `missing` / `real` / `hang`、`daemon`: `up` / `down`）を呼ばれるたびに読み、上の表の終了コードと標準エラーをそのまま返す。`lines` は `lines.jsonl` を流し、`#sleep 0.1` の行で待つ。流し終えたら、標準入力が閉じるまで待つ。呼ばれた引数は `calls.jsonl` に残す。`real` は Task 7 で使う。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_exact_commands` | `calls.jsonl` の引数が、上の2つと完全に一致する |
| `test_connection_kinds` | 表の各行で `kind` と `command` が一致する（パラメータ化。`docker` がない場合を含む） |
| `test_long_line` | 100,000バイトの `hello` が1行として届く |
| `test_broken_line_is_skipped` | `{"v":1,` の行のあとの `state` が届く |
| `test_silent_watch_is_restarted` | `state` のあと黙ると、7秒以内に2回目の `exec` が呼ばれる |
| `test_waiting_is_not_restarted` | `waiting` のあと7秒黙っても、`exec` は1回のまま。`kind` は `no_trace` |
| `test_comes_back` | `stopped` から `container` を `running` に変えると、3秒以内に `live` |
| `test_ends_with_the_tool` | `run()` を取り消すと、2秒以内に偽のプロセスが終わる |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k 'docker or watcher'`。Expected: モジュールがなく FAIL
- [x] **Step 3: 実装する。** 理由を決める部分は、終了コード、標準エラー、`ps` の結果を受け取る純粋な関数 `explain_exit(code: int, stderr: str, error_reason: str | None, container: str | None) -> Connection` に分ける
- [x] **Step 4: 試験を通す** — Run: `.venv/bin/pytest webtool -k 'docker or watcher'`。Expected: PASS
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Keep softplc-watch running and say why when it is not"
```

**計画からの変更:**

- 黙ったときのやり直しを広げた。1行も書かない `exec` は10秒で終わらせる。5秒の無音は、最後の行が `state` のときだけでなく、`waiting` と `stalled` 以外のすべてで適用する（`hello` や `events` のあとに黙るのも、`state` と同じく異常なため）。
- 表にない終わり方（終了コード0を含む）は `connecting` とし、標準エラーを `detail` に入れる。
- `docker` は自分のプロセスグループで動かし、強制終了はグループごと行う（`docker` が子として動かす compose のプラグインを残さないため）。
- `explain_exit` は引数にサービス名がないので、コマンドに `<service>` と書いて返し、`Watcher` が置き換える。
- `"v"` が 1 でない行が来たら、`live` にせず `incompatible`（表と同じ文とコマンド）にする。その `exec` が終わるまで `live` や `stalled` に戻さない。行は `on_line` に渡す。
- `ps -a` の結果はすべてのコンテナを見る。`docker compose run` が残した一時コンテナ（`Labels` の `com.docker.compose.oneoff=True`）は除き、`running`、次に `restarting` を優先する。
- `ps` が失敗したときの `detail` は `ps` のエラーとし、`exec` の標準エラーがあれば後ろに足す。
- `exec` が終わった（無音で打ち切る場合を含む）とき、直前が `live` か `stalled` なら、終了処理と `ps` を待たずに `connecting` を知らせ、理由がわかったら置き換える。
- `waiting` と `stalled` のあとの無音は、60秒までにした（決まり「黙るのが正しいので待つ」の変更）。つながりが切れたことに気づけないと、ツールを起動し直すまで戻らないため。60秒たったら `exec` をやり直す。出ている文は、次の `exec` が別のことを言うまで変えない。このため、`stalled` のあとは `state` の行が来るまで `live` にしない（やり直すと `hello` や停止の行が先に来るため）。
- 本物の Docker 29.10.2 では、終了コード127の文は標準エラーではなく標準出力に出る。偽の `docker` も合わせた（判定は終了コードだけなので変わらない）。

---

### Task 3: 時間軸の復元と、停止の履歴

**Files:**
- Create: `webtool/softplc_tool/timeline.py`、`session.py`、`webtool/tests/test_timeline.py`、`webtool/tests/test_session.py`

**Interfaces:**
- Consumes: `softplc-watch` の行（`src/trace/json_out.h` の冒頭の説明が約束）
- Produces:

```python
class Timeline:
    def __init__(self, hello: dict, max_events: int = 100_000) -> None
    def add_events(self, items: list[list], lost: int) -> None
    def add_state(self, state: dict) -> None
    def window(self, from_us: int, to_us: int) -> list[dict]     # 下の「区間」。時刻は PLC の mono_us

class Session:
    revision: int                       # 停止の履歴が変わるたびに増える
    hello: dict | None; state: dict | None; connection: Connection
    state_received: float | None        # time.monotonic()
    def feed(self, line: dict) -> None
    def set_connection(self, c: Connection) -> None
    def stops(self) -> list[dict]       # 新しい順: {"key","wall_us","step","causes","boot","current"}
    def clip(self, key: str, before_us: int, after_us: int) -> dict | None
    def recent(self, before_us: int) -> dict | None
```

`clip` の形。Task 6 の画面が使う:

```json
{"v":1,"key":"18f5f7380379207d-4","hello":{"boot":"…","cycle_us":10000,"input_bytes":3,"output_bytes":2,"steps":[],"conds":[],"causes":[]},
 "stop":{"…":"stop の行"},
 "segments":[{"from_scan":100,"to_scan":600,"from_us":1,"to_us":2,
   "base":{"i":[0,null,0],"q":[0,0],"step":3,"state":2},
   "events":[[4465,120,1,"I",1,1,5,7]]}]}
```

復元の決まり。この方式は試作で確かめた:

1. 番地ごとの値は、`scan` が n 以下の最後のイベントの `after`。行の届いた順は使わない。同じスキャンの中は通し番号の順にする。
2. 区間の始めの値（`base`）は、通し番号1から始まるなら全部0、工程0、状態0。途中から始まるなら、その番地の次のイベントの `before`。その後に変化がなければ、その区間に入る最初の `state` か `stop` の行の値。どれもなければ `null`。
3. `lost` が0でない行が来たら、そこで区間を切る。前の区間は、最後に受け取ったイベントの**1つ前のスキャン**まで（そのスキャンは途中で切れているかもしれない）。次の区間は、最初のイベントのスキャンから。間は区間に入れず、画面で「記録なし」になる。
4. 種類が `I`、`Q`、`step`、`state` 以外のイベントは捨てる。`state` のイベントの値は数字（0 なし、1 接続待ち、2 運転中、3 停止）で、`state` の行の `diag.state` は文字なので、取り違えない。
5. `max_events` を超えたら古いものから捨て、`base` に反映し、`from_scan` を進める。

`Session` の決まり:

- `hello` の `boot` が変わったら、新しい Timeline を始める。前のPLCの停止は、範囲を固定した clip にして残す。同じ `boot` の `hello` がもう一度来たら（つなぎ直し）、Timeline と停止を作り直さず、通し番号が既にあるイベントと停止を捨てる。
- 停止の `key` は `<boot>-<serial>`。履歴は新しい200件まで。
- 停止した瞬間の値と条件は `stop` の行からだけ取る。
- 前のPLCの clip は、停止の10秒前から5秒後まで。今のPLCなら、`before_us` と `after_us` で、記録が残る範囲まで広げられる。
- `hello` の `settings` と `devices` は clip に入れない。
- 知らない `type` と、`v` が1でない行は捨て、1回だけログに出す。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_value_at_scan` | `[1,5,…,"I",0,1,0,1]`、`[2,9,…,"I",0,1,1,3]` で、スキャン4、5、8、9 の値が 0、1、1、3 |
| `test_state_line_newer_than_events` | スキャン20の `state` のあとにスキャン15のイベントが来ても、15と20の値が正しい |
| `test_first_event_is_not_one` | 通し番号500から始まる記録で、`before` が7の番地は始めが7、変化のない番地は次の `state` の値、`state` もなければ `null` |
| `test_gap` | `lost` 100 のとき区間が2つ。間のスキャンはどちらの区間にも入らない |
| `test_scan_cut_by_a_gap` | 取りこぼしの直前のイベントがスキャン50なら、前の区間は49まで |
| `test_unknown_kind_and_type` | 種類 `32` のイベントと `{"v":1,"type":"vars"}` の行があっても、`I` の値と履歴が変わらない |
| `test_old_events_are_folded` | `max_events=3` で5件入れると、残りの範囲の値が全件のときと同じ |
| `test_reconnect_does_not_duplicate` | 同じ `boot` の行をもう一度流しても、履歴とイベントの数が同じ |
| `test_restart_starts_a_new_run` | `boot` が変わると、前の停止は残り、新しいPLCのイベントが混ざらない |
| `test_clip_has_no_settings` | clip のJSONに `settings` と `SOFTPLC_` がない |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k 'timeline or session'`。Expected: モジュールがなく FAIL
- [x] **Step 3: 実装する**
- [x] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Rebuild any recorded scan from the changes"
```

**計画からの変更:**

- 記録の切れ目は、行の `lost` ではなく、イベントの通し番号の飛びで見つける。つなぎ直したあとの `lost` は、ツールがすでに持っているイベントも数えるため。続けて読んでいる間は、どちらでも同じになる。
- `state` か `stop` の行が、まだ届いていない変化を示しているとき（値がイベントから復元したものと合わないとき）は、そのイベントが届くまで、区間をその行のスキャンまで延ばさない。延ばすと、古い値を正しい値のように見せるため。
- 取りこぼしの前の区間は、「最後に受け取ったイベントの1つ前のスキャン」と「取りこぼしがないと確かめられた最後のスキャン」の、遅いほうまでにした（決まり3の変更）。停止したままPCがスリープしたときも、停止のスキャンとその後を見られるようにするため。`softplc-watch` は1回の読み取りで、停止、イベント（なくなるまで）、`state` の順に読む。このため、`stop` の行は同じ回の `state` の行で、`state` の行は次の回の `state` の行で、そこまでのイベントがそろったと言える。取りこぼしの直前の `state` の行だけでは、値が合っていても、確かめたことにしない。
- PLCが入れ替わって前の記録を固定するときも、同じ決まりで終わりを決める。届いていないイベントがあると、固定した clip に誤った値が残り続けるため。今つながっているPLCの記録は、これまでどおり最後の `state` まで出す。`stalled` の行は、`state` の代わりに同じ順番で書かれるので、`state` の行と同じく、そろったことの確かめに使う（`waiting` は使わない）。
- 読めないイベントのあとは、次の正しいイベントが届くまで、`state` の行で区間を延ばさず、わからない値も埋めない。
- 停止した工程の番号が0のときは「工程なし」と出す。
- 使えない `hello` が来たら、前のPLCの記録をそこで固定し、次の正しい `hello` まで行を捨てる。どのPLCの行かわからず、混ざるおそれがあるため。
- clip に、省略できる `"clock": [[mono_us, wall_us], …]`（時刻の順）を足した。PCのスリープや時計合わせで、時刻と `mono_us` の差が1秒より大きく動いたときだけ付く。動く前の最後の行と、動いたあとの最初の行を残す（`clock.py`。1,000点まで）。となり合う2点の差が1秒より大きければ、その間の時刻はわからない。1秒以下ならゆっくりしたずれとして、間をならす。最初の点より前の時刻はわからない。
- `hello` の `start_mono_us` と `start_wall_us` も、最初の点として使う。ツールを開く前のスリープに気づくため。このため、スリープのあとにツールを開くと、最初に届いた行より前は「時刻は不明」になる。
- `Session.standing` を足した。PLCが今止まっている停止の `key`。続けて読んでいるPLCの最も新しい停止で、そのあとに `state` の行かイベントが「停止」以外を示していなければ、それになる。`state` が停止でも、その停止の行がまだ来ていなければ `None`。`state` の行が1つもないときも `None`。
- `state` の行の `wall_us` も検査する。
- 試験の材料（`test_session.py`）の時刻を、`mono_us` と同じ速さで進むように直した。それまでは、1スキャンで1マイクロ秒しか進まず、時計が動き続けているのと同じだった。
- `webtool/tests/data/watch.jsonl`（本物の `softplc-watch` の出力）を試験の材料に足した。

---

### Task 4: サーバー

**Files:**
- Create: `webtool/softplc_tool/server.py`、`__main__.py`、`webtool/softplc_tool/static/index.html`（この Task では題名だけ）、`webtool/tests/test_server.py`

**Interfaces:**
- Consumes: `Equipment`、`SignalNames`、`mismatch`、`Watcher`、`Session`
- Produces: `python3 -m softplc_tool [--port N] <設備フォルダ>`、`make_app(equipment: Equipment, session: Session, port: int) -> aiohttp.web.Application`、次の口

| 口 | 返すもの |
|---|---|
| `GET /`、`GET /static/…` | 画面 |
| `GET /api/machine` | `{"id","name","boot","hello","signals":[…],"signals_problem":null}`。`hello` がまだなければ `null` |
| `GET /api/stops` | `{"revision","items"}` |
| `GET /api/clips/{key}?before_ms=10000&after_ms=5000` | clip。なければ404。`key` は `[0-9a-f]{16}-[0-9]{1,20}` だけ |
| `GET /api/recent?before_ms=15000` | 停止を選ばない運転記録（`"stop":null` の clip） |
| `GET /ws` | 下の行を、変わったときだけ、200ミリ秒に1回まで送る |

```json
{"type":"view","connection":{"kind":"live","message":"","command":null,"detail":null},"boot":"…","stops":12,"age_ms":80,"state":{"…":"state の行"}}
```

決まり:

- `Host` は `127.0.0.1:<port>` か `localhost:<port>` だけ。`Origin` はその2つに `http://` を付けたものだけで、ないものと `null` も断る。どちらも403。aiohttp のミドルウェアの引数の名前は `(request, handler)` にする（名前で呼ばれる）。
- すべての応答に `Content-Security-Policy: default-src 'self'; connect-src 'self' ws://127.0.0.1:<port> ws://localhost:<port>; frame-ancestors 'none'`、`X-Content-Type-Options: nosniff`、`Cache-Control: no-store` を付ける。
- `before_ms` と `after_ms` は 0〜3,600,000 の整数。ほかは400。
- 送る先が詰まったWebSocketは、2秒で切る。ほかの画面を待たせない。
- 起動すると `http://127.0.0.1:8100/` を標準出力に出す。ポートが使われていれば、`--port` を勧める文を出して終了コード1。設備フォルダの誤りは、文を出して終了コード2。Ctrl+C で、2秒以内に `softplc-watch` を残さず終わる。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_listens_on_loopback_only` | 開いたソケットのアドレスが `127.0.0.1` だけ。`--host` は終了コード2 |
| `test_host` | `Host: evil.example:8100` は `/`、`/api/machine`、`/ws` のどれも403 |
| `test_ws_origin` | `Origin` が `http://evil.example`、`null`、なし、のどれも403。正しいものはつながる |
| `test_every_changing_route_checks_origin` | 登録された口のうち GET と HEAD 以外のすべてに、`Origin` なしで送ると403（口を足しても守られるように、一覧から回す） |
| `test_view_rate` | 10ミリ秒ごとに `state` を1秒流しても、届く数が7以下で、最後に届いたものが最新 |
| `test_two_pages` | 片方が読まずに詰まっても、もう片方が1秒以内に最新を受け取る |
| `test_clip_arguments` | `before_ms=-1`、`abc`、`3600001` は400。`key` に `../x` は404 |
| `test_signals_problem` | 大きさの違う信号名ファイルでは `signals` が空で、`signals_problem` に理由 |
| `test_static_stays_inside` | `/static/../server.py` と `/static/%2e%2e/server.py` は404 |
| `test_port_in_use`、`test_ctrl_c` | 上の終了コードと、偽の `softplc-watch` が残らないこと |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k server`。Expected: FAIL
- [x] **Step 3: 実装する**
- [x] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Serve the session to a browser on this computer"
```

計画からの変更（Task 4）:

- `softplc-watch` を動かし続ける処理が例外で終わったら、古い値を出し続けないように、記録を残して終了コード1で終わる。`SIGTERM` でも `Ctrl+C` と同じく終わる。
- 信号名ファイルは `GET /api/machine` のたびに読み直す。作り直したあと、ツールを起動し直さなくてよい。
- 変える口はまだないので、`test_every_changing_route_checks_origin` は試験の中で POST の口を足して確かめる。
- 読まなくなった画面は、送信の時間切れ(2秒)だけでは切れない。送信が詰まるのは、約2.9MBたまってからである。2秒ごとの ping を足し、応答がなければ約3秒で切る。送信の時間切れも残す。
- `GET /api/machine` の `signals` は、PLCと大きさが違っても空にしない。信号名ファイルの大きさを `signals_sizes`（`{"input_bytes","output_bytes"}`。読めなければ `null`）で送り、画面が、今の値なら今のPLCと、記録ならその記録と比べて、違えば名前を使わない。PLCが動いていないときや、別のPLCが動いているときも、記録の信号名を出すため。`signals_problem` は、これまでどおり今のPLCと合わない理由。
- `/ws` に `"standing"`（今の停止の `key` か `null`）を足した。
- 画面のアイコン `static/icon.svg` を足した。
- `SIGHUP`(端末の窓を閉じた)でも `Ctrl+C` と同じく終わる。
- `--port` は 1024〜65535 にする。80 などでは、ブラウザが `Host` と `Origin` のポートを省くので、すべて403になる。

---

### Task 5: 画面の枠とモニタ

**Files:**
- Create: `webtool/softplc_tool/static/` の `app.css`、`js/app.js`、`js/model.js`、`js/views/monitor.js`、`js/panels/watchlist.js`、`js/panels/history.js`、`js/panels/statusbar.js`、`webtool/tests/test_page_monitor.py`、`webtool/tests/scenarios.py`（試験用の行を作る関数）
- Modify: `webtool/softplc_tool/static/index.html`

**Interfaces:**
- Consumes: Task 4 の口
- Produces（`model.js`）: `parseAddress(text) → {area, byte, bit}`（`%IX1.3` と `%QB0`。`%IB` と `%QB` は `bit` が `null`。大文字と小文字を問わない。読めなければ `null`）、`readValue(bytes, address)`、`trust(state, hello) → {ok, reason, online, total}`、`matchConditions(stop, state) → [{id, group, required, atStop, now}]`。中央の画面は `{mount(root, store), update(store), unmount()}` を持つ物で、`app.js` の `VIEWS = {monitor, replay}` に入れる。ツリーの項目は `{label, view, disabled}` の配列から作る（段階2と4は、この2か所への追加で済む）

見本の配置に合わせる。題名、メニュー、ツールバー、左216px、右300px、中央の下150px、一番下の帯。この計画で出すのは、働くものだけ:

- メニュー: 出さない（働く項目がまだない）。モード: モニタ、リプレイ。
- ツリー: 設備の表示名、停止診断、運転記録／リプレイ、信号名（読めた数、または使えない理由）、「ST（段階2で追加）」「ラダー（段階4で追加）」は選べない項目。

表示の決まり:

| 所 | 決まり |
|---|---|
| 停止中の題 | 「工程「〈名前〉」で止まりました」。その下に時刻（ミリ秒まで）と、すべての原因の説明。2つ以上なら「同時に起きた原因（順番はわかりません）」と書く。どの番号が時間切れかはツールにはわからないので、見本の「3.2秒以内に終わらず」は、`limit_us` が0より大きく `in_step_us` がそれ以上のとき、2行目に「制限 3.2秒、経過 3.2秒」と出す |
| 停止中の表 | 条件ごとに「必要」「止まった瞬間」「今」。止まった瞬間は `stop` の行、今は `state` の行。`(id, group)` で対応させる。止まった瞬間に成立していなかった条件を上に出し、色と「未成立」の文字を付ける |
| 「今」がない条件 | 「不明」。前に受け取った値を残さない |
| 組（`group` が0以外） | 「次のどれか1つ」の見出しでまとめる |
| 復帰のしかた | 原因ごとの `recovery`。同じ文は1回だけ |
| 過去の停止を見ているとき | 「今」の列を出さず、「過去の停止」と出す。履歴の一番上で、今も停止中のものだけを「今の停止」とする |
| 運転中 | 工程、経過時間、制限時間（0なら「なし」）、待っている条件（`advance`）と、続ける条件（`keep`） |
| 接続待ち | 機器表の順に、アドレスと「接続中」（1）、「未接続」（0）、「切断」（2） |
| `diag.state` が `none` | 「停止診断の情報がないプログラム」。登録モニタは使える |
| 入力の値は信用できない | 接続状態のバイト（`%I` の先頭から `hello.devices` の数）のどれかが1でないとき、または `io_fault_run × cycle_us` が100,000以上のとき。後の場合は「通信プロセスが応答していません」。登録モニタの `%I` を灰色にする |
| 登録モニタ | 信号名、番地、値（ON／OFF。バイトは16進と10進）。検索、表示する信号の選択、番地の追加と削除。選択は `localStorage` の `softplc-tool:<id>:watch` に残す。信号名がなければ、使用範囲の全バイトを番地で出し、理由を上に書く |
| 一番下 | 状態、リモートI/O 接続数／全数、スキャン周期と最大の処理時間、最終更新からの時間 |
| 1秒以上新しいスキャンが来ない | 値を灰色にし、「更新が止まっています」と最終更新の時刻。ブラウザが自分の時計で判定する（ツールが止まっても出るように）。WebSocketは1秒ごとにつなぎ直す |
| `live` 以外 | 中央の上に、Task 2 の表の文、コマンド（写すボタン付き）、`detail` |

名前や値は `textContent` で入れる。`innerHTML` を使わない。操作はすべてキーボードでもできるようにし、ボタンと入力に名前を付ける。

- [x] **Step 1: 失敗する試験を書く** — 偽の Docker でツールを起動し、Chromium で開く。環境変数 `SOFTPLC_TOOL_CHROMIUM` があれば、その実行ファイルを使う

| 試験 | 確かめること |
|---|---|
| `test_stopped` | 題「工程「確認待ち」で止まりました」、原因、時刻、「制限 0.3秒、経過 0.3秒」、条件の行 `確認 / ON / OFF / OFF`、復帰のしかた |
| `test_two_causes` | 2つの原因が両方出て、「同時に起きた原因」がある |
| `test_now_changes_but_stop_does_not` | 止まったあとの `state` で `ON` になると、「今」だけが `ON` になる |
| `test_conditions_missing_now` | `state` の条件が接続の1件だけになると、ほかの条件の「今」が「不明」 |
| `test_same_condition_in_two_groups` | 番号9が組1と組2にあり、組ごとに2行出て、値が入れ替わらない |
| `test_running`、`test_wait_link`、`test_no_diagnostics` | 上の表の文。接続待ちでは、`192.0.2.11` だけが「未接続」 |
| `test_frozen_health_byte` | 接続状態のバイトが1のまま `io_fault_run` 150、周期10,000で、「通信プロセスが応答していません」と「入力の値は信用できない」 |
| `test_watchlist` | 検索で1件に絞れる。`%qx1.0` を足すと出て、開き直しても残る。`%IX99.0`（範囲外）は足せず理由が出る |
| `test_signals_do_not_fit` | 信号名が1つも出ず、`%IB0` が出て、理由が出る |
| `test_stale` | `state` が止まると2秒以内に「更新が止まっています」と時刻が出て、値の欄が灰色の印（`data-stale`）になる |
| `test_connection_messages` | Task 2 の表の `live` 以外の各 `kind` で、文とコマンドが出る |
| `test_page_reconnects` | ツールを同じポートで起動し直すと、5秒以内に値が動き出す |
| `test_unknown_lines` | 知らない種類の行とイベントを混ぜても、`test_running` と同じ表示になる |
| `test_names_are_text` | 工程名 `<img src=x onerror=alert(1)>` が文字のまま出て、`img` 要素が0。60文字の名前で横にあふれない |
| `test_no_outside_requests` | 記録した要求の行き先が、すべて `127.0.0.1` |
| `test_layout_1024` | 1024×768 で、`document.documentElement.scrollWidth` が1024以下。一番下の帯が見えている |
| `test_keyboard` | Tab と Enter だけで、停止の履歴の2件目を開ける |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k page_monitor`。Expected: FAIL
- [x] **Step 3: 実装する**
- [x] **Step 4: 試験を通し、画面の画像を見る** — Run: 同じ。Expected: PASS。停止中、運転中、更新が止まった画面を1440×900 で撮り、見本と並べて配置を比べる
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Show why the PLC stopped and what it is waiting for"
```

計画からの変更（Task 5）:

- `js/dom.js` を足した。文字を `textContent` だけで入れる処理と、変わったところだけを書き換える処理を、画面と部品で共用するため。
- `matchConditions(stop, state, conds)` に、条件の定義（`hello.conds`）を渡す引数を足した。`stop` と `state` の行には、条件の名前と「必要」の値がないため。返す値には `name` と `kind` も入れ、`atStop` と `now` は `{value, ok}`（今がなければ `null`）にした。
- `trust` の返す値に `answering` を足した。通信プロセスが応答していないときは、接続状態のバイトが固まっているので、一番下に接続数を出さず「応答なし」と出す。
- 組のうち1つでも成立していれば、その組のほかの条件には「未成立」の文字だけを付け、赤くせず、下に置く。止まった原因ではないため。組の見出しは「次のどれか1つ」のあとに「（成立）」か「（未成立）」を付ける。
- 入力の値が信用できない間は、条件の「今」もすべて灰色にする（値の文字は残す）。どの条件が入力から決まるかは、プログラムにしかわからないため。
- 今の停止の行を履歴で選んでも、「過去の停止」には移らず、今の表示のままにする。「今の値に戻る」も出さない。
- 画面の一部の処理が失敗しても、ほかの部分は描き続ける。失敗した部分に残った値は灰色にする。「更新が止まっています」は最初に描く。
- 今の停止は、`/ws` の `standing` だけで決める。`state` が停止で `standing` がまだないときは、`state` の行の工程、原因、条件の「今」だけを出し、「止まった瞬間の記録はまだありません」と書く。この条件は赤くしない。止まった原因とは限らないため。
- 更新が止まっているときは、「今の停止」「今の状態」ではなく「最後に届いた状態」と出す。
- リプレイのモードとツリーの項目は、まだ働かないので出さない。Task 6 で足す。それまで、停止の履歴を選ぶとモニタに「過去の停止」として出し、「今の値に戻る」で戻る。
- 接続の文、「更新が止まっています」、「入力の値は信用できない」は、どの画面でも出るように、中央の画面の外（`statusbar.js`）で出す。
- 試験の偽の `docker` に `#follow`（あとから足した行も流す）を、`conftest.py` にツールと Chromium を起動する部品を足した。

---

### Task 6: リプレイ

**Files:**
- Create: `webtool/softplc_tool/static/js/views/replay.js`、`webtool/tests/test_page_replay.py`
- Modify: `js/app.js`、`js/model.js`、`js/panels/watchlist.js`、`js/panels/history.js`、`app.css`

**Interfaces:**
- Consumes: `/api/clips/{key}`、`/api/recent`、`matchConditions`、`readValue`
- Produces（`model.js`）: `imageAt(clip, scan) → {i, q, step, state} | null`（区間の外は `null`、わからないバイトも `null`）、`timeOfScan(clip, scan) → {us, exact}`

決まり:

- つまみの位置は時刻でなくスキャン番号で持つ。「止まった瞬間へ」「◀ 1スキャン」「1スキャン ▶」「◀ 前の変化」「次の変化 ▶」。区間の間（記録なし）は飛び越えず、止まって「記録なし」と出す。
- `softplc-watch` は、変化のないスキャンの時刻を出さない。前後の時刻のわかるスキャンから割り振り、`exact` が偽なら時刻に「約」を付ける。イベント、`state`、`stop` のスキャンは正確である。
- 初めの範囲は停止の10秒前から5秒後まで。「範囲を広げる」で前を30秒、5分、1時間に広げる。残っている範囲までで止め、始まりに「ここより前の記録はありません」と出す。
- 帯は、工程1本と、登録モニタで選んでいる信号。値がない所は「記録なし」の斜線にし、OFF（帯なし）と見分けられるようにする。停止の時点に縦線。
- 中央は左右に分けられる作りにする（`.split > .pane-left, .pane-right`）。段階1では左だけを使い、右の要素は置かない。
- 左には、その時点の工程、工程に入ってからの時間、制限時間を出す。条件の値は止まったスキャンだけに出す。ほかの時点では「条件の値は、止まった瞬間だけ記録されています」と出す（記録にあるのは停止時の条件だけで、推測で埋めない）。
- 画面の上に「リプレイ中」と時点（「停止の 1.23秒前」と時刻）を常に出し、登録モニタの見出しも「登録モニタ（リプレイ中 …）」にして色を変える。「今の値に戻る」でモニタに戻る。リプレイ中に届いた今の値で、登録モニタを書き換えない。新しい停止が起きたら、画面は動かさず、上に「新しい停止があります」と出す。
- 帯は `requestAnimationFrame` の中で描き、1画面に要素を作りすぎない: 1つの信号につき、画面の1px に満たない変化はまとめて1本にする。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_open_from_history` | 履歴を選ぶと、つまみが停止のスキャンにあり、登録モニタの値が `stop` の行と一致する |
| `test_step_by_scan` | 停止の1スキャン前で、停止と同じスキャンに変わった信号が元の値になる |
| `test_next_change` | 「前の変化」で、スキャン番号が直前のイベントのスキャンと一致する |
| `test_gap_is_no_record` | `lost` のある記録で、間の値が「記録なし」。`OFF` と出ない |
| `test_estimated_time` | 変化のないスキャンでは「約」が付き、変化のあるスキャンでは付かない |
| `test_replay_is_not_live` | リプレイ中に `state` が変わっても、登録モニタの値が変わらず、「リプレイ中」が見えている |
| `test_conditions_only_at_the_stop` | 停止のスキャンで条件が出て、1つ前では説明の文になる |
| `test_old_run` | PLCが入れ替わったあとも、前の停止を開け、前の工程名で出る |
| `test_many_events` | 100,000件の記録を開くのに3秒以内、「次の変化」1回が100ミリ秒以内 |
| `test_keyboard_slider` | 左右の矢印キーで1スキャンずつ動く |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k page_replay`。Expected: FAIL
- [x] **Step 3: 実装する**
- [x] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Look back at the scans around a stop"
```

計画からの変更（Task 6）:

- `js/recording.js` を足した。記録の読み込み、範囲を広げる処理、見ている時点を、画面（`replay.js`）と登録モニタが同じものを使うため。`app.js` の `store.recording` に置く。
- `imageAt` は、記録の区間だけを見る。停止のスキャンの値は `imageOfStop(stop)` で停止の行から出す。停止のスキャンの記録が失われていても、止まった瞬間の値を出せるようにするため。その場合は「停止の記録のもの」と断る。
- 履歴の行は、今の停止も含めて、リプレイを開く。そのあと「モニタ」を押すと、同じ停止を「過去の停止」として出す。それが今の停止なら、今の表示になり、PLCが動き出せばそれに付いていく。「リプレイ」を押すと、選んだ停止の、見ていた時点に戻る。「今の値に戻る」で選択を消す。
- 停止を選んでいないときの「リプレイ」は、直近15秒を出す（`/api/recent`）。離れた時間は「最新の記録の ○秒前」と書く。
- 「範囲を広げる」は、広げても始まりが変わらなければ、変わるまで次の範囲を聞く。記録の抜けた所に範囲の端があると、その前に記録が残っていても始まりが変わらないため。1時間まで聞いて変わらなければ「ここより前の記録はありません」と出す。
- 停止の直後に開いたときは、停止の5秒後までの記録がそろうまで、1秒ごとに読み直す。見ている時点は動かさない。答えが8回続けて増えなければやめる（失敗は数えない）。それまで、まだ来ていない所は「記録なし」でなく「読込中」と出す。
- 工程の帯には状態も出す（「停止中（工程名）」「接続待ち」）。止まったあとも工程が続いているように見えるのを避けるため。番地だけの信号は、バイトの値を帯の中に文字で出す。
- 1pxに満たない変化をまとめた所は、薄い色にし、帯の下に説明を置く。1スキャンのOFFが、続いたONに見えるのを避けるため。
- つまみは帯の真上に置いた（見本では信号名の上まで伸びている）。つまみと縦線の位置をそろえるため。
- 登録モニタの信号名は、記録と信号名ファイルの入力・出力のバイト数が同じときだけ使う（はじめは今のPLCと比べていた。最後のレビューで直した）。違えば番地だけで出し、理由を書く。
- 時刻は clip の `clock` から出す（`model.js` の `timeOfDay`）。わからない所は「時刻は不明」。`clock` がなければ、停止の行の時刻から数える。「停止の ○秒前」はPLCの時計のまま。
- リプレイ中は、「入力の値は信用できない」を「今の入力の値は信用できない」と書く。見ている記録のことと取り違えないようにするため。
- 工程に入った時点が記録の外にあるときは、「約○秒以上」と出す。
- 止まっている間の「工程に入ってから」は、止まった時点までの時間にし、見出しに「（止まった時点）」と付ける。同じ工程のまま動き出したあとは「不明」と出す。時間をいつから数え直したかが、記録からはわからないため。
- 試験の材料（`scenarios.py`）に、変化が失われたことを表す `lose` を足した。Task 5 の試験は、履歴を選ぶとリプレイが開くことに合わせ、「モニタ」を押す手順を足した。

---

### Task S: 停止の記録をファイルに残す

2026-12-30 にユーザーが了承した。中身は設計書の 8.3。ほかの Task はこれを使わない。Task 6 のあと、Task 7 の前に行う。

**Files:**
- Create: `webtool/softplc_tool/archive.py`、`webtool/tests/test_archive.py`
- Modify: `webtool/softplc_tool/session.py`、`server.py`、`__main__.py`、`static/js/panels/history.js`、`webtool/tests/test_page_monitor.py`

**Interfaces:**
- Consumes: Task 3 の clip（この形のままファイルに書く）、`Equipment.id`
- Produces:

```python
class Archive:
    def __init__(self, folder: Path, max_files: int = 200, max_events: int = 5000) -> None
    def save(self, clip: dict) -> None       # <key>.json。同じ key は置き換える
    def load(self) -> tuple[list[dict], int] # 読めた clip（新しい順）と、壊れていた数
    def delete(self, key: str) -> None
    def delete_all(self) -> int
```

`POST /api/stops/{key}/delete` と `POST /api/stops/delete-all`。`GET /api/stops` の各項目に `"saved": bool`、全体に `"archive": {"folder","problem","damaged"}` を足す。

決まり:

- 場所は `~/.softplc-tool/<Equipment.id>/stops/`。環境変数 `SOFTPLC_TOOL_HOME` で `~/.softplc-tool` を替えられる（試験のため）。フォルダは0700、ファイルは0600。一時ファイルに書いてから置き換える。
- 停止を受け取ったらすぐ保存し、停止の5秒後のスキャンが届くか、PLCが入れ替わったら、もう一度保存する。書き込みは別のスレッドで行い、読み取りと画面を待たせない。
- 200件を超えたら、停止の時刻が古いものから消す。変化が5,000件を超える clip は、停止に近いものを残し、`segments` の始めの値を合わせる。
- `key` は `[0-9a-f]{16}-[0-9]{1,20}` だけを受け付け、ファイル名に使う前に調べる。`delete_all` が消すのは、この形の名前の `.json` だけ。
- 同じ停止がPLCからもう一度届いても、履歴では1件にする。画面で消した停止は、ツールを閉じるまで保存し直さない。
- 保存できなければ、履歴の上に理由を出し、監視は続ける。次の停止でまた試す。

- [x] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_saved_at_once_and_again` | 停止の直後にファイルがあり、5秒後の `state` のあとは `to_us` が停止の5秒後まで延びている |
| `test_history_survives_the_tool` | 作り直した `Archive` と `Session` で、前の停止を開ける |
| `test_no_duplicates` | 保存済みの停止がPLCから届いても1件 |
| `test_limit` | 201件目で、一番古い1件だけが消える |
| `test_many_events_are_trimmed` | 6,000件の clip が5,000件になり、停止時点の値は同じ |
| `test_damaged_file` | 途中で切れたJSONと、`"v": 2` のファイルを読み飛ばし、数が2 |
| `test_disk_full` | 書き込みが `OSError` でも `state` の更新が続き、理由が出る |
| `test_delete_all_leaves_other_files` | フォルダに置いた `memo.txt` が残る |
| `test_no_settings_in_the_file` | ファイルに `SOFTPLC_` がない |
| `test_history_buttons`（画面） | 「保存済み」が出る。1件消す、すべて消す、のどちらも確認が出て、「キャンセル」では消えない |

- [x] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k 'archive or history_buttons'`。Expected: FAIL
- [x] **Step 3: 実装する**
- [x] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [x] **Step 5: コミット**

```bash
git add webtool
git commit -m "Keep the record of a stop after the PLC restarts"
```

計画からの変更（Task S）:

- `Archive` に `keys()` と `read(key)` を足した。`load()` は200件の変化をすべてメモリに広げる（1件5,000変化で約250MB）。ツールの中では1件ずつ読み、圧縮して持つ（約16MB）。読み込みは約2秒かかるが、別のスレッドで行い、終わった分から履歴に出す。
- `clips.py` を足した。記録の形の検査、変化を減らす処理、2つの記録の比較を置く。ファイルには触らない。`archive.py` が長くなりすぎるため、レビューで分けた。
- 同じ `archive.py` に `Keeper` を置いた。別のスレッドで保存、読み込み、削除を順に行う。`Session` はこれを通して使う。
- 停止の5秒後の `state` で保存したあと、次の `state` でもう一度だけ比べ、変わっていれば書き直す。最後の約0.1秒に抜けた変化がないことは、次の `state` が来て初めてわかるため。ツールを閉じるときは、5秒たっていない停止も、そこまでの分を保存する。
- 前にツールを開いていたときのファイルは、その範囲を含まない記録では置き換えない（PLCが古い変化を捨てたあとにツールを開き直した場合）。比べるのは変化を減らす前の範囲。今回ツールを開いてから保存したものは、いつも新しいほうで置き換える。
- 記録のPLCとファイルのPLCとで、入力か出力のバイト数が違えば、比べずに置き換える。
- ファイルにも `clock` を残し、読むときに検査する。ツールを開き直したあとの記録は、ファイルが知っている時刻を引き継ぐ（置き換えるときも、画面に出すときも）。開き直したツールは、停止の前後の行を聞いていないため。
- 保存する前に、読むときと同じ検査をする。読めない形なら保存せず、理由を出す。
- 10秒前から5秒後までを聞かれたら、ファイルとPLCの記録のうち、長いほうを返す。
- `GET /api/stops` に、頼まれた項目のほか、項目ごとの `"deleted"`、全体の `"deleted"`（消した停止の番号）、`archive.loading` を足した。`/ws` に `"saved"`（保存の状態が変わると進む番号）を足した。`"stops"` の番号と分けたのは、保存が終わるたびに、今の停止の表示が読み込み中に戻るのを避けるため。
- 消しても、PLCが今まさに止まっている停止は、モニタの表示に要るので `"deleted": true` を付けて送り、画面が履歴から外す。消した停止をリプレイや「過去の停止」で開いていたら、今の表示に戻る。別のウィンドウで消したときも同じ。
- 消せなかった停止は、ファイルが残っているので、理由を出して履歴に戻す。
- 履歴の順は、つながっているPLCの停止を先にし、ほかは時刻の新しい順にした。PLCの時計が戻っていても、今の停止が先頭に来るようにするため。
- `timeline.py` の `_time_of` を `time_of` に変えた（変化を減らすときに同じ計算を使うため）。
- Task 6 の残りを直した。記録の抜けた所のあと、最後まで OFF の信号で、抜けた所が「読込中」と出ていた。

---

### Task 7: 本物のPLCでの確認、文書、PR

**Files:**
- Create: `webtool/tests/test_real_plc.py`（印 `plc`）、`webtool/tests/test_real_docker.py`（印 `docker`）、`webtool/tests/toggle_program/toggle.c`、`webtool/README.md`、`docs/adr/0012-the-tool-only-looks.md`
- Modify: `webtool/tests/fake_docker.py`（`real`）、`tests/CMakeLists.txt`（`softplc_toggle_fixture`。`softplc_watch_fixture` と同じ作り）、`README.md`、`docs/adr/README.md`、`docs/architecture.md`、`.github/workflows/ci.yml`

`toggle.c` は、43スキャンごとに `%QB0` を1増やすだけのプログラム（周期10ミリ秒なら430ミリ秒ごとで、ツールの200ミリ秒の周期とそろわない）。

- [x] **Step 1: 本物のPLCの試験を書く** — 偽の Docker の `real` が、`SOFTPLC_BUILD_DIR` の `softplc-watch` を動かす

| 試験 | 確かめること |
|---|---|
| `test_real_stop` | `softplc_watch_fixture` を相手に、画面の工程が「確認待ち」、原因が「時間切れ」。`softplc-watch --once` の `stop` の行の `i` と `q` が、リプレイの停止時点の値と一致する |
| `test_change_reaches_the_page` | `softplc_toggle_fixture` を50秒動かし、`%QB0` の変化がDOMに出るまでを100回以上測る。イベントの時刻を実時刻に直して比べ、最大が500ミリ秒以下。共有の機械で揺れるので、超えたら3回までやり直し、毎回超えたら失敗。中央値と最大値をログに出す |
| `test_replay_matches_the_plc` | 周期1ミリ秒で5秒動かし、届いたすべての `state` のスキャンで、復元した値が `state` の行と一致する |
| `test_tool_does_not_disturb_the_plc` | ツールを `SIGSTOP` で3秒固め、`SIGKILL` する間、`scan` が進み続け、`overruns` が、同時に動かした比べる相手のPLCより増えない（1-A の試験と同じく10回までやり直す） |

- [x] **Step 2: 本物の Docker の試験を書く** — `softplc/all-in-one:ci` を `role = none`、`trace = on` で動かす一時的な `compose.yml` を作る。`test_live`（`live` になり値が動く）、`test_stop_and_start`（`docker compose stop` で `stopped`、`start` で5秒以内に `live`）、`test_killed_tool_leaves_nothing`（ツールを `SIGKILL` して5秒以内に、`docker compose top` に `softplc-watch` がない）、`test_crash_loop`（設定ファイルを壊して `restart` すると `crash_loop`）
- [x] **Step 3: CI に入れる** — `webtool` のジョブの Ubuntu で、Cのビルドのあと `SOFTPLC_BUILD_DIR="$PWD/build" pytest webtool -m plc`。`images` のジョブで `pytest webtool -m docker`
- [x] **Step 4: 文書を書く**
  - `webtool/README.md`: 何ができるか、起動のしかた、`plc-tool.toml` の書き方、つながらないときの表、同じPCからしか開けないこと。
  - `README.md` の「Watching a running PLC」から1段落で案内する。`docs/architecture.md` に図を1つ足す。
  - ADR 0012（今のADRと同じ見出しと英語）。決定: ツールはPLCの外、利用者のPCで動き、PLCの値を書かない。`softplc-watch` のJSONだけを約束とする。結果: Pythonが要る、PLCの再起動で記録が消える、認証がないので `127.0.0.1` だけ。
- [x] **Step 5: 全体を確かめる**

Run: `.venv/bin/ruff check webtool && .venv/bin/pytest webtool && SOFTPLC_BUILD_DIR="$PWD/build" .venv/bin/pytest webtool -m plc && ctest --test-dir build --output-on-failure && git diff origin/main --stat -- src include docker patches examples`
Expected: すべて成功し、最後の `git diff` は何も出ない

- [ ] **Step 6: コミットし、下書きPRを出す** — 番号をこの行に書く（PR #11）。Expected: CIがすべて成功。`webtool` のログに、速さの測定値が出ている

```bash
git add webtool docs README.md tests .github
git commit -m "Check the tool against a real PLC and document it"
```

計画からの変更（Task 7）:

- `softplc_toggle_fixture` は、`webtool/tests/toggle_program/toggle.c` があるときだけ作る。Dockerfile は `webtool/` を写さずに `tests/CMakeLists.txt` を使うため、無条件に書くと、イメージが作れなくなる。
- `test_replay_matches_the_plc` は、周期1ミリ秒のPLCを5,000スキャンで自分から終わらせ、最後まで届いた行をすべて比べる。値の復元には、画面の `model.js` の `imageAt` をそのまま使う。届いた行は、偽の `docker` がファイルにも写す（この試験だけ）。
- `test_real_stop` では、停止のスキャンの値を、画面に出た文字と、変化から復元した値の両方で比べる。画面は停止の行の値を出すため。
- `test_tool_does_not_disturb_the_plc` では、`overruns` のほかに、進んだスキャンの数も比べる（98%以上）。スキャンとスキャンの間で失った時間は、`overruns` に数えられないため。
- `test_live` で動くことを確かめる値は、スキャン番号と時刻にした。イメージに入っている見本のプログラムは、入力がないと値が変わらないため。
- 速さの測定値は、`pytest` の最後の「measured」に出す。成功したときもログに残すため。
- CI の `webtool` のジョブに15分、`images` のジョブに45分の時間切れを付けた。PLC本体は、試験に要る3つだけを作る。
- `webtool/README.md` は日本語で書いた。このリポジトリの利用者向けの文書は英語だが、このツールの画面とエラーの文は日本語で、読む人も同じため。`README.md`、`docs/architecture.md`、ADR は英語のままにした。

---

### Task 8: 小型設備で動かす（VCリポジトリ）

始める条件: 1-B（VCリポジトリの PR #5）と Task 7 のPRがマージ済み。VCリポジトリの `main` から新しいブランチを切る。実装の前に、VCリポジトリの `.claude/skills/quality-rules/` を読む。

**Files:**
- Modify: `parts/soft-program-app`（版を上げる）、`requirements-dev.txt`（`-e ./parts/soft-program-app/webtool`）、`scripts/check.py`（`FULL` に `[sys.executable, "-m", "pytest", "-q", "parts/soft-program-app/webtool"]`、`LINUX_ONLY` にも入れる）、`.gitignore`（`.venv/`）、`README.md`、`tests/acceptance/stack.py`、`tests/acceptance/conftest.py`
- Create: `machines/small-line/plc-tool.toml`、`tests/acceptance/tool.compose.yml`、`tests/acceptance/tool_page.cjs`、`tests/acceptance/test_tool.py`、`tests/acceptance/latency.py`

**Interfaces:**
- Consumes: `python3 -m softplc_tool --port N machines/small-line`、Task 4 の `/ws`、`stack.set_override(address, enabled, value)`、`OipSim`
- Produces: `node tests/acceptance/tool_page.cjs <URL>` が、開いている画面の停止診断を `{"title","causes":[…],"conditions":[[名前, 必要, 止まった瞬間, 今]…],"signals":{番地: 値}}` で出す。`python3 tests/acceptance/latency.py [--tool URL] [--panel URL] [--count 100]`

`machines/small-line/plc-tool.toml`:

```toml
version = 1
name = "小型設備"
compose_dir = "../.."
service = "softplc"
settings = "softplc.conf"
devices = "scanner-devices.conf"
signals = "generated/signals.json"
```

- [ ] **Step 1: 版を上げ、`plc-tool.toml` を足す** — Run: `python3 scripts/check.py --quick`。Expected: 終了コード0
- [ ] **Step 2: 試験の土台を作る**
  - 非常停止解除は、仮想リモートI/Oが1に固定していて、パネルの上書きが効かない（固定が優先する）。試験のときだけ、`modbus_map.csv` の写しから `S_ESTOP_OK` の `fixed` を空にし、`tool.compose.yml` で `eic202-line1-service` の `/etc/vrio/modbus_map.csv` に重ねる。写しの場所は環境変数 `VC_TOOL_CSV` で渡す。生成物は変えない。起動したら、パネルでアドレス4をONに上書きしておく。
  - `tool_stack` の用意（module の範囲）: 仮想リモートI/O、代役PLC、画面なしのOIP、ツール（同じ環境変数で動かす子プロセス）。1件ごとに、上書きを消し（4はONに戻す）、ドアを開けて閉め、運転中に戻るまで待つ。
- [ ] **Step 3: 停止の表示の試験を書く** — `test_tool.py`。ツールの画面を `tool_page.cjs` で読む。期待値は次の表のとおり決め打ちにする

| 起こすこと（パネルのアドレス） | 工程 | 原因 | 止まった瞬間に成立していない条件 |
|---|---|---|---|
| 搬送中に、仮想リモートI/Oを `kill` | 搬送 | リモートI/Oとの通信が切れた（これだけ） | リモートI/Oの接続 / 接続中 / 切断 |
| 搬送中に、4をOFF | 搬送 | 非常停止解除がOFFになった | 非常停止解除 / ON / OFF、ストッパ位置検出 / ON / OFF |
| 搬送中に、8をOFF | 搬送 | 安全ドアが開いた | 安全ドア閉 / ON / OFF、ストッパ位置検出 / ON / OFF |
| 搬送中に、3をON | 搬送 | シリンダ上限と下限が同時にONになった | シリンダ上限と下限の同時ON / なし / あり、ストッパ位置検出 / ON / OFF |
| 搬送の始めに、1をOFF | 搬送 | 工程が制限時間内に終わらなかった | ストッパ位置検出 / ON / OFF |
| 搬送中に、3をOFF | 下降 | 同上 | シリンダ下限 / ON / OFF |
| 保持中に、2をOFF | 上昇 | 同上 | シリンダ上限 / ON / OFF |
| 上昇中に、1をON | 排出 | 同上 | ストッパ位置が空いている時間 / 0.5秒以上 / 0.00秒 |
| 排出中に、2をOFF | 待機 | 同上 | シリンダ上限 / ON / OFF |

  1行目（`kill`）は、復帰に時間がかかるので最後に行う。どの行も、上書きした信号の、停止時点の値（リプレイの登録モニタ）が表の向きと合うこと。表にない成立していない条件が、ほかに出ないこと。1行目では、切断の間、ほかの条件の「今」が「不明」で、「入力の値は信用できない」と出ること。パネルは2点を同じスキャンに変えられないので、同時の原因の表示は Task 5 の `test_two_causes` に任せる。

- [ ] **Step 4: 速さを測る試験を足す** — `latency.py` は、使っていない入力（アドレス79）をパネルで交互に切り替え、ツールの `/ws` に `%IX10.7` の変化が届くまでを、同じPCの時計で100回測る。間隔は0.45〜0.75秒でばらつかせる。パネル、通信、PLCの分も含むので、目標より厳しい測り方である。終わったら上書きを消す。`N 回 中央値 A ms 最大 B ms` を出し、最大が500を超えたら終了コード1。受け入れ試験からも呼び、3回までやり直す。OIPが動いていないと入力が届かないので、10秒待っても届かなければ「OIPを実行してください」と出して終了コード2
- [ ] **Step 5: READMEを直す** — 「止まった理由を見る」の先頭を、画面を使う手順に変え、今のコマンドは「画面を使わずに見る」として残す。Homebrew の Python は `pip install` を直接できないので、専用の環境を作る形にする:

```bash
python3 --version    # 3.12 以上
python3 -m venv .venv
.venv/bin/pip install -e ./parts/soft-program-app/webtool
.venv/bin/python -m softplc_tool machines/small-line
```

- [ ] **Step 6: 下書きPRを出す** — 先に `/code-review` と `/quality-review` を行う。番号をこの行に書く（PR #N）。Expected: CIの `check` と `arm64` が成功し、`test_tool.py` が全件合格。ログに速さの測定値
- [ ] **Step 7: ユーザーの Mac で確かめてもらう（1回、10分ほど）** — READMEの更新の3つのコマンドで起動し、OIPを実行してから:
  1. 上の4行でツールを起動し、<http://127.0.0.1:8100/> を開く → 工程が動いて見える
  2. OIPの画面で安全ドアを開ける → 「安全ドアが開いた」と、止まった工程が出る
  3. 履歴を選び、「◀ 前の変化」を押す → 安全ドア閉が ON に戻る
  4. ドアを閉めて運転に戻し、`.venv/bin/python tests/acceptance/latency.py` を動かす → 最大500ミリ秒以下
  5. ツールを Ctrl+C で止める → 終わる。使いづらい所があれば聞く

  結果をPRと設計書の12章に書く。マージはユーザーが決める。Python が3.12より古ければ、`brew install python@3.13` を案内する

---

## 確かめてあることと、確かめていないこと

使い捨ての試作で確かめた（2026-12-30、クラウドの開発環境。x86-64、Docker Engine 29.10.2、Compose 5.8.1）。コードは残していない。見込みと違い、この環境でも Docker を起動できた。イメージは、手元でビルドした実行ファイルから作った（通信プロセスは、試験用のミラー）。

| 確かめたこと | 結果 |
|---|---|
| 本物の `docker compose exec -T` 越しに、値の変化が画面（Chromium）に出るまで。ツールは200ミリ秒ごとに送る | 112回で、中央値150ミリ秒、最大291ミリ秒 |
| 標準入力を閉じると `softplc-watch` が終わる | 終了コード0。コンテナに残らない |
| Task 2 の表の、終了コード127、`is not running`、`restarting`、`docker` につながらない、`exec` 中の再起動（137） | 表のとおり |
| 名前を上限まで登録したときの1行の長さ | `hello` 41 KB、`events` 1,000件で40 KB |
| 復元の方式（取りこぼし77,009件を含む161,339件） | `state` の行51件のうち、50件は全バイト一致、1件は「記録なし」の範囲。違いは0件 |
| 小型設備のプログラム（1-B の版）の記録 | 2つの原因が同時に残る。切断すると条件は番号10の1件だけになる |
| `failsafe = hold` で通信プロセスを強制終了 | 接続状態のバイトは1のまま、`io_fault_run` が150まで増える |
| `Host` と `Origin` の検査 | 別のサイト、`null`、なし、はどれも403 |
| 見本の横幅 | 1024px で横にあふれない |
| 重ねる compose ファイルで、同じ場所のマウントを差し替えられる | `docker compose config` で確認 |

確かめていないこと:

- Mac の Docker Desktop での、つながらないときの終了コードと文（上の結果は Linux）。1-A の確認では、`exec` の往復だけを測っている。Task 8 Step 7 で気づけるように、わからない終わり方は `connecting` とし、標準エラーを `detail` に出す。
- ユーザーの Mac の Python の版。
- Task 8 Step 3 の、工程を狙って上書きする手順が、OIPのシーンで毎回成り立つか。
- 100,000件の記録を描く速さ（Task 6 の `test_many_events` で確かめる）。
- 1-B のPRの、CIと Mac での結果。

## 設計書との対応

| 設計書 | 受け持つ所 |
|---|---|
| 4章 全体の構成、設備の情報 | Task 1、2、8 |
| 7章 画面の配置 | Task 5 |
| 7.1 モニタ | Task 5 |
| 7.2 リプレイ | Task 6 |
| 7.3 つながらないとき | Task 2、5 |
| 8章 停止の記録を、PLCの再起動のあとも表示し続ける | Task 3、6 |
| 8.1 知らない種類、画面の差し替え | Task 3、5 |
| 8.2 左右に分けられる作り | Task 6 |
| 8.3 停止の記録の保存 | Task S |
| 9章 安全 | Task 1、2、4 |
| 10章 | 上の「品質の目標と、確かめる Step」 |
| 11章 通し（停止の表示） | Task 8 |
| 7.4、8章の保存と反映、8.1の通信設定 | 1-C2 |

設計書から変える所:

- 起動の準備は、`requirements-dev.txt` でなく、ツールだけを専用の環境に入れる（4章）。使うだけの人に、開発用の道具と、pip が断られる手順を求めないため。
- リプレイの条件の値は、止まった瞬間だけ出す（7.2）。ほかの時点の条件は、PLCの記録にないため。
