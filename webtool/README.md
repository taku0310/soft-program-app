# 停止の理由を見るツール（softplc-tool）

代役PLCが止まったとき、止まった工程、原因、その瞬間の値を、自分のPCのブラウザで見る道具。止まる前後の動きを、1スキャンずつさかのぼれる。

- **モニタ**: 今の工程、待っている条件、経過時間。止まっていれば、原因、条件ごとの「止まった瞬間」と「今」の値、復帰のしかた。
- **リプレイ**: 停止の10秒前から5秒後までの、工程と信号の帯。つまみで選んだ時点の値を出す。記録が残っていれば、最大1時間前まで広げられる。
- **登録モニタ**: 見たい信号の値。名前のない番地も足せる。
- **停止の履歴**: 停止ごとの時刻、工程、理由。PLCを再起動しても、ツールを閉じても残る。

PLCの値は変えない。設定の変更はまだできない（次の段階で足す予定）。

## 要るもの

- Python 3.12以上（`python3 --version` で確かめる）
- Docker Compose で動いている代役PLC。設定ファイルの `[core]` に `trace = on` が要る。変えたら `docker compose restart` で反映する。

```ini
[core]
trace = on
```

- 横幅1024px以上の画面のブラウザ（試験は Chromium だけで行っている）

工程、条件、原因の名前は、PLCのプログラムが登録したものを出す。登録のしかたは [Reporting from a program](../README.md#reporting-from-a-program) にある。登録がなければ「停止診断なし」と出て、信号の値だけが見える。

## 起動と終了

1. 入れる。このリポジトリのフォルダで行う。

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install ./webtool
   ```

2. 設備フォルダを指定して起動する。設備フォルダは、次の `plc-tool.toml` を置いたフォルダ。

   ```bash
   .venv/bin/python -m softplc_tool machines/line1
   ```

3. 表示された <http://127.0.0.1:8100/> をブラウザで開く。ポートがほかで使われていれば、番号を変える。

   ```bash
   .venv/bin/python -m softplc_tool --port 8200 machines/line1
   ```

終わるときは、起動した端末で `Ctrl+C` を押す。ツールを閉じても、PLCは動き続ける。ツールはPLCを起動も停止もしない。

**開けるのは、ツールを動かしているPCからだけ。** 利用者を確かめる仕組みがないので、ほかのPCから開く設定は作っていない。

## `plc-tool.toml` の書き方

設備フォルダに置く。UTF-8で書く。

```toml
version = 1
name = "1号ライン"
compose_dir = "../.."
service = "softplc"
settings = "softplc.conf"
devices = "scanner-devices.conf"
signals = "signals.json"
```

| キー | 意味 |
|---|---|
| `version` | いつも `1` |
| `name` | 画面に出す設備の名前 |
| `compose_dir` | `docker compose` を動かすフォルダ（`compose.yml` のある所）。設備フォルダから見た場所で書く |
| `service` | `compose.yml` の中の、PLCのサービス名 |
| `settings`、`devices` | PLCの設定ファイルと機器表。設備フォルダの中に限る。今は読みも書きもしないが、省略できない |
| `signals` | 信号名ファイル。省略できる。省略すると、番地だけで出す |

信号名ファイルは次の形のJSON。`input_bytes` と `output_bytes` は、PLCの `%I` と `%Q` のバイト数。今の値では動いているPLCと、リプレイではその記録のPLCと比べ、違うと名前を使わず番地だけで出す。直したら、ブラウザで読み込み直す。

```json
{
  "version": 1,
  "input_bytes": 32,
  "output_bytes": 32,
  "signals": [
    {"area": "I", "byte": 1, "bit": 0, "name": "SENSOR_A", "desc": "センサA"}
  ]
}
```

## つながらないとき

ツールは自動でつなぎ直し続ける。直したあと、ツールを起動し直さなくてよい。「PLCの記録が見つかりません」と「PLCのスキャンが止まっています」の間は、変化を待ちながら、約1分ごとにつなぎ直す。

| 画面の表示 | すること |
|---|---|
| PLCにつないでいます、PLCにつなぎ直しています | 待つ。何秒も続くときや、くり返し出るときは、出ている詳しい理由と、`docker compose ps` でPLCの状態を見る |
| 更新が止まっています | 新しい値が1秒以上来ていない。灰色の値は今の値ではない。続くなら、ほかの表示を見る |
| PLCは停止しています | `docker compose up -d` で起動する |
| PLCが起動できず、再起動を繰り返しています | `docker compose logs --tail 20 softplc` で理由を見る。設定ファイルの誤りが多い |
| PLCの記録が見つかりません | 起動の途中なら待つ。続くなら、`[core]` に `trace = on` を足して `docker compose restart` |
| PLCの版が古く、記録を読む道具が入っていません | `docker compose up -d --build` でイメージを作り直す |
| ツールとPLCの版が合いません | 同じ。ツールも、同じ版のリポジトリから入れ直す |
| PLCのスキャンが止まっています | コンテナは動いているが、PLCがスキャンしていない。PLCのログを見る |
| PLCの記録を読めません | 出ている詳しい理由を見る |
| Dockerを使えません | Dockerが動いているかを、出ている詳しい理由で確かめる |
| docker コマンドが見つかりません | Docker を入れる。入っていれば、ツールを起動した端末で `docker` が動くかを確かめる |
| ツールとの通信が切れています | ツールが終わっている。起動し直す。ページはそのままでよい |
| 入力の値は信用できない | つながってはいるが、リモートI/Oか通信プロセスが切れている。入力は切れる前の値のことがある |

`softplc` は `plc-tool.toml` の `service` の名前に読み替える。コマンドは `compose_dir` のフォルダで動かす。

## リプレイの時刻

PCがスリープしたり時計が直されたりすると、PLCの時計と時刻の関係が変わる。その前後の行のどちらの時刻が正しいかわからない所では、「時刻は不明」と出す。「停止の ○秒前」は、PLCの時計で数えるので変わらない。PLCを起動してからPCがスリープしたことがあると、ツールを閉じていた間の停止では、止まる前の時刻が不明になる。

## 停止の記録の保存先

停止するたびに、10秒前から5秒後までの記録を1つのファイルに保存する。

- **場所**: ホームフォルダの `.softplc-tool/<設備>/stops/`。`<設備>` は、設備フォルダの名前に、場所から決まる8文字を付けたもの。設備フォルダを移すと、別の設備として新しく始まる。
- **数**: 設備ごとに200件。超えると古いものから消える。1件は、およそ0.3 MB以下。
- **消し方**: 停止の履歴の「消す」か「すべて消す」。フォルダを手で消してもよい。PLCにまだ残っている停止は、次にツールを開いたときに、また保存される。
- **ツールを閉じていた間の停止**: PLCを再起動する前にツールを開けば、PLCに残っている直近32回までを保存する。

ツールが書き込むのは、この場所だけ。別の場所にするには、環境変数 `SOFTPLC_TOOL_HOME` で指定する。

```bash
SOFTPLC_TOOL_HOME=$HOME/plc-records .venv/bin/python -m softplc_tool machines/line1
```

## 試験

```bash
.venv/bin/python -m pip install -e './webtool[dev]'
.venv/bin/ruff check webtool
.venv/bin/pytest webtool
SOFTPLC_BUILD_DIR="$PWD/build" .venv/bin/pytest webtool -m plc
.venv/bin/pytest webtool -m docker
```

`-m plc` には、Linuxで作ったPLC本体（[Build](../README.md#build)）が要る。PLCの変化が画面に出るまでの時間も測る。`-m docker` には、Docker と、`docker/Dockerfile.softplc` から作ったイメージ `softplc/all-in-one:ci` が要る。画面の試験に使う Chromium の入れ方は、[CIの設定](../.github/workflows/ci.yml) にある。
