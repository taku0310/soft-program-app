# 段階1-C2 ツールの設定 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 代役PLCの動作と、接続する機器の設定を画面から変え、設定ファイルのその行だけを書き換え、再起動して、動いている設定に反映されたことまで確かめられるようにする。

**Architecture:** 1-C1 のツールに足す。設定ファイルは文字の位置を保ったまま読み、変えた値の所だけを差し替えて、一時ファイルから置き換える。画面の入力欄、誤りの判定、変更点は、1か所の「項目の定義」から作る。「動いている設定」は、PLCが公開する `hello` の行だけから読む。

**Tech Stack:** 1-C1 と同じ。新しい依存は足さない。

**Spec:** [段階1の設計書](../specs/2026-12-29-web-tool-stage1-design.md)（この計画は 7.4、8章の保存と反映、8.1の通信設定、9〜12章の設定の分）。前の計画は [1-C1](2026-12-30-web-tool-stage1c1-monitor-replay.md)。分け方、PRの順番、依存もそこに書いた。

**承認と進め方:** 2026-12-30 にユーザーが承認した。superpowers:subagent-driven-development を使い、Task ごとに新しい担当が実装し、別の担当が確かめてから次へ進む（1-A と同じ）。実装は、計画とは別のセッションで行う。

**始める条件:** 1-C1 の Task 7 のPRがマージ済み。

## Global Constraints

1-C1 の Global Constraints をすべて守る。加えて:

- 正本は設備フォルダの2つのファイルだけ。写しを持たない。書き込むのも、この2つだけ。
- 変えた項目の値だけを書き換える。コメント、空行、順番、改行の種類、ほかの行は1文字も変えない。
- 読み込んだあとに別の場所で変わったファイルは、上書きしない。上書きの選択肢も出さない。
- 一時ファイルに書いてから置き換える。**元のファイルの権限（モード）を引き継ぐ**。
- PLC本体の読み取り規則と、設定ファイルの形式は変えない。
- 反映は `docker compose restart <service>` だけ。イメージは作り直さない。反映の前に必ず確認を出す。
- 「反映しました」は、起動の番号が変わり、動いている設定がファイルと一致したときだけ出す。
- 使う人のいない「上書き」「強制」「自動で戻す」を作らない。機器の並べ替えと、役割の変更も作らない。

## 品質の目標と、確かめる Step

| 目標（設計書10章） | CI で確かめる | ユーザーの Mac で確かめる |
|---|---|---|
| 1項目を変えて保存したとき、差分がその行だけになる | Task 1 Step 1、Task 2 Step 1、Task 8 Step 2（`git diff`） | Task 8 Step 5 |
| 外部で変わったファイルを上書きした回数が0回 | Task 4 Step 1 | — |
| 試験用の設定項目を1つ足すとき、ツール側の変更が定義1件だけで済む | Task 6 Step 1 の `test_one_more_field` | — |

## Review Focus

1. 値が空で、うしろにコメントがある行（`failsafe =   # hold か clear`）を変える → コメントを値に巻き込まない（Task 1 `test_empty_value_with_comment`。試作で実際に起きた誤り）。
2. 保存したファイルをコンテナの利用者が読めなくなる → PLCが起動しなくなる。元の権限を引き継ぐ（Task 4 `test_mode_is_kept`。試作で実際に起きた）。
3. 改行が CRLF、最後の行に改行がない、UTF-8でないコメントがある → そのまま残る（Task 1 `test_bytes_are_kept`）。
4. 反映の途中で、画面を閉じる、または反映をもう一度押す → 再起動は1回だけで、開き直すと結果が見える（Task 5 `test_apply_twice`）。
5. PLCが止まっているときに設定を変える → 保存はできる。環境変数で固定されているかは「わからない」と出す（Task 6 `test_edit_while_stopped`）。

## ファイルの分担

| ファイル（`webtool/softplc_tool/`） | 役割 |
|---|---|
| `conf_text.py` | `softplc.conf` を位置つきで読み、1か所だけ差し替える |
| `device_text.py` | 機器表を位置つきで読み、項目の差し替え、行の追加と削除をする |
| `fields.py` | 項目の定義、値の検査、`%I`・`%Q` の番地の計算 |
| `settings.py` | ファイルと動いている設定の比較、変更点、保存、保存前に戻す |
| `apply.py` | 再起動と、反映の確認 |
| `static/js/views/editor.js`、`panels/unit.js`、`panels/changes.js` | ユニット構成、ユニット設定、変更点 |
| `tests/config_cases/` | C と Python の両方が使う、良い例と悪い例 |

---

### Task 1: softplc.conf の、1か所だけの書き換え

**Files:**
- Create: `webtool/softplc_tool/conf_text.py`、`webtool/tests/test_conf_text.py`、`webtool/tests/test_config_rules.py`（印 `plc`）、`tests/config_cases/core/*.conf`、`tests/config_cases/core/expected.json`、`tests/config_probe.c`
- Modify: `tests/CMakeLists.txt`、`webtool/tests/conftest.py`

**Interfaces:**
- Produces:

```python
class SyntaxProblem(Exception):
    line: int; message: str                       # 日本語

@dataclass(frozen=True)
class Entry:
    line: int; key: str; value: str               # key は "SOFTPLC_CYCLE_US" の形

def parse(data: bytes) -> list[Entry]             # 読めなければ SyntaxProblem
def set_value(data: bytes, key: str, value: str, section: str, name: str) -> bytes
```

- 中では `latin-1` で1バイトを1文字として扱い、書かれたままのバイトを保つ。画面に出すときだけUTF-8として読む。
- 読み方は `src/core/plc_config.c` に合わせる: 1行は327バイトまで、キーは63バイトまで、値は255バイトまで、64件まで、同じキーの2回目は誤り、`#` と `;` は行の始めか空白とタブのあとだけコメント、引用符の中はコメントにしない、対になった引用符を1組だけ外す、`[core]`・`[softplc]`・節なしは接頭辞なし、`SOFTPLC_` で始まるキーはそのまま。空白として除くのは、空白、タブ、`\r` だけ。
- `set_value` の決まり:
  - キーがあれば、引用符の内側の値だけを差し替える。
  - **値が空で引用符もなければ、`=` のすぐあとに `" " + 値` を入れ、そのうしろは残す。** 単に値の位置に入れると、`failsafe = # 説明` が `failsafe = clear# 説明` になり、コメントまで値になる。
  - キーがなければ、`section` の最後のまとまりの、最後の項目（なければ見出し）の次の行に `name = value` を足す。節がなければ、ファイルの終わりに見出しと一緒に足す。改行の種類はファイルに合わせ、最後の行に改行がなければ先に改行を足す。

`tests/config_probe.c` は、`config_probe core <file>` と `config_probe devices <file>` で、成功なら `OK` と、1行に1項目（`key=value`、または9項目を空白でつないだ1行）、失敗なら `ERR <C側の文>` を出す。C側に良い例と悪い例の判定を書き直さず、PLC本体の関数をそのまま呼ぶ。

- [ ] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_parse` | `examples/config/softplc.conf` で `SOFTPLC_CYCLE_US` が `10000`、`SOFTPLC_SCANNER_DEVICES` が `/etc/softplc/scanner-devices.conf` |
| `test_only_that_line_changes` | 上のファイルで `SOFTPLC_CYCLE_US` を `20000` にすると、違う行は1行だけで、`cycle_us = 20000` |
| `test_trailing_comment_is_kept` | `cycle_us=10000   # 10 ms` → `cycle_us=20000   # 10 ms` |
| `test_quotes_are_kept` | `failsafe = "hold"` → `failsafe = "clear"` |
| `test_empty_value_with_comment` | `failsafe =   # hold か clear` → `failsafe = clear   # hold か clear` |
| `test_bytes_are_kept` | CRLF、最後の改行なし、`\xff` を含むコメントの3つで、変えた値のほかのバイトが同じ |
| `test_new_key_goes_to_its_section` | `[core]` が2つあるファイルで、あとのほうの最後の項目の次に入る。`[core]` がないファイルでは終わりに足す |
| `test_new_key_beside_a_commented_one` | `# log_level = info` の行は残し、`log_level = debug` を足す |
| `test_config_rules`（印 `plc`） | `config_cases/core/` の全ファイルで、`config_probe` の出力と Python の結果（成否、行番号、キーと値）が一致する |
| `test_config_rules_random`（印 `plc`） | 種を固定した20,000個の文で、上と同じ一致。成功したものは、1項目を変えたあと `config_probe` で読むと、その項目だけが変わっている |

`config_cases/core/` には、節の書き方の違い、`SOFTPLC_` のキー、引用符、`#` を含む値、閉じない `[`、`=` のない行、使えない文字のキー、重複、64件と65件、327バイトと328バイトの行、値255と256バイトを置く。期待する結果を `expected.json` に決め打ちで書き、C側とPython側がそれぞれ一致することも確かめる（両方が同じ誤りをしたときに気づくため）。

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k conf_text`。Expected: FAIL
- [ ] **Step 3: 実装する** — `config_probe` は `softplc_adapters` にリンクし、CTest に、`expected.json` でなくファイル名の先頭（`ok-`、`bad-`）で成否だけを確かめる `test_config_cases` を足す（CだけのビルドでもPLC側の変化に気づくため）
- [ ] **Step 4: 試験を通す** — Run: `cmake --build build -j && ctest --test-dir build -R config --output-on-failure && .venv/bin/pytest webtool -k conf_text && SOFTPLC_BUILD_DIR="$PWD/build" .venv/bin/pytest webtool -m plc -k config_rules`。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool tests
git commit -m "Change one setting without touching the rest of the file"
```

---

### Task 2: 機器表の書き換えと、番地の計算

**Files:**
- Create: `webtool/softplc_tool/device_text.py`、`webtool/tests/test_device_text.py`、`tests/config_cases/devices/*.conf`
- Modify: `tests/config_cases/`（期待する結果）、`webtool/tests/test_config_rules.py`

**Interfaces:**
- Consumes: `SyntaxProblem`（Task 1）
- Produces:

```python
COLUMNS = ("address", "config_assembly", "o2t_assembly", "t2o_assembly",
           "o2t_bytes", "t2o_bytes", "rpi_us", "timeout_multiplier", "failsafe")

@dataclass(frozen=True)
class DeviceRow:
    line: int; values: tuple[str, ...]            # 9項目。数は "10000" の形にそろえる
@dataclass(frozen=True)
class RowEdit:
    line: int | None; values: tuple[str, ...]     # None は追加

def parse(data: bytes) -> list[DeviceRow]
def apply_rows(data: bytes, rows: list[RowEdit]) -> bytes        # 挙げなかった行は削除
def address_map(rows: Sequence[tuple[str, ...]]) -> list[dict]   # {"address","health","i":[始め,終わり],"q":[始め,終わり]}
```

- 読み方は `eip_scanner_config.c` に合わせる: 1行255バイトまで、`#` はどこでもコメント、区切りは空白・タブ・`\r`、9項目ちょうど、16台まで、アドレス45文字まで、アセンブリ番号0〜65535、サイズ0〜496、周期1〜4294967295、倍率0〜7、`hold` か `clear`。サイズの合計は、それぞれ496まで。1台もなければ誤り。
- C側は `+151` や `-1` の巻き戻しも数として読む。ツールは数字だけを受け付け、それ以外は行を示して保存を止める。この違いは `config_cases` に入れず、試験 `test_stricter_numbers` に書く。
- 差し替えは項目の文字の位置だけ。追加は、最後の機器の行の次に、2つの空白で区切って足す。削除はその行だけを消し、上のコメントは残す。残る行の順番は変えない。
- `%I` は、先頭に機器の数だけ接続状態のバイトがあり、そのあとに受信が順に並ぶ。`%Q` は送信が順に並ぶ。

- [ ] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_one_column` | `examples/config/scanner-devices.conf` の3台目の周期を変えると、違う行は1行だけ、ほかの列の空白も同じ |
| `test_add_and_remove` | 追加は最後の機器の次の1行。2台目の削除で消えるのは1行だけ |
| `test_address_map` | 上のファイルで、1台目 `health` 0、`i` [4,36)、`q` [0,32)。2台目 `i` [36,44)、`q` [32,40) |
| `test_one_more_device_shifts_every_input` | 5台にすると、1台目の `i` が [5,37)、`q` は [0,32) のまま |
| `test_stricter_numbers` | `+151`、`-1`、`１５１`（全角）が行番号つきの誤り |
| `test_config_rules` に機器表を足す | 良い例と悪い例（8項目、10項目、周期0、倍率8、合計496と497、16台と17台、255と256バイトの行、コメントだけ）が、C側と一致 |
| `test_config_rules_random` に機器表を足す | 種を固定した20,000個で一致。1項目を変えたあとも一致 |

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k device_text`。Expected: FAIL
- [ ] **Step 3: 実装する**
- [ ] **Step 4: 試験を通す** — Run: `.venv/bin/pytest webtool -k device_text && SOFTPLC_BUILD_DIR="$PWD/build" .venv/bin/pytest webtool -m plc -k config_rules`。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool tests
git commit -m "Edit the device table and say which addresses move"
```

---

### Task 3: 項目の定義と、動いている設定との比較

**Files:**
- Create: `webtool/softplc_tool/fields.py`、`settings.py`（読み取りと比較まで）、`webtool/tests/test_fields.py`、`webtool/tests/test_settings_compare.py`

**Interfaces:**
- Consumes: Task 1、2。`hello` の `settings`（`key`、`value`、`source`）と `devices`
- Produces:

```python
@dataclass(frozen=True)
class Field:
    id: str; file: str                       # "settings" か "devices"
    key: str                                 # "SOFTPLC_CYCLE_US"、または機器表の列の名前
    label: str; help: str; kind: str         # "number" "choice" "ip" "text"
    default: str | None = None
    unit: str = ""; scale: int = 1           # 画面の値 = ファイルの値 / scale
    min: int | None = None; max: int | None = None
    choices: tuple[tuple[str, str], ...] = ()
    roles: tuple[str, ...] = ("none", "adapter", "scanner")
    editable: bool = True; needs_restart: bool = True
    section: str = ""; name: str = ""        # ファイルに足すときの節と名前
FIELDS: tuple[Field, ...]
def check(field: Field, text: str) -> str | None     # 誤りの文。よければ None

class Settings:
    def __init__(self, equipment: Equipment, fields: tuple[Field, ...] = FIELDS) -> None
    def read(self) -> dict                   # {"digests","values","rows","unknown","problems"}
    def pending(self, hello: dict | None) -> list[dict] | None   # [{"label","file","running"}]。わからなければ None
```

項目の定義:

| 項目 | キー | 画面の名前 | 種類と範囲 | 既定 |
|---|---|---|---|---|
| スキャン周期 | `SOFTPLC_CYCLE_US` | スキャン周期 | ミリ秒（`scale` 1000）。1,000〜1,000,000マイクロ秒 | 10000 |
| 通信プロセス | `SOFTPLC_FAILSAFE` | 通信プロセスが応答しないときの入力 | `hold` 最後の値を保つ／`clear` 0にする | hold |
| ログ | `SOFTPLC_LOG_LEVEL` | ログの詳しさ | `error`／`warn`／`info`／`debug` | info |
| 役割、インスタンス名、記録 | `SOFTPLC_ROLE`、`_INSTANCE`、`_TRACE` | 同左 | 表示だけ | none、default、off |
| アドレス | `address` | IPアドレス | IPv4 か IPv6 | — |
| 番号3つ | `config_assembly`、`o2t_assembly`、`t2o_assembly` | 設定／送信（%Q）／受信（%I）のアセンブリ番号 | 0〜65535 | — |
| サイズ2つ | `o2t_bytes`、`t2o_bytes` | 送信（%Q）／受信（%I）のバイト数 | 0〜256 | — |
| 周期 | `rpi_us` | 通信の周期（RPI） | ミリ秒。1,000〜1,000,000マイクロ秒 | — |
| 倍率 | `timeout_multiplier` | 切断とみなす倍率 | 0〜7 を「4倍」〜「512倍」と出す | — |
| 機器の切断 | `failsafe` | この機器が切れたときの入力 | `hold`／`clear` | — |

決まり:

- `min` と `max` は、画面で変えた値にだけ使う。手で書かれた、PLC本体が受け取る範囲外の値は、そのまま残せる。
- PLC本体が黙って既定値に置き換える値（数字でない `cycle_us`、0、`hold` と `clear` 以外の `failsafe`、知らない `log_level`）は `problems` に行番号つきで入れ、直すまで保存できない。
- `%I`（機器の数＋受信の合計）と `%Q`（送信の合計）が、それぞれ256バイトを超えたら誤り。文に、合計と上限を入れる。
- 切断までの時間は `rpi_us × (4 << 倍率)`。表示だけ。
- `unknown` は、定義にないキーと値。「このツールでは変えられない項目」に出す。
- `pending` の比較: 本体の設定は、ファイルの値（なければ既定）と `hello` の値。`source` が `env` の項目は比べない。機器表は、9項目を1つの空白でつないだ形と `hello.devices` を行ごとに比べる（`hello` の `SOFTPLC_ADAPTERS` に `ethernet-ip-scanner` があるときだけ）。`unknown` も、`(hidden)` でなければ比べる。手で直したファイルの未反映も、これでわかる。
- ファイルの更新時刻は使わない。

- [ ] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_check` | `cycle_us` に `10` は可、`0.5`、`1001`（ミリ秒）、`abc`、空は誤り。`2.5` は2500 |
| `test_silent_defaults_are_problems` | `cycle_us = 12ms`、`failsafe = keep`、`log_level = INFO` の行番号が出る |
| `test_image_too_large` | 受信255バイトの機器1台は可（1＋255）、256バイトは「257バイト。上限は256バイト」 |
| `test_nothing_pending` | 小文字や引用符など書き方だけが違うファイルで `[]` |
| `test_pending_values` | `cycle_us` の違いで `[{"label":"スキャン周期","file":"20 ms","running":"10 ms"}]` |
| `test_env_is_not_pending` | `source` が `env` の項目は出ない |
| `test_pending_devices` | 1台の周期の違い、台数の違い |
| `test_unknown_when_not_running` | `hello` が `None` なら `None`（「同じ」とは言わない） |
| `test_unknown_keys_are_listed` | `[scanner] exchange_timeout_us` が `unknown` に入る |

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k 'fields or settings_compare'`。Expected: FAIL
- [ ] **Step 3: 実装する**
- [ ] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool
git commit -m "Define the settings once and compare them with the running PLC"
```

---

### Task 4: 変更点、保存、保存前に戻す

**Files:**
- Modify: `webtool/softplc_tool/settings.py`、`server.py`
- Create: `webtool/tests/test_settings_save.py`、`webtool/tests/test_settings_api.py`

**Interfaces:**
- Produces:

| 口 | 中身 |
|---|---|
| `GET /api/settings` | `read()` の結果、`FIELDS`、`pending`、`can_undo`、`can_save` |
| `POST /api/settings/preview` | 受け取る: `{"digests":{"settings","devices"},"values":{id: 値},"rows":[{"line","values"}]}`。返す: `{"diff":[{"file","removed":[…],"added":[…]}],"problems":[{"field","row","message"}],"moves":[{"address","before","after"}]}` |
| `POST /api/settings/save` | 上に `"accept_moves": bool` を足して受け取る。成功は200。ファイルが変わっていたら409 |
| `POST /api/settings/undo` | 保存の直前の内容に戻す。そのあとに変わっていたら409 |

決まり:

- `digests` は、読んだときのバイトのSHA-256。保存の直前にもう一度読んで比べる。違えば何も書かず、「ファイルが別の場所で変わりました。読み直してください」。
- 誤りが1つでもあれば保存しない（400）。番地がずれるのに `accept_moves` が真でなければ保存しない（400）。
- 書き方: シンボリックリンクをたどった先と同じフォルダに一時ファイル（`.<名前>.<pid>.tmp`）を作り、**元のモードを `fchmod` で写し**、書き、`fsync` し、`os.replace` する。`tempfile` の既定の0600のままだと、コンテナの利用者（uid 10001）が読めず、PLCが起動しなくなる。失敗したら一時ファイルを消す。
- 2つのファイルを変えるときは、両方の一時ファイルを書いてから順に置き換える。2つ目に失敗したら1つ目を元に戻し、どうなったかを文に出す。
- 書いたあとの内容を Task 1、2 の読み取りで読み直し、変えた項目だけが変わったことを、置き換える前に確かめる。違えば書かずに失敗とする。
- 保存と反映は1つずつ行う（ロック）。`can_undo` は1回分だけで、ツールを閉じると消える。
- 本文は64 KiB まで。知らないキー、型の違い、`editable` でない項目、環境変数で決まっている項目（`hello` があるとき）の変更は400。

- [ ] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_diff_is_one_line` | 周期を変えた `preview` の `removed` と `added` が1行ずつ。保存後の実際の違いも同じ |
| `test_changed_elsewhere` | 読んだあとに1文字変えたファイルで、保存は409、中身は外部で変えたまま。50通りの変え方（コメントだけ、空白だけ、削除を含む）で、上書きは0回 |
| `test_changed_between_check_and_replace` | 一時ファイルを書いたあとに変わっても409（置き換える直前に比べる） |
| `test_mode_is_kept` | 0644 と 0664 が、保存後も同じ |
| `test_symlink` | リンクはリンクのまま、先のファイルが変わる |
| `test_failure_leaves_the_file` | 書き込み、`fsync`、置き換えのそれぞれで失敗させると、元の中身のままで、一時ファイルが残らない |
| `test_second_file_fails` | 1つ目が元に戻る |
| `test_moves_need_acceptance` | 機器の追加で `moves` に全機器の新旧の番地が出て、`accept_moves` なしは400 |
| `test_undo`、`test_undo_after_outside_change` | 戻ると元とバイト単位で同じ。あとで外部が変えていたら409 |
| `test_origin_on_every_post` | 1-C1 の `test_every_changing_route_checks_origin` が、足した口も通る |
| `test_fixed_and_unknown_fields` | 環境変数で固定、表示だけ、知らない項目の変更は400 |

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k 'settings_save or settings_api'`。Expected: FAIL
- [ ] **Step 3: 実装する**
- [ ] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool
git commit -m "Save only what changed, and never over someone else's edit"
```

---

### Task 5: 反映

**Files:**
- Create: `webtool/softplc_tool/apply.py`、`webtool/tests/test_apply.py`
- Modify: `webtool/softplc_tool/docker.py`、`server.py`、`webtool/tests/fake_docker.py`

**Interfaces:**
- Consumes: `Session.hello`、`Settings.pending`
- Produces: `Compose.restart() -> None`（`docker compose restart <service>`、時間切れ60秒）、`Compose.logs() -> str`（`docker compose logs --no-color --tail 50 <service>`、10秒）、`POST /api/apply`（受け取る `{"confirmed": true}`、返す202）。進み具合は `/ws` の `view` に `"apply": {"phase","message","log"}` で足す。`phase` は `idle`、`restarting`、`checking`、`done`、`failed`

決まり:

- 始める条件: `confirmed` が真で、`pending` が空でなく、つながりが `live` か `stalled` か `crash_loop` か `stopped`。反映の途中の2回目は409で、再起動は増えない。
- 進み方: 今の `boot` を覚える → `restart` → 新しい `boot` の `hello` が来て、`pending` が空になれば `done`（「反映しました」）。`restart` が終わってから30秒以内にそうならなければ `failed`。
- `restart` のコマンドが失敗したら、すぐ `failed`。標準エラーを出す。
- `failed` では、理由（新しい起動を確認できない、再起動を繰り返している、設定が一致しない: どの項目か）、ログの終わり、「保存前に戻す」（できるとき）を出す。自動では戻さない。
- 画面を閉じても続け、開き直した画面にも結果を出す。
- 停止の履歴は、再起動をはさんでも残る（1-C1 の Task 3）。

- [ ] **Step 1: 失敗する試験を書く** — 偽の Docker の `restart` は、`softplc.conf` を読み直した `hello` を、新しい `boot` で返す。`scenario.json` で、返さない、違う設定で返す、`restarting` のまま、を選べる

| 試験 | 確かめること |
|---|---|
| `test_applied` | `restart` が1回だけ呼ばれ、`done`。引数は `["compose","restart","softplc"]` |
| `test_command_success_is_not_enough` | `restart` が終了コード0でも、`hello` が来ない間は `checking`。30秒で `failed`（試験では時間を短くして渡す） |
| `test_same_boot_is_not_applied` | 前と同じ `boot` の `hello` では `done` にならない |
| `test_mismatch` | 新しい `boot` でも `cycle_us` が前のままなら `failed` で、文に「スキャン周期」 |
| `test_crash_loop` | `failed` に、ログの `ERROR` の行が入る |
| `test_apply_twice` | 2回目は409、`restart` は1回。途中でつないだ `/ws` に、進み具合と結果が届く |
| `test_not_confirmed` | `{}` は400で、`restart` は0回 |

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k apply`。Expected: FAIL
- [ ] **Step 3: 実装する**
- [ ] **Step 4: 試験を通す** — Run: 同じ。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool
git commit -m "Restart the PLC and say it worked only when it did"
```

---

### Task 6: エディタの画面

**Files:**
- Create: `webtool/softplc_tool/static/js/views/editor.js`、`js/panels/unit.js`、`js/panels/changes.js`、`webtool/tests/test_page_editor.py`
- Modify: `js/app.js`（`VIEWS` に `editor`、モード「エディタ」、ツリーの「ユニット構成」と機器、ツールバーの「保存」「PLCへ反映」と「設定が未反映」の印）、`index.html`、`app.css`

**Interfaces:**
- Consumes: Task 4、5 の口

表示の決まり:

- 中央はユニット構成（`[0] PLC本体` と機器）。右はユニット設定、下は変更点。見本の配置に合わせる。
- 入力欄は、`FIELDS` を順に回して作る。項目の名前を、JavaScript に書かない。
- 環境変数で決まっている項目は選べないようにし、「環境変数で固定。ファイルを変えても効かない」。PLCが動いていなくてわからないときは変えられるようにし、「環境変数で固定されているかは、PLCが動いていないのでわかりません」。
- 「この機器が切れたときの入力」の説明: 「この機器だけが切れたとき。通信プロセス全体が応答しないときは、PLC本体の設定が効きます」。本体側にも逆の説明を出す。
- 番地がずれるときは、新旧の対応の表と、「プログラムと信号名も合わせて作り直すまで、正しく動きません」を出し、チェックを入れるまで「保存」を押せない。
- 反映の確認の文: 「代役PLCを再起動して、保存した設定を反映します。再起動の間、制御が止まります。**再起動すると、設備が操作なしで動き始めることがあります。**」。ボタンは「再起動して反映」と「キャンセル」。初めに選ばれているのは「キャンセル」。
- 未反映の印は、`pending` が空でない間、どのモードでも出す。`pending` がわからない（PLCが動いていない）ときは「動いている設定はわかりません」。
- 保存していない変更があるときにモードを変えても、変更は残す。ページを閉じるときは、ブラウザの確認を出す。
- 409 のときは、入力した値を画面に残したまま、「読み直す」を出す。押すと、入力した値は消えると示す。
- 役割が `scanner` でないときは、機器の欄を「この役割では機器表を使いません」にする。

- [ ] **Step 1: 失敗する試験を書く**

| 試験 | 確かめること |
|---|---|
| `test_change_save_apply` | スキャン周期を20にする → 変更点に2行 → 保存 → 「設定が未反映」→ 反映 → 確認 → 「反映しました」→ 印が消える。一番下の周期が20 ms |
| `test_wrong_value` | `abc` で欄の下に誤りが出て、「保存」を押せない |
| `test_add_device` | 番地の新旧の表が出て、チェックするまで保存できない |
| `test_changed_elsewhere` | 409 で文が出て、入力した値が残っている |
| `test_cancel` | 「キャンセル」で `restart` が0回。開いた直後に Enter を押しても0回 |
| `test_failed_apply` | ログの終わりと「保存前に戻す」が出る。押すとファイルが元に戻り、反映は自動で始まらない |
| `test_env_fixed` | 固定の文が出て、欄が選べない |
| `test_edit_while_stopped` | コンテナが止まっていても保存でき、上の2つの「わかりません」が出る |
| `test_problem_in_the_file` | `failsafe = keep` のファイルで、行番号と直し方が出て、保存できない |
| `test_one_more_field` | 試験用の `Field`（`[scanner] exchange_timeout_us`）を `FIELDS` に1件足して起動すると、欄が出て、誤りの判定、変更点、保存ができる。ほかのファイルは変えない |
| `test_unsaved_survives_mode_change` | モニタに移って戻っても、入力した値が残る |

- [ ] **Step 2: 失敗を確かめる** — Run: `.venv/bin/pytest webtool -k page_editor`。Expected: FAIL
- [ ] **Step 3: 実装する**
- [ ] **Step 4: 試験を通し、画面の画像を見本と比べる** — Run: `.venv/bin/pytest webtool`。Expected: PASS
- [ ] **Step 5: コミット**

```bash
git add webtool
git commit -m "Edit the settings in the browser"
```

---

### Task 7: 本物のPLCでの確認、文書、PR

**Files:**
- Modify: `webtool/tests/test_real_docker.py`、`webtool/README.md`、`docs/architecture.md`、`docs/adr/0012-the-tool-only-looks.md`

- [ ] **Step 1: 本物の Docker の試験を足す**（印 `docker`、CIの `images` のジョブ）— `test_real_apply`: `cycle_us` を20 ms にして保存し、反映して `done`、`softplc-watch --once` の `hello` の `cycle_us` が20000。続けて「保存前に戻す」と反映で10000に戻り、ファイルがバイト単位で元と同じ。`test_real_failure`: 保存したあと、ファイルを手で壊して再起動すると `crash_loop` と、`expected 'key = value'` を含むログが出る
- [ ] **Step 2: 文書を直す** — README に、変えられる項目、項目を1つ足すときに変える所、上書きしない決まり、反映の意味を書く。ADR 0012 に、ツールが書くのは2つの設定ファイルだけで、反映は再起動だけであることを足す
- [ ] **Step 3: 全体を確かめる**

Run: `.venv/bin/ruff check webtool && .venv/bin/pytest webtool && SOFTPLC_BUILD_DIR="$PWD/build" .venv/bin/pytest webtool -m plc && ctest --test-dir build --output-on-failure && git diff origin/main --stat -- src include docker patches examples`
Expected: すべて成功し、最後の `git diff` は何も出ない

- [ ] **Step 4: コミットし、下書きPRを出す** — 番号をこの行に書く（PR #N）。1-C1 の Task 8 のチェックも、このPRで付ける。Expected: CIがすべて成功

```bash
git add webtool docs tests
git commit -m "Check a change of settings against a real container"
```

---

### Task 8: 小型設備で通して試す（VCリポジトリ）

始める条件: 1-C1 の Task 8 と、この計画の Task 7 のPRがマージ済み。

**Files:**
- Modify: `parts/soft-program-app`（版を上げる）、`README.md`、`tests/acceptance/tool_page.cjs`、`tests/acceptance/test_tool.py`

- [ ] **Step 1: 版を上げる** — Run: `python3 scripts/check.py --quick`。Expected: 終了コード0
- [ ] **Step 2: 設定の通しの試験を書く** — `test_change_a_setting`: 画面でスキャン周期を20 ms にして保存 → `git diff --stat machines/small-line` が `softplc.conf` の1行だけ → 反映して「反映しました」→ `softplc-watch --once` の `hello` の `cycle_us` が20000 → 「保存前に戻す」と反映 → `git diff --exit-code machines/small-line` が終了コード0。作業中のファイルを変える試験なので、失敗しても終わりに必ず元のバイトへ戻す
- [ ] **Step 3: READMEを直す** — 設定の変え方、Gitに変更が残ること（`git pull` の前に、残すか戻すかを決める）、機器を足したときに I/Oリストとプログラムも直すことを書く
- [ ] **Step 4: 下書きPRを出す** — 先に `/code-review` と `/quality-review` を行う。番号をこの行に書く（PR #N）。Expected: CIの `check` と `arm64` が成功
- [ ] **Step 5: ユーザーの Mac で確かめてもらう（1回、5分ほど）** — 更新の3つのコマンドと `.venv/bin/pip install -e ./parts/soft-program-app/webtool` のあと:
  1. エディタでスキャン周期を20 ms にして保存し、`git diff` を見る → 変わったのは1行だけ
  2. 「PLCへ反映」→ 確認の文を読んで進む → 「反映しました」と出て、一番下が 20 ms
  3. 「保存前に戻す」→ 反映 → `git diff` が何も出さない

  結果をPRと設計書の12章に書く。マージはユーザーが決める。1-C2 のチェックは、soft-program-app の小さなPRで付ける

---

## 確かめてあることと、確かめていないこと

使い捨ての試作で確かめた（2026-12-30、クラウドの開発環境）。コードは残していない。

| 確かめたこと | 結果 |
|---|---|
| Python の読み取りと、`plc_config.c` の一致（でたらめな文200,000個） | 成否、行番号、キー、値の食い違い0件 |
| 値の差し替え（13,949個）と、キーの追加（50,192個）を、PLC本体の関数で読み直す | 狙った項目だけが変わる。誤り0件 |
| 上の差し替えの、初めの書き方 | 7,246個のうち494個で、うしろのコメントが値に入った。空の値の決まり（Task 1）で0件になった |
| 機器表の読み取りの一致（100,003個）と、1項目の差し替え（20,758個） | 食い違い0件。`+151` などの書き方だけは、C側が受け取り、ツールは断る |
| ファイルを置き換えて `docker compose restart` | 約1秒で再起動が終わり、新しい `cycle_us` の `hello` が来た |
| 0600 のファイルに置き換えて再起動 | `Permission denied` で起動できず、再起動を繰り返す |
| 書式を壊して再起動 | `State` が `restarting` になり、ログに行番号つきの理由が出る |

確かめていないこと:

- Mac での置き換えと再起動は、2026-12-30 に1回確かめてある（設計書12章）。ツールからの操作としては、Task 8 Step 5 で確かめる。
- Mac の Docker Desktop で、0600 のファイルがどう見えるか。どちらでも元の権限を引き継ぐので、問題にならない見込みである。
- 実機や、2台以上の機器での反映。

## 設計書との対応

| 設計書 | 受け持つ所 |
|---|---|
| 7.4 エディタ | Task 3、6 |
| 8章 保存 | Task 1〜4 |
| 8章 反映 | Task 5、6 |
| 8.1 通信設定（項目の定義、知らない項目を残す、通信の種類ごとに分ける） | Task 2、3、6 |
| 9章 安全（足した口の分） | Task 4、5 |
| 10章 保守性の2つの目標 | 上の「品質の目標と、確かめる Step」 |
| 11章 規則の一致、通し（設定の反映） | Task 1、2、7、8 |
