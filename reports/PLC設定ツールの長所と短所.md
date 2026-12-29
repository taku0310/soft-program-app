# PLCの設定ができ、デバッグしやすいツールを作るための調査

各社のツールで使いやすさにつながっているのは、**異常から原因の場所まで案内すること、止まった前後を後から見られること、手元と実機の差を一覧で示すこと**です。使いづらい点は、**動作の重さ、強制の消し忘れ、設定の二度入力や書き漏れ**です。一方、「条件がそろわず動かない」理由は、多くの場合いまも人がラダーを逆にたどって調べています。自作ツールは、**設定とデバッグの両方**を目的とします。設定では、保存した値と動いている値の違いを見せ、安全に反映できることが要点です。デバッグでは、**「今の工程・待っている条件・経過時間」と「止まった瞬間の条件」を1画面で見せること**が要点です。デバッグの画面はWeb側だけでは作れず、CのPLCプログラムが工程番号と条件を1つずつ外へ出す必要があります。ただし根拠は強くありません。事実の大半は検索結果の要約に基づき、元のページは読めていません。

## 根拠の強さ：本文を読めたのはGitHubの資料だけ

各項目に、次の印を付けます。調査日は2026年12月29日です。

| 印 | 意味 | 主な対象 |
|---|---|---|
| 【本文】 | ページやソースコードを読んだ | OpenPLC、FUXA、ctrlXのSDK、CellProof（すべてGitHub） |
| 【要約】 | 検索結果の要約だけで確認し、元ページは未読 | キーエンス、三菱、オムロン、Siemens、Rockwell、CODESYSなど |
| 【自分のコード】 | このリポジトリのファイルを読んだ | 自作のソフトPLC |

**商用PLCツールの記述は、ctrlXのSDK文書を除き、すべて【要約】です。** 使いやすい点の多くはメーカー自身の説明で、利用者の評価は確認できていません。利用者の意見は1項目あたり1〜3人程度が多く、投稿日や版が分からないものも多くあります。「多くの利用者がそう言う」という意味ではなく、起こりうる問題の例として読んでください。GitHubのissueは、性質上、不満に偏ります。【要約】の内容を仕様の根拠にする場合は、先に元の資料を確認してください。

## 採り入れたい点と避けたい点

右端の列は設計への提案であり、事実ではありません。

### 採り入れたい点

| 製品 | 使いやすい点（根拠） | 設計への提案 |
|---|---|---|
| KV STUDIO | アラームの説明から、異常が起きた行まで順にたどれる。利用者1人、2021年頃と推定（[利用者ブログ](https://iwashi-ocean.com/kv8000-kansou1/)）【要約】 | 停止の表示に、意味、対処、該当する工程と条件を添える |
| KV STUDIO | トリガ前後の変化をラダーと一緒に記録し、再生できる（[キーエンス](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)）【要約】 | 映像のような再生より先に、停止前後の短い記録を残す |
| Siemens ProDiag / GRAPH | 異常が起きた時の値と現在値を切り替えて見られる（[Siemens](https://support.industry.siemens.com/cs/attachments/109740151/109740151_ProDiag_PLC_DOC_V60_en.pdf)、該当ページは推定）【要約】 | 「停止した瞬間」と「今」を2列で並べる |
| Rockwell P_Intlk | 停止条件ごとの状態と、最初に成立した条件を示す。同じスキャンで複数成立すれば、すべてを最初とする（[Rockwell](https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/syslib-rm004_-en-e.pdf)）【要約】 | 最初の条件を残す。順序が分からなければ「同時」と表示する |
| Sysmac Studio | PCとCPUの差を一覧で示し、まとめて転送する（[オムロン](https://www.fa.omron.co.jp/data_pdf/cat/sysmac_studio_ds_j_18_42.pdf?id=3077)）【要約】 | 保存前に差分を見せる |
| TIA Portal | 一致、相違、片側だけに加え、「判定できない」も区別する（[Siemens](https://docs.tia.siemens.cloud/r/en-us/v20/editing-project-data/comparing-project-data/using-the-compare-editor/overview-of-the-compare-editor)）【要約】 | 分からない状態を「一致」に見せない |
| Rockwell 5580のWebページ | 概要、故障、通信、タスク負荷、モジュールに絞った読み取り専用（[Rockwell](https://www.rockwellautomation.com/en-id/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/troubleshoot-the-controller/controller-webpages.html)）【要約】 | 小さな監視画面の構成の手本にする |

### 避けたい点

| 製品 | 使いづらい点（根拠） | 設計への提案 |
|---|---|---|
| GX Works3 | 入力や置換が遅れ、モニタ中は全体が鈍い（[利用者1人の投稿](https://detail.chiebukuro.yahoo.co.jp/qa/question_detail/q11255668751)、日付と版は不明）【要約】 | 見えている値だけを更新する |
| FUXA | 数百〜数千タグで負荷が急増。25件表示でも全件を取得しているためと利用者は分析（[issue #1549](https://github.com/frangoteam/FUXA/issues/1549)）【本文】 | 一覧はサーバー側でページに分ける |
| 三菱 iQ-RのEtherNet/IP | 機器登録は別ツールで、IPアドレスも再入力する（[利用者ブログ](https://soup01.com/en/2022/03/20/mitsubishiusing-rj71eip91-in-iq-r-to-comigrate-the-eip-network/)、2022年）【要約】 | 同じ値を二度入力させず、設定の入口を1つにする |
| Studio 5000 | 機器のリビジョンが実機と合わず不通。実機の値は別ツールで調べた（[フォーラム](https://www.plctalk.net/forums/threads/stratix-5700-vs-studio-5000.138924/)）【要約】 | 設定値と実機の値を横に並べる |
| Rockwellの強制 | 強制はPCを外してもコントローラに残る（[Rockwell](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)）【要約】 | 強制の有無と件数を常に示す。ツールへの搭載は急がない |
| OpenPLC v3 | 更新に1回失敗すると、古い値を表示したまま止まる作り（[pages.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/pages.py)）【本文】 | 再試行を続け、値を灰色にして最終更新時刻を出す |
| OpenPLC v3 | 閉じたネットワークでログイン画面から進まない（[issue #235](https://github.com/thiagoralves/OpenPLC_v3/issues/235)、原因は未確定）【本文】 | 画面の部品をすべてコンテナに入れ、外部を参照しない |
| OpenPLC Editor v4 | 実機とつながっている画面か、見分けにくい（[issue #536](https://github.com/Autonomy-Logic/openplc-editor/issues/536)）【本文】 | 接続中、切断、再生中を文字でも大きく示す |

## 停止理由は、PLCプログラムが条件を出して初めて見せられる

既存ツールには差があります。CPU自体の異常は、エラーコードや履歴から調べられます（例：[三菱](https://qiita.com/firesign2023/items/6bc83fb56866581a935f)、[オムロン](https://faq.fa.omron.co.jp/tech/s/article/faq05929)、[Siemens](https://support.industry.siemens.com/cs/attachments/68011497/68011497_S7-1500_Diagnose_DOKU_v20_en.pdf)）【要約】。しかし機械の動作条件がそろわない場合は、動かない出力から上流へ人がたどるのが、紹介されている基本の手順です（[plckouza](https://plckouza.com/st2/st2_1_5.html)）【要約】。クロスリファレンスの一覧を見ただけでは原因は分からない、という指摘もあります（[denkicontrol](https://denkicontrol.com/articles/gx-works3-cross-reference-basic.html)）【要約】。

ソフトPLCに近い先例はCODESYSのSFCです。現在の工程名、時間切れの有無、時間切れになった工程名を変数として出します。ただし、宣言と制限時間の設定が前提です（[CODESYS](https://content.helpme-codesys.com/en/CODESYS%20SFC/_cds_sfc_sfc_flags.html)）【要約】。Siemensの「異常時の値」も、PLC側で取得を有効にしなければ残りません（[Siemensフォーラム](https://support.industry.siemens.com/tf/ww/en/posts/tia-v15-simple-sample-prodiag-criteria-analysis-in-hmi/182515)）【要約】。どちらも、表示側だけでは停止理由を作れないことを示しています。条件を1つの「準備完了」にまとめると、何が妨げているか分からなくなるという実務記事もあります（[nex-control](https://nex-control.com/en/knowledge/diagnostyka-awarii-plc)、該当ページは推定）【要約】。

ここからは推論です。自作PLCのプログラムはCなので、ツールが式を自動で読み解くより、**プログラムが工程と条件を登録する小さなAPIを用意する方が確実**です。出す情報の候補は、工程番号と名称、工程に入った時刻、制限時間、条件ごとの名前・期待値・現在値です。現在の見本プログラムはラッチとタイマーで動き、工程番号を持ちません（[demo_program.c](../examples/demo_program.c)）【自分のコード】。そのため、画面より先にこのAPIを決める必要があります。

画面の先頭は、次のような形を想定しています（架空の例）。

```text
自動運転 / 工程30 クランプ閉待ち / 12.4秒経過（制限5秒）→ 時間超過

  条件              必要   停止した瞬間   今
  クランプ閉LS      ON     OFF            OFF   ← 未成立
  非常停止 正常     ON     ON             ON
```

この画面では、「正常な待ち」「時間超過」「異常停止」「人の操作による停止」を分けることを勧めます。「どれか1つ成立すればよい」条件は、すべて必要な条件とは別の書き方にします。また、最初に崩れた条件は「最初に観測したもの」であり、物理的な原因の証明ではありません。

停止した瞬間の値と発生順は、**PLCのスキャン内で保存する必要があります**。Web画面が一定間隔で値を取りに行く方式では、その間の短い変化を取りこぼすためです。CellProofには、スキャンごとの状態を記録し、1スキャン戻して比べる例があります（[CellProof](https://github.com/nazeeh111/CellProof)）【本文】。仮想試運転では、入力の列、初期状態、プログラムの版も残せば、同じ停止を再現しやすくなります。

## 設定画面では「保存した値」と「動いている値」を分ける

このPLCは設定ファイルを起動時に一度だけ読みます。そのため、保存しただけでは動作は変わりません。PLCnextにも、「適用して再起動」を押した後に変更が有効になる例があります（[Makers Blog](https://www.plcnext-community.net/makersblog/how-to-configure-the-opc-ua-client-on-a-plcnext-control-device/)）【要約】。ctrlXは、作業中の設定と保存済みの設定を分け、読み込みと検証の後に有効化し、失敗すれば運転状態を変えずに中止します（[persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)）【本文】。

提案は、**「検証→差分確認→旧版の保存→書き込み→再起動→状態の再確認」**という流れです。「保存済み・未反映」は常に表示します。起動命令が成功しただけで「運転中」とはせず、状態を確かめてから表示します。OpenPLC v4の文書も、起動の応答後に状態を確認するよう求めています（[API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)）【本文】。

リポジトリを読むと、自作PLCに固有の注意点が3つあります【自分のコード】。

| 今の作り | 起こりうる問題 | 提案 |
|---|---|---|
| 環境変数が設定ファイルより優先される（[softplc.conf](../examples/config/softplc.conf)） | 画面でINIを直しても、値が変わらない | 有効な値と、その出どころを並べる。`--show-config`の情報を利用する |
| 機器表の並び順で`%I`と`%Q`の位置が決まる（[scanner-devices.conf](../examples/config/scanner-devices.conf)） | 行の追加や並べ替えで、後ろの機器の番地がずれる | 保存前に、番地が変わる機器を一覧で示す |
| 見本の構成では、設定ファイルが読み取り専用で渡される（[docker-compose.single.yml](../docker/docker-compose.single.yml)） | このままでは、PLCコンテナ内の画面から保存できない | 誰が書き込み、誰が再起動するかを先に決める |

INIファイルは唯一の正本とし、データベースに写しを持たない案を勧めます。画面とGitの両方から編集するなら、保存前にファイルが変わっていないかを確かめ、コメントと並び順も保ちます。この**同時編集をうまく扱う製品は見つからず、ここは推論だけ**です。

## Webの処理でスキャンを待たせない

OpenPLC v4は、Web側とPLC実行側を別プロセスに分けています（[README](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/README.md)）【本文】。強制の書き込みもその場では行わず、待ち行列に入れて、タスクが動いていない間に反映します（[debug_handler.c](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/core/src/plc_app/debug_handler.c)）【本文】。自作でもWeb側を別プロセスにし、スキャンの終わりに作った値の写しだけを読む形が候補です。更新間隔は200〜500ミリ秒程度から試せます。「写し」方式と間隔は推論なので、スキャン時間への影響を測って決めてください。

監視だけの軽い画面を求める声は、ほかにもあります。OpenPLC v4では、利用者が軽量な読み取り専用の監視ページを求めました（[issue #197](https://github.com/Autonomy-Logic/openplc-runtime/issues/197)）【本文】。開発元は、Web画面を提供する意図はないとして見送っています（[回答](https://github.com/Autonomy-Logic/openplc-runtime/issues/197#issuecomment-6045760333)）【本文】。要望は1件なので、需要の大きさまでは分かりません。

強制は、すでにある仮想リモートI/Oパネルに任せるのが自然です。PLC側の強制は、型だけ予約して未実装です（[ADR 0006](../docs/adr/0006-point-overrides-reserved.md)）【自分のコード】。両方に付けると、どちらが値を変えたのか分かりにくくなります。ただし停止理由の画面では、パネルで上書き中の入力に印が欲しいところです。そのためには、パネルからPLCツールへ上書き情報を渡す方法が要ります。

## 情報の食い違いと、分からなかったこと

次の表の内容は、資料の間で一致しません。設計の前提にしないでください。

| 項目 | 食い違い | この報告での扱い |
|---|---|---|
| TIA PortalとStudio 5000の優劣 | Studio 5000の操作感を推す意見（[例](https://www.plctalk.net/qanda/showthread.php?p=920940)）と、TIAを推す意見（[例](https://www.plctalk.net/forums/threads/what-are-the-most-commonly-used-plcs-today.118703/)）がある【要約】 | 優劣は決めない |
| 重さの原因 | ソフトが重いという声と、PCの交換で快適になったという報告がある（[Sysmac Studioの例](https://plc-memo.com/difference/)）【要約】 | 軽さは重視するが、製品の順位は付けない |
| S7-1500の強制 | 電源を切っても残るという説明は第三者記事だけ（[tryplc](https://tryplc.com/learn/st/testing-and-debugging)）。知らせるランプも、保守用の表示とする[Siemensの説明書](https://cache.industry.siemens.com/dl/files/914/59191914/att_915307/v1/s71500_cpu1516_3_pn_dp_manual_en-US_en-US.pdf)と、専用ランプとする[第三者記事](https://industrialmonitordirect.com/blogs/knowledgebase/siemens-tia-portal-force-table-how-to-force-plc-tags)で異なる【要約】 | 事実として採用しない |
| TIAの比較表示の色 | 青や橙の意味が記事で異なる（[例1](https://plccode.ai/how-to-compare-two-programs-in-tia-portal)、[例2](https://industrialmonitordirect.com/blogs/knowledgebase/tia-portal-s7-1200-fixing-offlineonline-configuration-mismatch)）【要約】 | 自作では色に必ず文字を添える |

調査の空白もあります。RedditのPLC掲示板は対象にできませんでした。ProDiagや三菱のシステムレコーダを実際に使った人の評価、各社を「停止原因の見つけやすさ」で直接比べた記事も見つかっていません。CODESYSのコンテナ版の管理画面も未確認です。監視がスキャンに与える影響を独立に測った資料もありませんでした。

## まとめ：設定とデバッグの両方で、先に決めること

商用ツールとの差は、機能の数ではなく、停止理由までの近さで付けられます。仮想I/Oパネルが「信号の値」を見せ、このツールが「PLCがその信号をどう使って止まっているか」を見せれば、役割は重なりません。

設計を進める前に、次の3つを決めることを勧めます。

1. **工程と条件をCプログラムに登録してもらえるか。** できなければ、デバッグ画面で停止理由を示せません。
2. **設定をどこまで画面から変えるか。** 書き込みと再起動の担当も決めます。
3. **パネルの上書き情報をPLCツールに渡すか。** 渡さなければ、上書きによる停止とプログラムによる停止を区別できません。

まず工程が1本だけの小さなプログラムで試し、わざと条件を1つ外して、画面だけで理由が分かるかを確かめるのが安全な始め方です。
