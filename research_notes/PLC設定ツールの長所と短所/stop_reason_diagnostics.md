# 停止・待ちの理由を技術者に示す方式（停止理由診断）

調査日: 2026-12-29（UTC）。

**確認レベルの表記**
- 【ページ確認】= ページを取得して読んだ（取得ツールの抽出結果。原文の逐語照合ではない）。今回は GitHub の1件だけ。
- 【検索要約】= 検索ツールの要約だけで確認した。原文は未読。**引用文として扱わないこと**。数値と条件は採用前に原典確認が必要。
- 【検索要約・頁推定】= 検索要約が、どの結果ページの記述かを明示していない。URL は結果一覧から最も該当しそうなもの。
- Siemens、Rockwell、Keyence、control.com のページ取得は、環境のネットワーク制限（ENOTFOUND）で失敗した。
- Inferences は出典のある事実ではなく、調査者の推論。

## Q1. 工程・シーケンス診断は実際にどう動いているか

### Takeaway
実績のある方式は4つに整理できる。(a) 工程番号と制限時間、(b) 成立していない条件（オペランド）の表示、(c) 異常発生時の値の凍結と最初の原因の保持、(d) 全デバイスの前後記録と再生。「異常発生時の値」と「現在値」を分けて見せる点が Siemens の要点で、復旧後に現在値だけを見ると原因が消えている問題に対応している。

### Cited Findings

**Siemens ProDiag / GRAPH**
- ProDiag の監視種別は、オペランド、インターロック、アクション、リアクション、ポジションなど。【検索要約】 — [Siemens ProDiag PLC DOC V2](https://cache.industry.siemens.com/dl/files/151/109740151/att_1317989/v2/109740151_ProDiagPLC_DOC_V2_en.pdf)
- クライテリア分析（criteria analysis）の表示部品は、選んだ ProDiag アラームまたは GRAPH シーケンスについて、異常に関わるオペランドを表示する。【検索要約・頁推定】 — [ProDiag WinCC V8.0 DOC V60](https://cache.industry.siemens.com/dl/files/151/109740151/att_1154803/v2/109740151_ProDiag_WinCCV8_DOC_V60_en.pdf)
- 初期値取得（initial value acquisition）は、異常が発生した時点のオペランド値を PLC が記録する。PLC コード表示では「初期値表示」（異常時の値）と「現在値表示」をボタンで切り替える。【検索要約・頁推定】 — [ProDiag PLC DOC V60](https://support.industry.siemens.com/cs/attachments/109740151/109740151_ProDiag_PLC_DOC_V60_en.pdf)
- 初期値取得は ProDiag または GRAPH のファンクションブロックの属性で有効にする（ProDiag はブロック V2.0 での手順例）。【検索要約】 — [Siemens フォーラム TIA V15 の例](https://support.industry.siemens.com/tf/ww/en/posts/tia-v15-simple-sample-prodiag-criteria-analysis-in-hmi/182515)
- 初期値取得は GRAPH ブロック V6.0 以降が対象。対応命令は LAD/FBD について一覧化されている。つまり任意のコードで使えるわけではない。【検索要約】 — [TIA Portal V18 UPD3 Readme 10/2023](https://cache.industry.siemens.com/dl/files/218/109817218/att_1156057/v1/ReadMe_TIA_V18_UPD3_enUS.pdf)
- 初期値取得が無効、または値が取得されていない場合、GRAPH 概要にクライテリア分析の情報は出ない。【検索要約・頁推定】 — [ProDiag HMI DOC V2 (WinCC Unified)](https://support.industry.siemens.com/cs/attachments/109740151/109740151_ProDiagHMI_DOC_V2_en.pdf)
- 上限は、ProDiag FB（V2.0 以降）1個あたり監視 1000 件、1プロジェクトあたり ProDiag FB 100 個。PLC データ型に対する監視は「オペランド」種別のみ。【検索要約・頁推定】 — [ProDiag DOC V50](https://cache.industry.siemens.com/dl/files/151/109740151/att_1112905/v1/109740151_ProDiag_DOC_V50_en.pdf)
- GRAPH では「インターロック」と「監視（supervision）」の意味が異なる。インターロック不成立は "C" 付きアクションを止めるだけで、ステップの進行は止めず、確認操作も不要。監視異常は条件成立でステップが進まなくなり、確認操作が必要。最大監視時間（T_MAX）と比べる監視もできる。【検索要約】 — [Siemens GRAPH in TIA Portal V15 V1.0](https://cache.industry.siemens.com/dl/files/822/109759822/att_963255/v3/109759822_GRAPH_TIAPortal_V15_V1.0_en.pdf)
  - 矛盾: 第三者サイトは「インターロックがシーケンスの起動を妨げる」と説明している。Siemens 側の説明を優先すべき。【検索要約】 — [engineeringservice.net](https://engineeringservice.net/knowledge/siemens-s7-graph-sequential-control)

**CODESYS 系 SFC（ソフト PLC に最も近い先例）**
- 暗黙変数: `SFCCurrentStep`（活性ステップ名の文字列、時間監視と無関係に使える）、`SFCError`（時間超過）、`SFCErrorStep`（超過したステップ名）、`SFCErrorPOU`（超過した POU 名）、`SFCEnableLimit`（宣言した場合、TRUE でないと時間超過を無視する）。【検索要約】 — [CODESYS SFC Flags](https://content.helpme-codesys.com/en/CODESYS%20SFC/_cds_sfc_sfc_flags.html)、[ABB 版](https://help.plc.abb.com/_cds_sfc_flags_1.html)
- `SFCErrorAnalyzation` は、SFCError を TRUE にした式の変数を文字列で列挙する。内部で式解析（AnalyzeExpression）を使う。【検索要約】 — [Beckhoff TwinCAT 3 SFC Flags](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/2528384651.html)
  - ライブラリ名と関数名は資料間で食い違う（Analyzation、Tc2_System、TcSystem.Lib）。【検索要約】 — [TwinCAT 2 SFC Editor](https://infosys.beckhoff.com/content/1033/tcplccontrol/925313675.html)
- `SFCError` を宣言しないと、`SFCErrorStep` などの関連フラグは働かない。【検索要約】 — [CODESYS SFC Flags](https://content.helpme-codesys.com/en/CODESYS%20SFC/_cds_sfc_sfc_flags.html)

**Rockwell SFC / Automatic Diagnostics**
- SFC ステップのタグは、X（実行中）、T（経過時間）、PRE（設定時間）、DN（T が PRE に到達）、AlarmEn、AlarmHi（長すぎ）、AlarmLow（短すぎ）、LimitHi/LimitLow を持つ。「遅すぎ」だけでなく「早すぎ」も検出対象。【検索要約、2002 年の資料に基づく】 — [SFC Presentation](https://www.scribd.com/presentation/136974729/SFC-Presentation)
  - 矛盾: 別サイトは DN を「1スキャンだけ真」と説明している。【検索要約】 — [industrialmonitordirect](https://industrialmonitordirect.com/blogs/knowledgebase/rslogix-5000-tag-syntax-decoding-dn-bits-in-sfc-transitions)
- Automatic Diagnostics はファームウェア 33 以降の 5380/5480/5580/5590 系が対象。対応デバイスでは既定で有効。Module Properties の Connection タブでデバイスごとに切り替える。【検索要約】 — [Studio 5000 v37 ヘルプ](https://www.rockwellautomation.com/en-ua/docs/studio-5000-logix-designer/37-00/contents-ditamap/studio-5000-logix-designer/module-properties-dialog-boxes/enable-and-disable-device-automatic-diagnostics.html)
- I/O ツリーの全デバイスについて診断を自動生成し、デバイスの追加や削除に追従する。【検索要約】 — [Studio 5000 V33 顧客向け資料](https://belorg.by/wp-content/uploads/2020/09/Studio-5000-Logix-Designer-Version-33-Customer-Presentation.pdf)
- 限界: アラームのバッファが満杯になると、新しい情報の方が捨てられる（ログには残る）。【検索要約・頁推定】 — [FTAE Configuration Guide](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/ftae-rm001_-en-e.pdf)

**ファーストアウトとインターロック／起動条件の表示**
- Rockwell P_Intlk: 正常状態から最初に成立した条件をファーストアウトとする。**同じスキャンで複数成立した場合は、全部をファーストアウトとする**。状態は INT のビット列 `Sts_FirstOut`。ラッチとファーストアウトの状態は電源断と RUN/PROGRAM 切替を越えて保持する。【検索要約】 — [P_Intlk リファレンス syslib-rm004](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm004_-en-e.pdf)
- 画面は条件ごとの状態、バイパス中かどうか、全体の成立状態を並べて表示する。【検索要約】 — [同上](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm004_-en-e.pdf)
- 「動作中の機器を止める条件」（P_Intlk）と「起動時だけ必要な条件」（P_Perm）は、別の部品として分ける。【検索要約】 — [P_Perm リファレンス syslib-rm007](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm007_-en-e.pdf)

**Keyence 運転記録（ドライブレコーダ）**
- 公式説明では、全デバイスの変化を毎スキャン記録し、ラダーと合わせて保存する。【検索要約】 — [Keyence KV-8000](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/index_pr.jsp)
- 設定項目は保存トリガ、トリガ前後の時間、記録対象（デバイス、カメラ画像、タッチパネル操作履歴など）。方式はトリガ前後記録とサイクル記録。【検索要約・頁推定】 — [denkisekkeijin.com](https://denkisekkeijin.com/keyence_plc/kv_8000/kv8000_drive_recorder/)
- KV STUDIO のリプレイモードはスライダーで時刻を動かし、1スキャンごとに確認できる。【検索要約・頁推定】 — [momomo-97.com](https://momomo-97.com/how-to-check-the-kv-studio-operation-record-drive-recorder-file/)。専用ビューア KV REPLAY VIEWER もある。【検索要約】 — [Keyence FAQ](https://www.keyence.co.jp/support/user/controls/faq/answer.jsp?faq_id=2769)
- 「リレーションマッピング」はラダーを自動解析して関連デバイスをツリー化し、選ぶと関連ラダーを抜き出す。【検索要約】 — [Keyence KV-8000](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)、[Keyence 米国](https://www.keyence.com/landing/controls/lp_machine-operation-recorder_01133843.jsp)
- 「いつもと違う動きのビット」の自動抽出は別売ユニット KV-XD02 との組合せ。【検索要約・頁推定】 — [Keyence KV-8000](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)
- 限界（個人ブログの測定・体感値）: 変化点記録のため、保存できる長さは動作量で変わる（停止中約2時間、稼働中約10分の例）。2009 ワードの記録でスキャンが 0.104 ms 増えた例。対象を絞ると軽くなる。公式の上限値は未確認。【検索要約・頁推定】 — [niwakafa.com 2023-02-12](https://www.niwakafa.com/entry/2023/02/12/%E3%80%90%E4%B8%8A%E7%B4%9A%E7%B7%A8%E3%80%91%E3%82%AD%E3%83%BC%E3%82%A8%E3%83%B3%E3%82%B9KV-8000_%E3%83%89%E3%83%A9%E3%82%A4%E3%83%96%E3%83%AC%E3%82%B3%E3%83%BC%E3%83%80%E3%83%BC%EF%BC%88%E3%83%89%E3%83%A9)、[syukumemo.com](https://syukumemo.com/kv-8000-driverecorder/)

**三菱 MELSEC iQ-R システムレコーダ**
- レコーダユニット RD81RC96 は、トリガ前後の全デバイス／ラベルを毎スキャン、タイムスタンプ付きで自動収集する。【検索要約】 — [三菱電機 レコーダ／カメラレコーダ](https://www.mitsubishielectric.co.jp/fa/products/cnt/plcr/pmerit/it_connect/recorder.html)
- トラブルを示す条件を**事前に設定**する必要がある。トリガ ON 時に CPU のイベント履歴と外部機器からの操作履歴も自動で記録する。【検索要約】 — [三菱電機ソフトウエア 技術レポート](https://www.mesw.co.jp/technology/archives/techlib-msw_35_01.html)
- 前後の保存時間は 1～86400 秒の範囲。【検索要約・頁推定】 — [システムレコーダ導入ガイド](https://www.mitsubishielectric.co.jp/fa/document/techlib/plcr/bcn-89999-8407/bcn899998407a.pdf)
- 対象を絞るとスキャンタイムへの影響を小さくできる。【検索要約・頁推定】 — [まるごと記録](https://www.mitsubishielectric.co.jp/fa/products/cnt/plcr/pmerit/sysrecorder/recording.html)

**Omron NJ/NX**
- `SetAlarm` 命令でユーザー定義異常、`SetInfo` で情報イベントを発生させる。表示内容は Sysmac Studio のイベント設定テーブルで管理する。【検索要約】 — [命令リファレンス W502](https://files.omron.eu/downloads/latest/manual/en/w502_nj_nx-series_instructions_reference_manual_en.pdf?v=3)
- イベントログは CPU ユニット等に保存する。NX102/NX1P2 は不揮発メモリ、NX701 は電池保持メモリ。【検索要約】 — [トラブルシューティングマニュアル W503](https://files.omron.eu/downloads/latest/manual/en/w503_nj_nx-series_troubleshooting_manual_users_manual_en.pdf)
- データトレースはトリガ条件の前後を記録できる。【検索要約】 — [Sysmac Studio データシート](https://www.ia.omron.com/data_pdf/cat/sysmac_studio_ds_e_18_25_csm1000603.pdf)

**実務記事と研究**
- 推奨例: ステートごとにタイマーを1つ持ち、入場時にリセットする。時間切れなら故障ステートへ移り、どのステートで切れたかを残す。文言は「シーケンス異常」ではなく「入口弁が開くのを待って時間切れ」のようにする。HMI にはステート番号と名称を出す。【検索要約】 — [ladx.ai](https://ladx.ai/resources/plc-state-machine-pattern)
- 条件を1つの「準備完了」ビットにまとめると、どの条件が遷移を妨げているか分からない。原因を調べずに監視時間を延ばすと、機器の問題を隠すおそれがある。リセット前にメッセージ、時刻、工程を記録する。【検索要約・頁推定】 — [nex-control.com](https://nex-control.com/en/knowledge/diagnostyka-awarii-plc)
- 手作業の原因追跡は、症状の出力から始めて偽の接点を探し、それ自体が出力なら再帰的にさかのぼる手順。これを依存グラフとして自動化する提案もある。【検索要約】 — [plcs.ai](https://www.plcs.ai/blog/plc-fault-codes-hmi-alarms-root-cause)
- 米国特許 5953226 は、コイルが ON しない原因となった最初の要素を回路から探す方式を記載する。複雑な系では、過剰なループを避けるため追跡段数の制限が必要になり得るとしている。【検索要約】 — [US 5953226](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/5953226)

### Inferences
- 画面は「待ち」（正常な条件待ち）、「時間超過」、「異常停止」、「操作による停止」を分けるべき。GRAPH のインターロックと監視、Rockwell の P_Perm と P_Intlk の区別が、同じ分離の先例になる。
- 条件の表示は「今、不成立の条件」と「停止した瞬間に不成立だった条件」の2列が有効。
- 同一スキャンで複数の条件が成立した場合は順序が分からない。1つに決めず「同時」と表示する。
- 式の自動解析は、AND は不成立項を列挙すればよいが、OR は「どれか1つが必要」と別扱いにしないと誤解を招く。否定、エッジ、タイマー、呼び出し先の内部も単純な列挙では説明できない。
- ファーストアウトは「最初に観測した条件」であって、物理的な根本原因の証明ではない。

### Gaps
- ProDiag のサイクルタイムとメモリへの影響、対応命令の全一覧は未確認。
- Rockwell の現行版 SFC タグ名、Omron のプリトリガ件数、Keyence の公式な記録上限は未確認。
- FactoryTalk 側で SFC の遷移条件を自動表示する機能は見つからなかった（存在しないという確認ではない）。
- 三菱 GX Works の SFC 診断は調べていない。

## Q2. 各方式に PLC プログラム／実行環境が出すべき情報

### Takeaway
最小の組は、工程番号と名称、工程に入った時刻、条件ごとの真偽、停止時の値の凍結、発生順（スキャン番号と時刻）。条件が1ビットに集約されていると、どの画面を作っても「なぜ」は出せない。

### Cited Findings
- 活性ステップ名と時間超過ステップ名: CODESYS は暗黙変数で提供する。ただし宣言と制限時間の設定が前提。【検索要約】 — [CODESYS SFC Flags](https://content.helpme-codesys.com/en/CODESYS%20SFC/_cds_sfc_sfc_flags.html)
- 経過時間と上下限: Rockwell の SFC ステップは T、PRE、AlarmHi/AlarmLow を持つ。【検索要約】 — [SFC Presentation](https://www.scribd.com/presentation/136974729/SFC-Presentation)
- 異常時の値の凍結: Siemens では PLC 側で取得を有効にする必要があり、表示側だけでは実現しない。【検索要約】 — [Siemens フォーラム](https://support.industry.siemens.com/tf/ww/en/posts/tia-v15-simple-sample-prodiag-criteria-analysis-in-hmi/182515)
- 条件別ビット、バイパス状態、最初の条件のビット列: P_Intlk。【検索要約】 — [syslib-rm004](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm004_-en-e.pdf)
- 毎スキャンの値とタイムスタンプ、保存トリガ: 三菱レコーダ。【検索要約】 — [三菱電機](https://www.mitsubishielectric.co.jp/fa/products/cnt/plcr/pmerit/it_connect/recorder.html)

### Inferences（方式別の必要情報。上の事実からの整理）

| 方式 | 実行環境／プログラムが出す情報 | 主な限界 |
|---|---|---|
| 現在工程と経過時間 | 工程番号、名称、入場時刻、制限時間 | 「どこで」は分かるが「なぜ」は分からない |
| 不成立条件の一覧 | 遷移条件ごとの真偽、名称、期待値、現在値 | 条件の集約、OR、式解析の範囲外で弱い |
| 停止時の値の凍結 | 停止検出スキャンでの値の一括保存 | 検出が遅れると真の原因が消えている |
| ファーストアウト | 条件ビット列、前スキャン値、ラッチ、リセット | 同一スキャン内の順序は不明 |
| 前後記録と再生 | リングバッファ、スキャン番号、時刻、トリガ、プログラム版 | 容量、スキャン負荷、トリガ設定漏れ |
| イベント履歴 | 発生／復帰、操作、モード変更、強制の変更 | 自作イベントは作成者の実装に依存 |

- Web 画面のポーリングで集めた値では、スキャン間の短い変化と発生順を取りこぼす。発生順の判定と値の凍結は PLC 実行側のスキャン内で行う必要がある。
- 記録には、プログラムの版と変数表の版を付ける。版が違うと再生時の説明が誤る。
- 実時刻に加え、スキャン番号と仮想時間を残すと、シミュレーションの一時停止や速度変更があっても順序を保てる。
- バッファの溢れ方（古い方を捨てるか、新しい方を捨てるか）を決め、欠落は画面に出す。

### Gaps
- 記録容量とスキャン影響の、ソフト PLC での公表値は見つからなかった。

## Q3. アラーム・HMI 指針のうち該当するもの

### Takeaway
「待っている」ことは通常アラームではなく状態表示である。対応が必要なものだけをアラームにし、原因・結果・取るべき行動を添える。連鎖した後続アラームは抑え、最初の原因を目立たせるという考え方に、規格と実装の両方の裏付けがある。

### Cited Findings
- ANSI/ISA-18.2 は、ファーストアウトアラームを「複数アラームの状況で最初のものとロジックが識別したアラーム」と定義し、論理的抑制の手法の例に挙げる。【検索要約、2009 年版】 — [ANSI/ISA-18.2-2009](https://ia800809.us.archive.org/12/items/RP120601/18.2.pdf)
- 共通原因を操作員に知らせたら、後続の関連アラームは抑え、本当の問題から注意をそらさないようにすべきとされる。【検索要約】 — [ISA InTech 2017年9/10月](https://www.isa.org/intech-home/2017/september-october/features/from-managing-to-optimizing-alarms)
- DeltaV にはファーストアウトのグループ機能があり、最初の1件を通知して残りを抑える。例は圧縮機のトリップ。【検索要約】 — [Emerson 2022年10月](https://www.emerson.com/is/content/emerson/en/systems-and-software/deltav-distributed-control-system-dcs/white-papers/documents/advanced-alarming-modules.pdf)
- アラームフラッド（洪水）の目安は、操作員1人あたり10分間に10件超。【検索要約】 — [saromglobal.com](https://www.saromglobal.com/what-is-an-alarm-flood-causes-eemua-191-and-isa-18-2-benchmarks-and-how-to-stop-them/)
- 平常時の目標率は資料で表現が異なる（10分に約1件目標・2件上限、1時間に約6件許容・約12件上限）。数値としてはほぼ同じ。【検索要約・頁推定】 — [railnetops.com](https://railnetops.com/guides/alarm-flood-reduction-rail-control-rooms/)、[processcontrolguide.com](https://processcontrolguide.com/isa-18-2-alarm-management/)
- 合理化（rationalization）では、各アラームの原因、結果、優先度、操作員の行動を文書化する。【検索要約・頁推定】 — [railnetops.com](https://railnetops.com/guides/alarm-flood-reduction-rail-control-rooms/)
- ISA-101 系の解説では、正常時は灰色・低彩度とし、鮮やかな色は異常に限る。規格自体は具体的な色を指定していないという解説もある。【検索要約・頁推定】 — [atlas-ot.com](https://www.atlas-ot.com/blogs/post/human-machine-interface-standards-isa-101-and-high-performance-hmi1)、[processcontrolguide.com](https://processcontrolguide.com/isa-101-hmi-design/)
- 画面階層は レベル1 概要、2 ユニット、3 詳細、4 診断。【検索要約・頁推定】 — [induqora.com](https://www.induqora.com/blog/high-performance-hmi-design-isa-101-guide)

### Inferences
- 停止理由画面はレベル3～4に当たる。上部に「今どこ・何を待っている・何秒」を1行で出し、詳細は下に展開するのが階層の考え方に合う。
- 「待ち」は中立色、「時間超過」と「異常」だけを強調色にする。色だけに頼らず、文字と記号を併用する。
- 仮想試運転では操作員1人あたりの件数指標をそのまま合否に使う意味は薄い。「1つの停止に対して見出しは1つ」という設計目標として使う方が適切。
- 抑えた後続アラームも履歴には残す。消すと診断の証拠を失う。

### Gaps
- ISA-18.2-2016、IEC 62682、EEMUA 191、ISA-101.01-2015 の本文は未読。条文番号と逐語の引用はできない。解説はベンダーやコンサルの記事が中心。
- 「色だけに頼らない」の規格原文は確認できなかった。
- ISA-101 適用による応答時間短縮の数値（30～50% など）は出所不明のため、採用しないこと。

## Q4. 仮想試運転ツールの記録・再生・原因調査

### Takeaway
確認できたのは「状態の保存と復元（スナップショット）」「信号のトレンド／アーカイブ」「故障の注入」。PLC の停止原因をスキャン単位で巻き戻して説明する機能は、今回の範囲では商用ツールの資料から確認できなかった。

### Cited Findings
- SIMIT のスナップショットは現在のシミュレーション状態を保存し、読み込むとその状態に戻る。【検索要約】 — [SIMIT V8.1 マニュアル 12/2014](https://support.industry.siemens.com/cs/attachments/93842565/SIMIT_enUS.pdf?download=true)、[V9.0 SP1 11/2016](https://cache.industry.siemens.com/dl/files/640/109744640/att_908804/v1/SIMIT_enUS_en-US.pdf?download=true)
- 仮想コントローラの状態もスナップショットに含まれ、プロジェクトのアーカイブと一緒に管理される。【検索要約・頁推定】 — [SIMIT V9.0 SP1](https://cache.industry.siemens.com/dl/files/640/109744640/att_908804/v1/SIMIT_enUS_en-US.pdf?download=true)
- SIMIT V11.3 では、FMU でもスナップショットと「backtracks」が使える。String 型変数はアーカイブされない。【検索要約】 — [SIMIT V11.3 Readme 03/2025](https://cache.industry.siemens.com/dl/files/184/109987184/att_1322941/v1/SIMIT_V11.3_Readme.pdf)
- SIMIT にはシミュレーション中の信号を記録するアーカイブとトレンドがある。【検索要約】 — [SIMIT V11.0 SP1 Getting Started](https://www.scribd.com/document/798364489/SIMATIC-PCS-7-V9-1-SP2-SIMIT-Simulation-V11-0-SP1)
- FactoryTalk Logix Echo は、複数コントローラのスナップショットを保存、復元、書き出しできる（.echo-snap）。【検索要約】 — [Logix Echo Getting Results Guide](https://literature.rockwellautomation.com/idc/groups/literature/documents/gr/9310-gr001_-en-p.pdf)
- 復元の副作用: ユーザープロジェクトが消去される、コントローラ時刻がスナップショット時点に変わる、実行中のメッセージ命令がエラーになり得る。第三者要約に基づく。書き出したファイルの改変は検出できない。【検索要約・頁推定】 — [同ガイド 2021年8月版の写し](https://pdf4pro.com/cdn/factorytalk-logix-echo-getting-results-guide-publication-78ffbc.pdf)
- 保存・復元中にエミュレートしたコントローラを再起動／削除すると、協調シミュレーション状態で固まる不具合があり、V3.00 で修正。【検索要約】 — [Rockwell リリースノート](https://compatibility.rockwellautomation.com/GeneratedReleaseNote.aspx?v1=62012)
- Emulate3D はスクリプト経由の Logix I/O 操作で故障を注入できる。【検索要約・頁推定】 — [Rockwell Device Emulation 2024](https://www.rockwellautomation.com/content/dam/rockwell-automation/documents/pdf/events/roklive-emea-2024/digital-engineering-summit/device-emulation.pdf)
- VDMA の仮想試運転ガイドラインは、シミュレーション中の信号のグラフ表示と、故障状況を模擬するための信号への介入に触れている。【検索要約】 — [VDMA ガイドライン](https://www.vdma.eu/c/document_library/get_file?uuid=12b18c33-bb36-4f68-0770-5987b8cbf837&groupId=34570)
- オープンソースの CellProof（構造化テキスト用、シミュレーション専用）は、スキャンごとのコントローラ状態と物理イベントを記録し、1スキャン戻して比較できる。失敗を最小の再現条件まで縮め、ケースをファイルに書き出して再実行できる。例として、1,000 ms 時点の 65 ms の停止で部品を二重に数える不具合を示す。機能安全の評価や実機での検証はしていない。【ページ確認】 — [CellProof](https://github.com/nazeeh111/CellProof)

### Inferences
- 仮想試運転では入力も実行環境も手元にあるため、実機より「同じ条件で再実行」しやすい。記録に入力列、初期状態、プログラム版、乱数の種を含めれば、停止の再現に使える。
- スナップショット（1時点の復元）と記録再生（経過の観察）は別機能として扱うべき。画面上でも「再生中」と「実行中」を明確に分ける。
- 「注入した故障」と「プログラムが原因の停止」を区別して表示しないと、試験者が自分で仕込んだ故障を追いかけることになる。

### Gaps
- S7-PLCSIM Advanced、Process Simulate、Visual Components、FE.screen-sim、iPhysics、WinMOD の記録・再生機能は、有効な資料が得られなかった。「機能が無い」とは結論できない。

## Q5. 強制値（フォース）のリスクと知らせ方

### Takeaway
強制は編集ツールを閉じても残り、忘れると動作説明そのものが誤りになる。「登録されている」と「有効である」を分けて常時表示し、停止理由の条件行にも強制中と付けるのが、ベンダーの仕様に沿った知らせ方である。

### Cited Findings
- Rockwell: プログラミング端末を外しても強制は残る。一時的な手段としてのみ使うよう推奨している。【検索要約】 — [Logix 5000 I/O and Tag Data 1756-PM004](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)
- FORCE LED: 消灯＝強制値なし・無効、**点滅＝強制値はあるが無効、点灯＝I/O 強制が有効**。【検索要約】 — [同上](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)
- 有効化すると、登録済みの強制値が一斉に働き得る。【検索要約、二次資料】 — [industrialmonitordirect](https://industrialmonitordirect.com/blogs/knowledgebase/plc-io-forcing-safety-warnings-and-enabledisable-configuration)
- 強制が1つも登録されていなくても LED が点灯し得るというフォーラム投稿がある。【検索要約・頁推定】 — [plctalk.net](https://www.plctalk.net/forums/threads/how-to-find-forces-in-rslogic-5000.67838/)
- プログラムから GSV 命令で MODULE の ForceStatus を読める。ビット0＝登録あり、ビット1＝有効。ただし **I/O の強制だけで、SFC の強制は示さない**。【検索要約】 — [Rockwell Module object v38](https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/input-output-instructions/access-the-module-object.html)、[1756-PM006 SFC](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm006_-en-p.pdf)
- Siemens S7-1500: 強制は TIA Portal を閉じても電源を切っても残り、有効中は MAINT LED が黄色に点灯する。解除は強制テーブルから行う。【検索要約、二次資料】 — [plctr.com](https://plctr.com/s7-1500-going-online-watch-table/)、[eeworld](https://en.eeworld.com.cn/news/qrs/eic709532.html)
- 強制した入力は非常停止やインターロックを無効にし得る。強制した出力はプログラムの安全ロジックを無視し得る。【検索要約・頁推定】 — [merobix.com](https://www.merobix.com/blog/what-is-forcing-io-in-a-plc)、[industrialmonitordirect](https://industrialmonitordirect.com/blogs/knowledgebase/forcing-plc-outputs-and-inputs-for-fault-finding-safe-procedure)
- 強制中の表示灯は、無視してよいランプではなくアラームとして扱うべきという実務意見がある。【検索要約】 — [merobix.com](https://www.merobix.com/blog/what-is-forcing-io-in-a-plc)
- 作業前に全解除して必要な分だけ入れ直す、すべて記録する、本稼働前に強制ゼロを確認する、という手順が推奨されている。【検索要約・頁推定】 — [industrialmonitordirect](https://industrialmonitordirect.com/blogs/knowledgebase/plc-io-forcing-safety-warnings-and-enabledisable-configuration)
- バイパスも条件ごとに画面へ出す先例がある（P_Intlk）。【検索要約】 — [syslib-rm004](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm004_-en-e.pdf)

### Inferences
- 全画面共通の帯に「強制中 n 件（有効／無効）」を常時表示し、件数から一覧と一括解除へ進めるようにする。
- 条件の一覧では、強制中の信号に「強制値／本来の値」の両方を出す。強制で成立している条件を「正常」とだけ見せない。
- 強制の開始、変更、解除をイベント履歴に残し、停止記録にも停止時の強制一覧を保存する。強制が効いた試験結果は、正規の合格と区別する。
- 接続断、画面を閉じた時、再起動時に強制をどうするか（保持か解除か）を仕様として決め、画面に明記する。商用機の「残る」動作を利用者が想定しない可能性がある。
- 仮想試運転での強制は人に直接の危険を与えにくいが、実機へ接続する場合や、強制を残したまま検証合格とする場合には危険につながる。

### Gaps
- Siemens の一次資料で、MAINT LED と保持の動作を確認できていない。安全 CPU（F-CPU）の扱いも資料が不十分。
- 強制の忘れによる具体的な事故報告や統計は探しておらず、数値は示せない。
