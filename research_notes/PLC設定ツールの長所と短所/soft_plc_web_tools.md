# ソフトPLCのエンジニアリング／監視ツールとブラウザ型PLCツール

**表記**
- 確認方法: **[本文]** = 原文（ページ・ソースコード・issue）を読んだ。**[要約]** = 検索結果の要約だけで、原文は未確認。[要約] の英語断片は検索ツールが示した抜粋で、検証済みの引用ではない。
- 発言者: **V**=ベンダー／開発元、**U**=利用者、**A**=集約サイト・第三者ブログ、**R**=筆者がソースコードを読んで確認。
- 調査日は 2026-12-29。GitHub の内容は同日時点の main/master。日付がない項目は日付不明。
- 本文を読めたのは GitHub 上の資料だけ。codesys.com、beckhoff.com、boschrexroth.com、plcnext-community.net、plctalk.net は環境の通信制限で開けず、reddit.com は検索対象にも指定できなかった。したがって **OpenPLC・FUXA・ctrlX SDK の記述は確度が高く、CODESYS・Beckhoff・PLCnext・Siemens の記述は [要約] 止まり**。

## 1. 各製品はブラウザで何ができるか

### Takeaway
ブラウザに置かれる機能は「状態・ログ・ユーザー・ネットワーク設定・再起動」が中心で、変数の詳細監視とフォースはエンジニアリングツール側に残す製品が多い。OpenPLC は v3 で持っていたWeb画面を v4 で意図的に廃止し、読み取り専用の監視画面の提案も却下した。

### Cited Findings

**早見表**（空欄にせず「未確認」と記す。根拠は表の下の各項目）

| 製品 | 状態 | 変数監視 | 書込み／フォース | 設定変更 | 起動・停止・再起動 | ログ |
|---|---|---|---|---|---|---|
| OpenPLC v3（EOL） | あり | アドレス付き変数だけ | %QX（コイル）の true/false 書込みだけ | あり（DB保存） | 起動・停止あり | あり |
| OpenPLC v4 | Web画面なし（API） | WebSocket（Editor用） | フォースあり（Editor用） | Editor側 | API | API |
| CODESYS WebVisu | 自作画面しだい | 自作画面しだい | 自作画面しだい | 自作画面しだい | 未確認 | 未確認 |
| CODESYS Automation Server | あり | WebVisu経由 | 未確認 | アプリ配布 | 起動・停止あり | あり |
| ctrlX CORE | あり | Data Layer のツリー | 値の変更あり | あり | モード切替あり | Logbook |
| PLCnext WBM | Cockpit | 専用の変数監視ページは未確認（RESTあり） | 未確認（RESTで書込み） | あり | 権限つきで再起動 | Notifications |
| Beckhoff Device Manager | あり | 未確認 | 未確認 | あり（IPC設定） | IPC再起動が必要な場合あり | 未確認 |
| Siemens S7-1500 Webサーバー | あり | ウォッチテーブル | 書込みあり、フォースは未確認 | 未確認 | 未確認 | 診断あり |

**OpenPLC v3**
- v3 は保守終了。"This project has reached End of Life and is no longer maintained." — V [本文] [OpenPLC_v3 README](https://github.com/thiagoralves/OpenPLC_v3/blob/master/README.md)
- Webサーバーのルートは dashboard、programs、modbus（スレーブ装置）、monitoring、hardware、users、settings、runtime_logs、start_plc、stop_plc。プログラムの差し替えからログまで1つのWeb画面で完結していた — R [本文] [webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)
- 監視表の列は Point Name / Type / Location / Write / Value。BOOL はランプ画像、INT/UINT は値域に対する横棒で表示する — R [本文] [webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)
- 監視対象はSTソース中の `AT %...` 付き変数だけ。アドレスのない内部変数は出ない。書込みは %QX のみ — R [本文] [monitoring.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/monitoring.py)

**OpenPLC v4（2026年）**
- "Do not open https://localhost:8443 in a browser - there is no web interface there as there was on the v3 runtime." — V [本文] [openplc-runtime README](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/README.md)
- 利用者が「軽量・読み取り専用の監視ページ」を提案した（2026-09-15）。範囲は認証、ランタイム状態、変数の名前・アドレス・型、現在値。"no variable forcing" "no historical storage" — U [本文] [issue #197](https://github.com/Autonomy-Logic/openplc-runtime/issues/197)
- 開発者は 2026-10-07 に not planned で終了。"Runtime v4 does not provide any webserver. We do not have the intention to provide one." — V [本文] [issue #197 コメント](https://github.com/Autonomy-Logic/openplc-runtime/issues/197#issuecomment-6045760333)（実際には Flask の REST/WebSocket サーバーは動いているので、「Web画面は提供しない」の意味と読むのが自然）
- 状態は EMPTY / INIT / RUNNING / STOPPED / ERROR と「応答なし」を区別する。物理RUN/STOPスイッチの位置 `switchPosition`（run / stop / unknown）も同じAPIで返す — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)
- ログAPIは `id`（この番号以降だけ取得）と `level`（DEBUG〜ERROR）で絞れる — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)
- タスクごとに Scan Time、Cycle Time、Cycle Latency の最小・最大・平均、Overruns（次の予定時刻を過ぎて終わったスキャン数）を記録する — V [本文] [ARCHITECTURE.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/ARCHITECTURE.md)

**CODESYS**
- Automation Server は、開発環境もPLCへのログインもなしに、ブラウザからPLCの起動・停止ができる — V [要約] [Automation Server データシート](https://api-www.codesys.com/fileadmin/user_upload/CODESYS_Group/Ecosystem/Up-to-Date/Releases-Lifecycle/Release-Updates/Datasheets/CODESYS-Automation-_Server_13700-en.pdf)
- PLC一覧に接続状態と、暗号化接続を示す鍵アイコンを出す — V [要約] [View: PLCs](https://content.helpme-codesys.com/en/CODESYS%20Automation%20Server/_cas_view_list_view.html)
- リモートのWebVisuとデバイスログをブラウザから開ける。プロジェクトは版付きで集中保管し、更新を配布できる — V [要約] [Automation Server 製品ページ](https://www.codesys.com/products/automation-server/)

**Bosch Rexroth ctrlX CORE**
- ヘッダーに診断状態が常時出て、未解決のエラーと警告の一覧を開ける。Diagnostics に全診断メッセージの Logbook がある — V [要約] [ctrlX CORE web interface Overview](https://docs.automation.boschrexroth.com/unit/2115449706/ctrlx-core-web-interface-overview/6/en/)
- Data Layer ビューア（Settings 内）で変数の表示と変更ができる。値が動かないときは画面更新が必要という投稿がある — U/V [要約] [ctrlX How-to](https://community.boschrexroth.com/ctrlx-automation-how-tos-qmglrz33/post/set-up-io-link-master-and-io-link-sensor-and-connect-it-to-ctrlx-core-9sP8p2HMsI5dR3K)（検索要約からの対応づけで、出典の対応は不確か）
- ホーム画面は各アプリがウィジェットを提供する方式。"to enable a quick access to information and functionality, without the need to dive into the respective app" — V [本文] [dashboard-widgets.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/dashboard-widgets.md)

**Phoenix Contact PLCnext WBM**
- Diagnostics に Profinet、Local bus、Notifications（FW 2020.3以降）、Integrated UPS（搭載機のみ）。機種とFWで出るページが変わる — V [要約] [WBM アーカイブ](https://www.plcnext-community.net/infocenter_topics/wbm/)
- FW 2025.0 以降は「WBM 2」でページ構成が違う — V [要約] [WBM2 Diagnostics PROFINET](https://www.plcnext-community.net/infocenter/wbm2_diagnostics_profinet/)
- Cockpit ページは全ロールで閲覧できる — V [要約] [Cockpit](https://www.plcnext-community.net/infocenter/wbm/overview_cockpit/)

**Beckhoff**
- Device Manager は `/config` をブラウザで開く。旧イメージはHTTP 80番、新しいものはHTTPS 443番 — V [要約] [Starting the Beckhoff Device Manager](https://infosys.beckhoff.com/content/1033/cx51x0_hw/6436234507.html)
- 専用BIOSが必要なため Beckhoff 製 IPC／組込みPCでしか使えない — V [要約] [Device Manager マニュアル](https://download.beckhoff.com/download/document/ipc/industrial-pc/Beckhoff-Device-Manager_en.pdf)
- PLC変数をブラウザに出すのは別製品の TwinCAT HMI。変数を `PLC1.MAIN.bTest` のような記号名で読む — V [要約] [readSymbol](https://infosys.beckhoff.com/content/1033/te2000_tc3_hmi_engineering/3728941323.html)

**Siemens**
- SIMATIC AX の監視手段は `mon`/`mod`（再配布なしで値を監視・一時変更）とデバッガ `sdb`（ログポイント、変数、コールスタック）。S7-1500 R/H は対象外 — V [要約] [AX Documentation Scope](https://assets.ctfassets.net/17si5cpawjzf/ABgWY9wp3r7VpyFW1Eb7G/b9cba4890252942fe18cb595f68568c7/Product_Documentation_SIMATIC_AX_Logic_Control_Engineering_final.pdf)
- S7-1500 Webサーバーはウォッチテーブルを表示する。最大50表、1表200行（旧FW世代の資料） — V [要約] [S7-1500 製品情報 2015](https://cache.industry.siemens.com/dl/files/815/68052815/att_853687/v1/s71500_et200mp_product_information_en-US_en-US.pdf?download=true)
- Webサーバーは既定で無効 — V [要約] [Web server マニュアル](https://cache.industry.siemens.com/dl/files/246/109977246/att_1307003/v2/s71500_webserver_function_manual_en-US_en-US.pdf)

**その他: FUXA（OSSのWeb型SCADA/HMI、2026-12時点で更新継続）**
- 編集から表示までブラウザで完結し、Dockerで動く。Modbus、OPC UA、MQTT、S7、ADS などに接続する — V [本文] [FUXA README](https://github.com/frangoteam/FUXA/blob/master/README.md)
- WAGO PFC200 のWBMも設定と状態を表示する（装置内蔵） — V [要約] [PFC200 マニュアル](https://centers.ulbsibiu.ro/incon/wp-content/uploads/Documentation-PLC-Controller-PFC200.pdf)

### Inferences
- OpenPLC v4 に無く、開発元が作らないと明言した「コンテナ型ソフトPLC向けの小さな読み取り専用監視画面」は、実際に利用者から求められた範囲と一致する。#197 の項目一覧はそのまま最小要件の参考になる。
- 状態表示は「RUN/STOP」の2値では足りない。OpenPLC v4 のように「プログラムなし」「エラー」「ランタイム無応答」「スイッチで起動禁止」を分けると、原因の切り分けが画面だけで進む。

### Gaps
- CODESYS Virtual Control（コンテナ版）の管理画面は、2回の検索で資料が見つからなかった。
- ctrlX、PLCnext、Beckhoff の画面項目の完全な一覧は未確認。

## 2. 利用者は何を評価し、何に不満を持つか

### Takeaway
原文で確認できた不満は「オフラインで画面が動かない」「オンライン中かどうか見分けにくい」「値がプログラムの中に出ない」「版がわからない」「タグが増えると重い」に集中する。評価の声は少なく、確認できた範囲では長所より不満の記録が多い。

### Cited Findings

**オフライン動作（OpenPLC v3）**
- 閉じたネットワークで、正しい認証情報を入れてもログイン画面から進まない。"entering the correct credentials did absolutely nothing and I was stuck on the login screen."（2024-04-18） — U [本文] [issue #235](https://github.com/thiagoralves/OpenPLC_v3/issues/235)
- 同じ利用者は、外部接続を許可しただけで直ったと報告。原因の候補に Google Fonts の外部参照を挙げた — U [本文] [コメント](https://github.com/thiagoralves/OpenPLC_v3/issues/235#issuecomment-2064441625)
- 別の利用者も再現。"Earlier versions of OpenPLC worked ok in a closed network, but the latest version does not."（2025-01-19） — U [本文] [コメント](https://github.com/thiagoralves/OpenPLC_v3/issues/235#issuecomment-2600942842)
- 開発者はフォントが原因という見方を否定し、別ブラウザを勧めた。原因は確定していない — V [本文] [コメント](https://github.com/thiagoralves/OpenPLC_v3/issues/235#issuecomment-2063985657)

**版の表示（OpenPLC v3）**
- "Can't really tell what version of OpenPLC we're running on." Web画面にコミット番号を出してほしいという要望（2024-03-20、終了） — U [本文] [issue #232](https://github.com/thiagoralves/OpenPLC_v3/issues/232)

**オンライン表示の見やすさ（OpenPLC Editor v4、デスクトップ版）**
- "At first glance, it is not always easy to distinguish between the offline mode and online mode views."（2026-01-16） — U [本文] [issue #536](https://github.com/Autonomy-Logic/openplc-editor/issues/536)
- デバッガの開始・停止ボタンの見た目を状態で変えてほしい（2026-01-06） — U [本文] [issue #504](https://github.com/Autonomy-Logic/openplc-editor/issues/504)
- 値をロジック画面の中に直接出してほしい（2026-01-19） — U [本文] [issue #540](https://github.com/Autonomy-Logic/openplc-editor/issues/540)
- "Can we make it as close as possible to CODESyS please? Where it shows the debug variables inline with the code and variables above." 同じ投稿で、全変数の監視は遅い通信やMCUに影響するため、表示中の画面の変数だけ通信する案を出している（2025-11-17） — U [本文] [issue #449](https://github.com/Autonomy-Logic/openplc-editor/issues/449)
- 表示を切り替えると、監視対象に選んだ変数が外れる（2026-01-19、終了） — U [本文] [issue #542](https://github.com/Autonomy-Logic/openplc-editor/issues/542)
- 配列の値が変わっても緑にならない（v4.1.1、2026-02-05、未解決） — U [本文] [issue #585](https://github.com/Autonomy-Logic/openplc-editor/issues/585)
- グローバル構造体の値が出ず、ローカルなら出る（v4.1.3、2026-02-28） — U [本文] [issue #638](https://github.com/Autonomy-Logic/openplc-editor/issues/638)
- Modbus/TCP が切れても、ゼロに戻す設定なのに最後の値が残る（2026-03-13、終了） — U [本文] [issue #691](https://github.com/Autonomy-Logic/openplc-editor/issues/691)

**タグ数と性能（FUXA）**
- 数百〜数千タグの一覧画面を開くとCPUが急上昇。1ページ25件の表示でも全件を取得しているのが原因と利用者は分析（2024-12-23、未解決） — U [本文] [issue #1549](https://github.com/frangoteam/FUXA/issues/1549)
- 5000タグで管理画面が "serious lag"（2023-07-20） — U [本文] [issue #872](https://github.com/frangoteam/FUXA/issues/872)
- OPC UA の約45タグのうち約30しか更新されず、周期を2秒に延ばすしかなかった（v1.1.5、2022-04-08） — U [本文] [issue #323](https://github.com/frangoteam/FUXA/issues/323)
- 1000タグの追加に1000回クリックが必要で、一括選択がほしい（2022-10-12） — U [本文] [issue #535](https://github.com/frangoteam/FUXA/issues/535)
- OPC UA セッションが切れると、再接続後も値が更新されず、サーバー再起動が必要（v1.2.3、2025-01-13） — U [本文] [issue #1567](https://github.com/frangoteam/FUXA/issues/1567)

**CODESYS**（すべて [要約]、多くは数年前の投稿）
- 切断対策で更新周期・バッファ・タスク周期を下げたら、かえって切断が増えた。調整は「trial and error」 — U [要約] [Forge: Disconnects from Webvisu](https://forge.codesys.com/forge/talk/Visualization/thread/d22c536451/)
- グラフ操作で表示タスクの周期が 5,000〜15,000 ms まで跳ねた（設定は100 ms） — U [要約] [Forge: XY Chart](https://forge.codesys.com/forge/talk/Visualization/thread/f3304556d7/?limit=25)
- 入力が遅いという相談。開発環境内の表示を使っていたためで、実ブラウザで試すよう返答 — U [要約] [Forge: Input in webvisu very slow](https://forge.codesys.com/forge/talk/Visualization/thread/84b0da915a/)

**PLCnext**（すべて [要約]）
- FW 2019.6 への更新後に WBM と Engineer の両方がつながらなくなり、旧版へ戻して復旧。再起動中に画面を開いたままだと 502 Bad Gateway が出る（2019年） — U [要約] [Forum 12149](https://forum.plcnext-community.net/t/loss-of-wbm-and-plcnext-engineer-connectivity-after-2019-6/12149)
- Ethernet/IP 通信だけの再起動ができず、ランタイム再起動（制御も止まる）が必要 — U/V [要約] [Forum 11880](https://forum.plcnext-community.net/t/ethernet-ip-connection-fail-after-download/11880)
- 2026年にも、WBM は開けるのに Engineer から接続できない相談がある — U [要約] [Forum 13206](https://forum.plcnext-community.net/t/axc-f-2152-connect-online-fails-in-plcnext-engineer-2026-0-4-firmware-2026-0-5/13206)

**SIMATIC AX**（すべて [要約]）
- PLC上のプログラムとAXのプロジェクトが同じか確かめる標準手段がなく、"dealbreaker" とする声。一般的なPLC技術者向けの道具ではないという意見もある — U [要約] [PLCTalk](https://www.plctalk.net/forums/threads/siemens-simatic-ax.148714/)
- PLCからソース全体を取り出せず、Git を正本にするしかない — A [要約] [Industrial Monitor Direct](https://industrialmonitordirect.com/blogs/knowledgebase/siemens-simatic-ax-plc-development-guide-and-tia-comparison)（公式資料では未確認）

**評価された点**
- FUXA の利用者は不具合報告の中で "FUXA is awesome." と書いた（2026-06-18、有償版 1.3.2） — U [本文] [issue #2406](https://github.com/frangoteam/FUXA/issues/2406)
- OpenPLC v3 のブラウザ監視は、v4 移行後に復活の提案が出る程度には必要とされていた — U [本文] [issue #197](https://github.com/Autonomy-Logic/openplc-runtime/issues/197)

### Inferences
- 小型ツールの必須条件: 外部CDNやWebフォントに依存しない、画面に版とコミットを出す、接続中／切断を大きく示す、監視変数の選択を画面遷移後も保つ、変数一覧はサーバー側でページ分けする。
- 「最後の値が残る」「再接続しても更新が戻らない」は複数の製品で起きている。値ごとに最終更新時刻か「古い値」の表示を付ける価値がある。

### Gaps
- r/PLC の投稿は検索対象にできず、利用者の意見は GitHub issue とベンダーのフォーラムに偏る。GitHub issue は性質上、不満に偏る。
- ctrlX CORE の Web画面への利用者の評価は見つからなかった（RSの商品ページだけが出た）。TwinCAT のGit運用やオンライン変更への不満も、信頼できる出典が見つからなかった。

## 3. 認証、設定の反映と再起動、ファイル／Git とUI編集の関係

### Takeaway
認証は「初期パスワードなし、最初の利用者が管理者を作る＋役割分け」（OpenPLC v4）が最も整っている。設定の反映は「保存」と「適用（再起動）」を分ける製品が多い。設定ファイルをUIとGitの両方から安全に編集する仕組みを備えた製品は確認できず、ctrlX の「作業中の設定と保存済み設定を分ける」方式が最も近い。

### Cited Findings

**認証**
- OpenPLC v4: 最初のユーザー作成だけ認証不要、以降はJWT（15分で失効、更新可）。初期パスワードは配らない — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)
- OpenPLC v4 の役割は4つ。`admin`（全部とユーザー管理）、`engineer`（書込み、起動停止、ログ、デバッガ）、`operator` と `viewer`（状態確認と自分のパスワード変更だけ） — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)
- OpenPLC v4 のログイン失敗は接続元アドレス単位で5秒から倍々に待たせ、上限5分、429と `Retry-After` を返す — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)。なお同じ文書の後半は "Currently, there are no rate limits enforced" と書き、[SECURITY.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/SECURITY.md) も "No Rate Limiting" とする。ログイン以外のAPIを指すとみられるが、文書内で食い違う。
- OpenPLC v4 は初回起動時に自己署名証明書を作り、Editor は `rejectUnauthorized: false` で接続する — V [本文] [EDITOR_INTEGRATION.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/EDITOR_INTEGRATION.md)
- OpenPLC v3 の悪い例: DBの値と入力をそのまま比較しており、パスワードは平文保存（R [本文] [webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)）。平文保存は CVE-2026-35556 として登録（A [要約] [cvemon](https://cvemon.intruder.io/cves/CVE-2026-35556)）。初期値は openplc/openplc（A [要約] [PoC解説](https://lianccccc.github.io/2025/07/08/github_1455194696)）
- OpenPLC v3 は hardware 画面のコード入力欄から任意コードを実行できる CVE-2021-31630（要ログイン、CVSS 8.8） — A [要約] [NVD](https://nvd.nist.gov/vuln/detail/cve-2021-31630)
- FUXA は `secureEnabled` で認証を有効化する。文書に "The default user ‘admin’ have the ‘123456’ as password" とある — V [本文] [Settings.md](https://github.com/frangoteam/FUXA/blob/master/docs/Settings.md)
- FUXA で認証を有効にしても、ログイン窓の「Cancel」で画面に入れたという報告（2026-03-02、終了、unconfirmed ラベル） — U [本文] [issue #2228](https://github.com/frangoteam/FUXA/issues/2228)
- その後、閲覧も含めサーバー側で認証を強制する設定の要望が出た。"A visual overlay alone would not meet this requirement."（2026-12-16、未対応） — U [本文] [issue #2843](https://github.com/frangoteam/FUXA/issues/2843)
- PLCnext: Admin、SecurityAdmin、Engineer、Commissioner、Service、DataViewer、DataChanger などの役割を装置のWBMで定義する。Engineer、Commissioner、Service は再起動・リセットができない — V [要約] [Cockpit Editor](https://engineer.plcnext.help/latest/UI_PLANT_Controller_Cockpit.htm)、[Network Security](https://engineer.plcnext.help/2023.6_en/NetworkSecurity.htm)
- Beckhoff CX51x0 の出荷時は Administrator / 1。初回起動時に変更を促すという資料もある — V [要約] [CX51x0](https://infosys.beckhoff.com/content/1033/cx51x0_hw/6436234507.html)、[C6920](https://download.beckhoff.com/download/document/ipc/industrial-pc/C6920_en.pdf)
- S7-1500: 権限はユーザー単位で、書込みには専用の権限設定が必要 — V [要約] [製品情報 2015](https://cache.industry.siemens.com/dl/files/815/68052815/att_853687/v1/s71500_et200mp_product_information_en-US_en-US.pdf?download=true)

**設定の反映と再起動**
- PLCnext WBM: 変更は「Apply and reboot」を押して再起動した後に有効になる（OPC UA 設定の例） — V [要約] [Makers Blog](https://www.plcnext-community.net/makersblog/how-to-configure-the-opc-ua-client-on-a-plcnext-control-device/)
- Beckhoff Device Manager: 確定してはじめて反映され、その後IPCの再起動が必要な場合がある — V [要約] [マニュアル](https://download.beckhoff.com/download/document/ipc/industrial-pc/Beckhoff-Device-Manager_en.pdf)
- TwinCAT: 「Activate Configuration」は前の構成を上書きし、Runモードへ切り替えるかを毎回尋ねる。Cancel ならConfigモードのまま — V [要約] [Activating a TwinCAT 3 project](https://infosys.beckhoff.com/content/1033/tc3_c/110705163.html)
- TwinCAT: I/O割付けの変更はオンライン変更できず、Activate と再起動が必要。再起動後にプログラムが止まったままで戸惑うことがある — A [要約] [Contact and Coil](https://www.contactandcoil.com/twincat-3-tutorial/quick-start/)
- CODESYS: `CODESYSControl_User.cfg` の変更はランタイムの再起動か装置の再起動で読み込む — U [要約] [Revolution Pi Forum](https://revolutionpi.com/forum/viewtopic.php?t=4252)
- FUXA: 設定ファイルを変えたら "You have to restart the server after your change." — V [本文] [Settings.md](https://github.com/frangoteam/FUXA/blob/master/docs/Settings.md)
- OpenPLC v3 は設定をSQLite（openplc.db）に項目ごとにコミットし、直後に Modbus などのサーバーを起動・停止して即時反映する。確認画面も差分表示もない — R [本文] [webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)
- OpenPLC v4 の起動APIは拒否理由を区別する（すでに実行中 / スイッチがSTOP / スイッチ位置不明 / その他）。ただし例外的に `START:OK` を返した後で拒否される場合があり、"A client that needs to know whether the PLC is running after `START:OK` polls `/api/status`." — V [本文] [API.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md)
- ctrlX の設定読込みは5段階。query（今読み込めるか）→ prepare → load → validate → activate（失敗なら abort して運転状態を変えない） — V [本文] [persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)
- ctrlX は、差分を調べて「PLC停止が不要な変更」なら止めずに済ませる作りを推奨。"The app may determine that state changes (e.g., stopping the PLC for loading) are actually not required depending on the kind of data to load." — V [本文] [persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)
- OpenPLC v4 は停止時に全 %Q 出力を0にし、500 ms 保持してからプラグインを止める — V [本文] [ARCHITECTURE.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/ARCHITECTURE.md)

**ファイル／Git とUI編集**
- ctrlX: 「作業中の設定」（appdata）と「保存済み設定」（archive）を分ける。各アプリは保存済みの内容を変更してはならない — V [本文] [persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)
- ctrlX: 設定は人が読めるテキストを推奨。"Formats should be human-readable and therefore be text-based (which also allows comparisons between different versions)." JSONを推奨 — V [本文] [persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)
- ctrlX: 外部（WebDAVや管理画面）からの直接変更は既定で禁止。許すなら、アプリが変更を検出して処理できることが条件（XCR-V-0120以降） — V [本文] [persistdata.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persistdata.md)
- ctrlX: Git対応は将来の予定として書かれているだけ。"in future version control system / GIT will be used" — V [本文] [appdevguide.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/appdevguide.md)
- ctrlX: 秘密情報は暗号化ファイルとしてバックアップに含められる。Ubuntuスナップショット方式は暗号化されないので秘密を含めてはならない — V [本文] [persist-device-settings.md](https://github.com/boschrexroth/ctrlx-automation-sdk/blob/main/doc/persist-device-settings.md)
- CODESYS（INI形式の `CODESYSControl.cfg`）: 基本ファイルは更新で書き戻されるため、上書き分は `CODESYSControl_User.cfg` に書く慣習 — U [要約] [Forge: Runtime](https://forge.codesys.com/forge/talk/Runtime/thread/b2fc60f6c6/)。ただし版を変えると両方やり直しになったという報告もある（U [要約] [Revolution Pi Forum](https://revolutionpi.com/forum/viewtopic.php?t=4252)）
- CODESYS: INI方式を使う場合、`CODESYSControl.cfg` を読み取り専用にできる — V [要約] [Control V3 Manual](https://manualzz.com/doc/26032991/codesys-control-v3-manual)
- CODESYS: プロジェクトが単一ファイル形式でGitと相性が悪いという不満（2024-10） — U [要約] [Forge](https://forge.codesys.com/forge/talk/Engineering/thread/a6aba3c4d6/)。ベンダーはGit用に別のJSON形式を用意し、外部での編集はしないよう注意している — V [要約] [CODESYS Git](https://us.store.codesys.com/codesys-git.html)
- CODESYS: 開発環境を起動するたびに全画面が変更扱いになる、という差分ノイズの報告（2023） — U [要約] [Forge: Git with visu](https://forge.codesys.com/forge/talk/Engineering/thread/0294651bec/)
- OpenPLC v4: 動いているプログラムのソース一式を装置に置き、後から取り出せる。アップロードにソースが含まれなければ、古い保存分は消す（実行中と違うものを見せないため）。暗号化と改ざん検出はないと明記 — V [本文] [RETRIEVE_PROJECT.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/RETRIEVE_PROJECT.md)

### Inferences
INIファイル＋コンテナの小型ツールに当てはめると:
- INIを唯一の正本にし、DBに別の写しを持たない（OpenPLC v3 のDB方式はGitで差分が見えない）。
- 書込み前に、読込み時からファイルが変わっていないか（ハッシュなど）を確かめる。UIとGitの同時編集による上書きを防ぐ。
- コメント、並び順、触っていない行を保って保存する。CODESYS のような「中身が同じなのに差分が出る」状態を避ける。
- 「保存済みだが未反映」を常に表示し、「保存」と「再起動して反映」を別のボタンにする。実行中のハッシュとファイルのハッシュを並べれば、AXで不満になった「装置と手元が同じか分からない」問題も防げる。
- 反映の流れは ctrlX の5段階を簡略化し「検証 → 旧版を保存 → 書込み → 再起動 → 状態を再確認」とする。起動要求の成功応答だけで「運転中」と表示しない。
- 役割は少なくとも「閲覧」と「変更・再起動」に分け、判定はサーバー側で行う。初期パスワードは配らず、初回に作らせるか環境変数で渡す。
- Git管理のINIにはパスワードや秘密情報を書かない。

### Gaps
- INIをWeb画面とGitの両方で編集する際の競合を扱う製品は見つからなかった。この部分は上の推論しかない。
- PLCnext で手編集した設定をWBMが上書きするかは、検索しても分からなかった。

## 4. 現在値の届け方と、スキャンを乱さない工夫

### Takeaway
方式は、短い間隔のHTTPポーリング（OpenPLC v3、PLCnext REST）、WebSocket上のポーリングや購読（OpenPLC v4、TwinCAT HMI）、サーバー送信イベント SSE（ctrlX）の3つ。共通する保護策は「別プロセス・低優先度で動かす」「表示中の変数だけまとめて読む」「書込みは待ち行列に入れ、スキャンの合間に反映する」。

### Cited Findings

**OpenPLC v3: HTTPポーリング＋内部Modbus**
- ブラウザは既定500 ms、最短100 ms でHTMLの表を丸ごと取り直し、`innerHTML` で差し替える — R [本文] [pages.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/pages.py)
- サーバーは別に、127.0.0.1 の Modbus/TCP へ**変数1個につき1要求**で順に読み、完了後0.5秒待って繰り返す。Modbusを無効にすると監視できない — R [本文] [monitoring.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/monitoring.py)、[webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)
- 次の更新予約はHTTP 200のときだけ行う。1回失敗すると更新が止まり、古い値が表示されたまま残る作り — R [本文] [pages.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/pages.py)
- 値の書込みがGET要求（`/point-write?value=1&address=...`）で、確認画面もない — R [本文] [webserver.py](https://github.com/thiagoralves/OpenPLC_v3/blob/master/webserver/webserver.py)

**OpenPLC v4: WebSocket上のまとめ読み**
- Web側（Python/Flask）とPLC実行側（C/C++、SCHED_FIFO）を別プロセスに分け、Unixドメインソケットでつなぐ — V [本文] [README](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/README.md)
- WebSocketだが配信型ではなく、クライアントが "at regular intervals (e.g., every 100ms)" で一覧をまとめて読む — V [本文] [DEBUG_PROTOCOL.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/DEBUG_PROTOCOL.md)
- 開発元の目安: 1命令あたりWebSocket 約1〜5 ms、REST 約10〜50 ms、CPU負荷は通常のポーリングで1%未満（測定条件の記載なし） — V [本文] [DEBUG_PROTOCOL.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/DEBUG_PROTOCOL.md)
- 接続直後にプログラムのMD5を確かめ、再接続後にも確かめ直す。変数番号のずれを防ぐため — V [本文] [DEBUG_PROTOCOL.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/DEBUG_PROTOCOL.md)（「ずれを防ぐ」は筆者の解釈）
- フォースはその場で書かない。"Enqueue, do NOT poke the IECVar: a socket-thread write races IEC task workers. The dispatcher applies at the no-task-running window (~1 scan later)." — V [本文] [debug_handler.c](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/core/src/plc_app/debug_handler.c)
- 通常の書込み・フォース・フォース解除を別の操作として区別する。行列が満杯なら捨ててログに残す — V [本文] [debug_write_journal.h](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/core/src/plc_app/debug_write_journal.h)
- 応答に `scan_counter` を付けるので、何スキャン目の値か分かる。1応答は最大4096バイト、1要求は最大1024変数 — R [本文] [debug_handler.c](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/core/src/plc_app/debug_handler.c)
- 読取り処理のコードには、このファイル内で見る限りロックがない。スキャン途中の値が混ざる可能性がある（R、ファイル外の保護は未確認） — [本文] [debug_handler.c](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/core/src/plc_app/debug_handler.c)
- ロックは優先度継承（`PTHREAD_PRIO_INHERIT`）、状態の読取りはロックなし。低優先度の処理が実行側を止めないため — V [本文] [ARCHITECTURE.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/ARCHITECTURE.md)
- コンパイル状況はEditorが1秒間隔で確認する — V [本文] [EDITOR_INTEGRATION.md](https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/EDITOR_INTEGRATION.md)

**ctrlX: 購読＋SSE**
- サーバー側で値の変化を見張り、"publishes new values via server sent events and low overhead for data transmission"。毎回問い合わせるより効率的と説明 — V [本文] [node-red-contrib-ctrlx-automation](https://github.com/boschrexroth/node-red-contrib-ctrlx-automation/blob/master/README.md)
- 認証トークンの失効時や装置の再起動時に購読が復帰しない不具合を、後の版で直している（1.8.12、1.9.2） — V [本文] [同 README 変更履歴](https://github.com/boschrexroth/node-red-contrib-ctrlx-automation/blob/master/README.md)
- Web画面で作った購読の設定は、1分使わないと自動で消える — V/U [要約] [ctrlX How-to](https://community.boschrexroth.com/ctrlx-automation-how-tos-qmglrz33/post/how-to-subscribe-to-nodes-of-the-ctrlx-data-layer-using-rest-commands-via-IXZVvSeOam7INMu)
- 全体の下限は、配信間隔10 ms、サンプル間隔10000 µs（既定値） — A [要約] [realvirtual](https://doc.realvirtual.io/components-and-scripts/interfaces/ctrlx)

**CODESYS WebVisu: 専用の表示タスク**
- 設定は更新周期（ms）と通信バッファの大きさ（バイト） — V [要約] [Object: WebVisu](https://content.helpme-codesys.com/en/CODESYS%20Visualization/_visu_obj_webvisu.html)
- 更新周期の既定は200 ms — V（Schneider）[要約] [FA193328](https://www.se.com/us/en/faqs/FA193328/)。約250 msとする第三者サイトもあり食い違う（A [要約] [Industrial Monitor Direct](https://industrialmonitordirect.com/blogs/knowledgebase/p2cds-622-webvisu-unlimited-codesys-hmi-data-points-reference)）
- M262 では、表示タスクが200 msより遅いと鈍く、100 ms未満だと負荷が急増 — U [要約] [Forge](https://forge.codesys.com/forge/talk/Engineering/thread/d7b42216da/)
- 表示タスクは最低優先度（31）で運用する例がある。CODESYS側は、止めるとダウンロードやオンライン変更で問題が出るので停止しないよう注意 — U/V [要約] [Forge: disable VISU task](https://forge.codesys.com/forge/talk/Visualization/thread/79539c3467/)

**TwinCAT HMI: WebSocket＋購読**
- 購読の間隔は「この時間より早くは変化を送らない」下限 — V [要約] [subscribe](https://infosys.beckhoff.com/content/1033/te2000_tc3_hmi_engineering/9007202983685387.html?id=7946090674596262844)
- 変化時だけ通知する「Change」と、定期確認の「Poll」がある。全体の間隔を短くしすぎると負荷が高いので、必要な変数だけ短くする — A/U [要約] [twincontrols](https://twincontrols.com/community/twincat-hmi-tipsandtricks/changing-the-hmi-response/)
- **まとめ読みも大きすぎると逆効果**。巨大なADS要求はPLCタスクを塞ぎ、周期超過を招くことがある — V [要約] [TF2000 マニュアル](https://download.beckhoff.com/download/Document/automation/twincat3/TF2000_TC3_HMI_Server_EN.pdf)

**PLCnext: RESTの変数グループ**
- 変数をグループとして登録し、まとめて読む。"The best way to read variables is to read variables in groups." グループは永続しないので、毎回登録し直す — A（サンプル作者、`M256-Automation`）[本文] [PLCnext_HTML5_with_REST](https://github.com/M256-Automation/PLCnext_HTML5_with_REST/blob/master/Project/README.md)
- RESTに出す変数は、プロジェクト側で HMI の印を付けたものだけ — V [要約] [REST Introduction](https://www.plcnext.help/te/Service_Components/REST_data_interface/REST_data_interface_Introduction.htm)
- Cockpit の通知一覧は接続中1秒ごとに更新 — V [要約] [Cockpit Editor](https://engineer.plcnext.help/latest/UI_PLANT_Controller_Cockpit.htm)

**Siemens S7-1500 Webサーバー**
- Webとの通信は大きな通信負荷になりうる。負荷が高いときは画面更新のほうが遅れる。通信に使う割合の上限をCPU側で決める — V [要約] [Web server マニュアル](https://cache.industry.siemens.com/dl/files/246/109977246/att_1307003/v2/s71500_webserver_function_manual_en-US_en-US.pdf)
- 通信負荷の上限を15%程度に抑える例 — V [要約] [Profiling 資料](https://cache.industry.siemens.com/dl/files/245/109750245/att_933613/v1/109750245_S71500Profiling_DOC_V102_en.pdf)

### Inferences
C製ランタイム＋小型Web画面に当てはめると:
- Web処理は別プロセス（別コンテナも可）にし、ランタイムとはUnixソケットか共有メモリでつなぐ。Web側が落ちてもスキャンは続く。
- 値はスキャンの終わりに写し（スナップショット）を作り、Webはそれだけを読む。値の時刻がそろい、スキャン側は待たない。スキャン番号も付ける。この「写し」方式は各製品の資料に明記されたものではなく、OpenPLC v4 の書込み方式からの類推。
- 更新は200〜500 ms程度で足りる。上の製品は表示用途で100〜500 ms付近に集まっている。
- 小規模なら SSE（片方向、読み取り専用）が単純で合う。書込みは別のPOST要求にし、待ち行列経由でスキャンの合間に反映する。
- 表示中の変数だけ取得し、1回の件数に上限を設ける。
- 通信が切れたら再試行し続け、その間は値を灰色にして最終更新時刻を出す（v3 の「止まったまま古い値」を避ける）。
- 画面にスキャン時間の最大・平均と周期超過回数を出せば、監視自体が負荷になっていないかを利用者が確かめられる。

### Gaps
- 監視を有効にした場合のスキャンのばらつきを、独立に測定した資料は見つからなかった。OpenPLC の「1%未満」は開発元の自己申告。
- ctrlX の実時間側とData Layerの受け渡しの詳細、TwinCAT HMI の既定の購読間隔は未確認。
