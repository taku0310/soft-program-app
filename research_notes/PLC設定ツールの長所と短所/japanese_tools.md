# 日本製PLC設定ツールの使い勝手（KV STUDIO / GX Works2・3 / Sysmac Studio・CX-Programmer）

## 読む前に: 証拠の強さ

### Takeaway
本ノートの事実は**すべて「検索要約のみ」(search summary only)** で、ページ本文を読んで確認したものは1件もない。最終レポートで「」付きの直接引用として扱わないこと。

### Cited Findings
- 本文取得は6サイトで試し、すべて名前解決エラー(ENOTFOUND)で失敗した: [plc-memo](https://plc-memo.com/difference/)、[iwashi-ocean](https://iwashi-ocean.com/kv8000-kansou1/)、[syukumemo](https://syukumemo.com/kv-8000-driverecorder/)、[キーエンスFAQ](https://www.keyence.co.jp/support/user/controls/faq/answer.jsp?faq_id=2769)、[Qiita](https://qiita.com/fujiteruo/items/85d538e7aee079cca140)、[KV-8000カタログPDF](https://codienhaiau.com/wp-content/uploads/2022/01/Catalog-plc-keyence-kv-8000.pdf)。残りのサイトは未試行。

凡例
- 〔利用者〕= 個人ブログ・SNS・掲示板 / 〔メーカー〕/ 〔集約〕= 比較サイト・第三者解説
- 〔検索要約〕= 検索ツールの要約だけが根拠。全項目に該当する
- *斜体* = 検索結果に原文の断片として現れた文言。原文との一致は**未照合**
- 日付・版が書かれていない項目は「不明」。推定は「推定」と明記

### Inferences
- 利用者の声は1項目につき1〜3人程度。「多くの利用者が」とは書けない。傾向の例として扱うのが妥当。

### Gaps
- 引用文の照合、正確な投稿日、ほとんどの意見のソフト版は確認できていない。

## 1. 利用者は何を褒め、何に不満か（項目別）

### Takeaway
最も目立つ不満は3製品共通で「重さ」（起動・照合・クロスリファレンス・同期）。褒められるのは、キーエンスの「エラーから該当行まで案内する」作りと「後から再生できる」記録、EtherNet/IPの自動構成・EDS対応、オムロンの「1本で全部できる」統合。

### Cited Findings

#### 速度・重さ
- KV STUDIO: 全体に動作が重く、GX Works2なら一瞬のクロスリファレンスが約1秒かかる。ドライブレコーダ画面も開くのが遅い。*GX-works2なら一瞬で開けるクロスリファレンスもKV-Studioは開くのに1秒かかる。* 〔利用者〕〔検索要約〕約2000日前の記事=2021年頃と推定、KV-8000使用、版不明 — [KV8000を使用した雑感](https://iwashi-ocean.com/kv8000-kansou1/)
- GX Works3: Works2より大幅に重く、特に起動が遅い。照合はWorks2の数秒に対し30秒〜1分という体験談。*開発環境がWorks2とは比較にならないほど重い* 〔利用者〕〔検索要約〕日付・版不明 — 検索要約は[三菱とOMRONとKEYENCEの違い](https://plc-memo.com/difference/)を出典として示すが、同じ内容を個人投稿とも要約しており、帰属先の確認が必要
- GX Works3: キー入力や置換の反応が遅れ、モニタ中は操作全体が鈍くなる。*キーをたたいて置換するときなどかなり遅れて実行されます* 〔利用者〕〔検索要約〕日付・版不明 — [Yahoo!知恵袋](https://detail.chiebukuro.yahoo.co.jp/qa/question_detail/q11255668751)
- GX Works3の重さだけを題材にした個人記事もある（題名「MELSOFT GX Works3がクソ重いんだが！」）〔利用者〕〔検索要約、題名のみ確認〕日付不明 — [33nandemo33](https://33nandemo33.com/?p=344)
- GX Works3: 「メモリが不足しています」で開けない事例は、RAM不足ではなくラダー表示設定・バッファが原因で、1.020W以降で修正とされる 〔集約〕〔検索要約〕 — [Industrial Monitor Direct](https://industrialmonitordirect.com/ja/blogs/knowledgebase/gx-works-3-memory-insufficient-error-fix-for-windows-10)
- GX Works3: ウォッチに大量のラベルを登録すると今も重いが、PCの性能向上で普段は気にならない、という意見もある 〔利用者〕〔検索要約〕 — 出典は検索要約内で特定できず。候補は[5chシーケンサスレ](https://rio2016.5ch.net/test/read.cgi/denki/1597241749/48-n)（2020年開始のスレ、スレッド番号から推定）
- Sysmac Studio: *重く分かりにくい*と筆者。同記事のコメント欄では、PCを高性能機に替えたら快適になったという報告 〔利用者〕〔検索要約〕日付・版不明 — [三菱とOMRONとKEYENCEの違い](https://plc-memo.com/difference/)
- Sysmac Studio: RAM 64GBのPCでも、オンライン時の同期・リビルド・ダウンロード・アップロードが遅い。別の利用者はVer.1.43で重いプロジェクトのHMI画面操作が常に遅れると報告（英語圏）〔利用者〕〔検索要約〕 — [MrPLC](https://mrplc.com/forums/topic/40084-sysmac-studio-ide-very-slow/)
- Sysmac Studio: メーカーの更新履歴にも、スクロールを続けると遅くなる問題(1.41)、不要データがあると同期に時間がかかる問題(1.40)、ウォッチ編集中のフリーズ(1.25.1)の修正がある 〔メーカー〕〔検索要約〕 — [Sysmac Studio Update Information](https://www.ia.omron.com/product/tool/454/sysmac-studio/e1_doc.html)

#### オンラインモニタ・デバイス/ウォッチ画面
- KV STUDIO: モニタ中、キーボードの「/」で接点のON/OFFを切り替えられる。ただしオンラインエディット中は**同じキーがA接点/B接点の切替**になるため注意、と解説 〔利用者〕〔検索要約〕 — [momomo-97](https://momomo-97.com/kv-studio-easy-switching-method-of-ladder-contact-on-off-during-monitor/)
- GX Works2: 接点を右クリックして「ウォッチウインドウに登録」で追加でき、ウォッチは1〜4の枠がある 〔利用者〕〔検索要約〕 — [Yahoo!知恵袋](https://detail.chiebukuro.yahoo.co.jp/qa/question_detail/q14256323624)
- GX Works3: ラダー上のバッファメモリ値は既定では出ず、[ツール]-[オプション]-[モニタ]の設定を「はい」にして初めて表示される 〔メーカー〕〔検索要約〕 — [三菱電機FAQ一覧](http://fa-faq.mitsubishielectric.co.jp/category/show/2472?site_domain=default)
- Sysmac Studio: 現在値の表の上で直接値を変更できるようになったのはVer.1.29(2019年7月)。ウォッチの上限枚数はVer.1.25.1(2018年10月)で10→20枚 〔メーカー〕〔検索要約〕 — [Sysmac Studio 更新内容詳細](https://www.fa.omron.co.jp/product/tool/454/sysmac-studio/j1_doc.html)
- Sysmac Studio: 約14.6万要素の配列をウォッチに出すと表示まで数分。2つ目の画面を同期中に固まり、強制終了した例（英語圏）〔利用者〕〔検索要約〕 — [MrPLC 改善要望スレ](https://mrplc.com/forums/topic/27262-sysmac-studio-improvement-request/page/5/)

#### 強制I/O（消し忘れ）
- KV STUDIO: 登録すると強制されたままになるので多用しない方がよい、という注意。*「リセット登録」で「X00」を開放するとリセットとして強制されたままになってしまうので「リセット登録」はあまり使用しないほうがいいでしょう。* 〔利用者〕〔検索要約〕 — 要約は「ある技術記事」とだけ記し出典を特定できず。候補は[denkisekkeijin KV SET/RES](https://denkisekkeijin.com/ladder/keyence_kv/kv-set-res/)。**引用前に要確認**
- KV STUDIO: 強制登録したデバイスはダイアログで赤く表示され、登録中はツールバーにメッセージが**点滅**する 〔メーカーのマニュアル、第三者サイト掲載のスペイン語版〕〔検索要約〕版不明 — [KV Studio Manual de Usuario](https://www.scribd.com/document/515703714/Kv-Studio-Manual-de-Usuario)
- KV STUDIO: 強制セット/リセット/解除は Ctrl+Shift+J / K / L 〔集約〕〔検索要約〕 — [denkizumen 4社比較](https://denkizumen.com/blog/yevpmtv8toj)
- GX Works2: 「実行条件付きデバイステスト」に登録解除と一括解除がある 〔利用者〕〔検索要約〕 — [denkisekkeijin](https://denkisekkeijin.com/software/gxworks2/gxworks2_simulation/)。一方、旧GX Developer時代の回答では*一括での解除は出来ません*とされ、先頭にデバッグ用フラグを置く回避策が提案された 〔利用者〕 — [Yahoo!知恵袋](https://detail.chiebukuro.yahoo.co.jp/qa/question_detail/q11127150961)（世代差であり、必ずしも矛盾ではない）
- 三菱Q: CPUのMODE/RUNランプが正常に点かない時の確認項目に「強制ON/OFF設定が残っていないか」が挙がる=忘れた強制が現場の症状として扱われている 〔利用者〕〔検索要約〕 — [eikatec](https://eikatec.com/q_mode_pl/)
- 三菱FX5: 外部入出力の強制ON/OFFはファームウェア版に条件がある（FX5U/UCは1.300以降など）〔メーカー〕〔検索要約〕 — [三菱電機FAQ](https://fa-faq.mitsubishielectric.co.jp/faq/show/44288?site_domain=default)
- Sysmac Studio: 強制値リフレッシュはラダー、ウォッチ、I/Oマップの3か所から操作できる。プログラムが上書きしても強制は保たれる。**オフラインに切り替える時に強制が残っていればツールが解除する**（「強制状態の確認」機能）〔メーカー〕〔検索要約〕 — [Sysmac Studio 定格/性能](https://www.fa.omron.co.jp/products/family/3077/specification/)

#### 通信・EtherNet/IP機器設定
- KV STUDIO: 自動構成を3通りで起動できる（初回に開いた画面の「自動設定」、メニュー「ファイル」→「自動構成」、ユニット右クリック）〔メーカー〕〔検索要約〕 — [Keyence FAQ](https://www.keyence.co.in/support/user/controls/faq/answer.jsp?faq_id=91771)
- KV-X: 自動構成には前提条件があり、機器をつないだ状態で実行する 〔メーカー〕〔検索要約〕 — [KV-X×FD接続ガイド](https://www.keyence.com/support/user/controls/plc/connection_guide/kv-x_fd-ec_fd-ep/)
- KV STUDIO: 自動で見つからない時は、右側の機器一覧からスキャンリストへドラッグ＆ドロップで追加 〔検索要約〕出典は次のいずれか（特定不可）: [eng-hana 設定基本編 2023-07-22](https://eng-hana.com/2023/07/22/keyence-ethernetip/)、[IAIクイックスタート](https://www.iai-robot.co.jp/download/q_start/pdf/Q_START_SCON_ETHERNET_IP_KV(MJ0461).pdf)
- KV STUDIO: EDS対応を高く評価。*One thing that the KV Studio does very well is its support for EDS files.* 〔利用者・英語圏〕〔検索要約〕要約では1〜3年ほど前のスレ — [PLCtalk 137997](https://www.plctalk.net/forums/threads/keyence-plc-experience.137997/) または [148559](https://www.plctalk.net/forums/threads/keyence-plc-kv-x500-honest-review.148559/)（どちらの発言か未特定）
- 三菱iQ-R (RJ71EIP91): GX Works3で設定できるのはIPアドレス等の基本設定だけで、機器登録は別の「EtherNet/IP Configuration Tool」。ツール側にも**同じIPアドレスをもう一度入力**する 〔利用者〕〔検索要約〕2022-03-20 — [soup01](https://soup01.com/en/2022/03/20/mitsubishiusing-rj71eip91-in-iq-r-to-comigrate-the-eip-network/)
- 三菱iQ-R: 別ツールの設定はPLC書込みとは別にユニットへ書く必要があり、PLC書込みだけでは反映されない 〔集約〕〔検索要約〕 — [Industrial Monitor Direct](https://industrialmonitordirect.com/blogs/knowledgebase/mitsubishi-iq-r-rj71eip91-keyence-iv3-ethernetip-integration)
- オムロン: PLC以外の機器をタグデータリンクに入れるにはEDSファイルが必要。変数の設定はNJ/NXがSysmac Studio、CJ2がCX-Programmerと分かれる 〔メーカー〕〔検索要約〕 — [オムロンFAQ05977](https://faq.fa.omron.co.jp/tech/s/article/faq05977)
- オムロンCJ: EDS導入→Network Configuratorでタグ登録→転送、という別ツールでの手順。タグのサイズはバイト指定の箇所があり、ワードとの取り違えに注意（後半は検索要約の解釈）〔他社メーカー〕〔検索要約〕 — [IAI接続ガイド](https://www.iai-robot.co.jp/download/tashakiki/omron/cj/EtherNet_IP_A_PCON.pdf)

#### 書込み・照合
- GX Works2: 照合はPC内とPLC内のプログラムが同じか確認する機能と説明される 〔利用者〕〔検索要約〕 — [plckouza](https://plckouza.com/st2/st2_4.html)（要約内での帰属は推定）
- GX Works3: オンラインプログラム変更では、「デバイスコメントの書き出し」オプションが有効でないと新しいデバイスのコメントが転送されない 〔集約〕〔検索要約〕 — [Industrial Monitor Direct](https://industrialmonitordirect.com/ja/blogs/knowledgebase/resolving-gx-works3-online-program-change-comment-upload-issues)
- 三菱FX: 工場出荷時はコメントをPLCに書けない設定で、先にメモリ確保のパラメータ設定が必要 〔利用者〕〔検索要約〕 — [intrefastudio](https://intrefastudio.com/723)
- GX Works3: F4変換で意図せずRUN中書込みになるのを防ぐため、オプションのチェックを外すことを「真っ先に行うべき初期設定」の記事で勧める 〔利用者〕〔検索要約〕 — [intrefastudio](https://intrefastudio.com/1055)
- KV STUDIO: 書込み時に転送項目を選ぶダイアログが出て、ある程度は自動で選ばれる。*ある程度はKV STUDIOが自動で選択してくれていますが要不要を任意で選べます* 〔利用者〕〔検索要約〕 — [chief-engineer.info](https://chief-engineer.info/plc-ladder-program-transfer/)
- Sysmac Studio: 「同期」でPCとCPUの差を一覧表示し、対象をまとめて転送。オフラインでのプロジェクト同士の照合も可能 〔メーカー〕〔検索要約〕 — [Sysmac Studio データシート](https://www.fa.omron.co.jp/data_pdf/cat/sysmac_studio_ds_j_18_42.pdf?id=3077)

#### 画面の分かりやすさ・煩雑さ
- KV STUDIO: *ユーザーインターフェースがとにかく親切でわかりやすい。* 〔利用者〕〔検索要約〕2021年頃と推定 — [KV8000雑感](https://iwashi-ocean.com/kv8000-kansou1/)
- KV STUDIO: エディタは一番好きだが、クロスリファレンスの結果画面に検索窓がなく、*いちいち検索を開いて一覧表示開いて・・・っていう工程が結構ストレス そこはgx works3の方が好きだなぁ* 〔利用者〕〔検索要約（投稿文は検索結果の題名に掲載）〕投稿IDから2025年4月と推定 — [X @rivi_h30](https://x.com/rivi_h30/status/1912344300882636800)
- KV STUDIO: 海外では画面の英訳の質への不満。一方で「少しコツを覚えればあとは直感的」という評価も 〔利用者・英語圏〕〔検索要約〕 — [PLCtalk 137997](https://www.plctalk.net/forums/threads/keyence-plc-experience.137997/) / [148559](https://www.plctalk.net/forums/threads/keyence-plc-kv-x500-honest-review.148559/)（発言の所在は未特定）
- GX Works3: 多機能だが重く、*画面構成が直感的じゃないと感じることがある*、という声の紹介 〔集約/個人ブログ〕〔検索要約〕2025年版 — [oyako-programming](https://oyako-programming.com/fa-new-plc)
- GX Works系: *ウィンドウがバラバラと開くので見にくさはもう少し改善してほしい* 〔利用者〕〔検索要約〕日付不明 — 要約内で出典特定不可。候補: [知恵袋](https://detail.chiebukuro.yahoo.co.jp/qa/question_detail/q14304778779)、[Qiita](https://qiita.com/fujiteruo/items/85d538e7aee079cca140)。**引用前に要確認**
- GX Works3: 2014年の説明会時点で*逆に使いにくいものになって*いたという評 〔利用者/企業ブログ〕〔検索要約〕**2014年で古い、参考のみ** — [infortec](http://www.infortec.co.jp/blog/archives/Item_date/2014/09)
- 反対意見: 三菱の新しいソフトは評判ほど遅くない、旧版より軽快、という記事もある。ただし題名は**GT Works3（表示器用）**でGX Works3ではない 〔利用者〕〔検索要約〕 — [pmcladder](https://www.pmcladder.info/%E5%88%B6%E5%BE%A1%E3%83%BB%E8%A8%AD%E8%A8%88%E3%83%BB%E3%82%BD%E3%83%95%E3%83%88%E3%83%BB%E3%83%8F%E3%83%BC%E3%83%89/223)
- Sysmac Studio: CX-Programmerとあまりに違いなじめない、という声。CX-Programmerの作り込みやすさを引き継いでほしいという要望。一方、モーションやロボットまで1本で扱えて重宝するという評価 〔利用者（コメント欄）〕〔検索要約〕日付不明 — [三菱とOMRONとKEYENCEの違い](https://plc-memo.com/difference/)
- Sysmac Studio / CX-One: 機種で使い分けが必要で、Sysmac Studioは全面的な代替ではない。.cxpの変換ツールは確認できないとされる 〔集約〕〔検索要約〕 — [選定](https://industrialmonitordirect.com/blogs/knowledgebase/does-sysmac-studio-replace-cx-one-for-the-nj501-1500) / [変換](https://industrialmonitordirect.com/blogs/knowledgebase/converting-omron-cx-programmer-cxp-to-sysmac-studio)

#### ライセンス・価格
- KV STUDIO Ver.12 (KV-H1J-DL): 182,000円(税抜)。体験版は同一PCに1回、起動50回まで 〔集約〕〔検索要約〕 — [ITトレンド](https://manufacture.it-trend.jp/plc-programming-software/keyence-kv-studio/)
- GX Works3: 通常ライセンスは1台、サイトライセンスは同一法人・同一事業所内で台数無制限 〔メーカー〕〔検索要約〕 — [GX Works3カタログ](https://dl.mitsubishielectric.co.jp/dl/fa/document/catalog/plceng/l08333/l08333e.pdf)
- GX Works3 サイトライセンス: 150,000円(税別、2026年時点)という記事 — [mechatro-labo](https://mechatro-labo.com/sequence-plc-gxworks3-install/)。別の教材販売サイトでは104,500円表示 — [kyozai.biz](https://www.kyozai.biz/smp/item/ES062C.html)（条件・税の扱いが異なる可能性）〔利用者/販売店〕〔検索要約〕
- Sysmac Studio: 1ライセンスで自社のPC2台に入れられるが、**同時起動は禁止** 〔メーカー〕〔検索要約〕 — [オムロンFAQ05865](https://faq.fa.omron.co.jp/tech/s/article/faq05865)
- Sysmac Studio フルエディション: 税抜369,940円の掲載（参考価格。ライセンス数は型式ごとに異なるため要確認）〔販売店〕〔検索要約〕 — [RS](https://jp.rs-online.com/web/p/software/2662773)

### Inferences
- **軽さは差別化になる。** 小さなWebツールは、全件の一括読込みを避け、見えている行だけ更新すれば、最大の共通不満を避けられる。
- **強制は「常時見える件数」と「1回で全解除」が必須。** KVの点滅表示とSysmacの切断時解除は参考になる。ただしWebではブラウザが突然閉じるため、切断時の扱いは制御側（サーバー側）で決める必要がある。切断時の自動解除が安全かは設備次第。
- **同じキー・同じボタンに、モードで別の意味を持たせない**（KVの「/」の例）。
- **IPアドレス等を二度入力させない。設定の書込み先を分けない**（三菱iQ-R EtherNet/IPの例）。機器は「探す→一覧→追加」を基本にし、見つからない時の手動追加も残す。
- **書込みでは「何が書かれないか」も表示する**（コメント転送漏れの例）。差分一覧→確認→書込みはSysmacの同期が手本。
- **既定値で大事な情報を隠さない**（GX Works3のバッファメモリの例）。一覧画面そのものに検索窓を置く（KVクロスリファレンスの例）。

### Gaps
- KV STUDIOの強制が、ソフト終了・PLC電源OFF後も残るかは未確認。三菱の強制登録がSTOP・電源OFFで残るかも同様。
- 日本語の「強制解除を忘れて事故・トラブル」という具体的な体験談は見つからなかった。
- 日本語の「先祖返り（古い版の上書き）」の体験談も見つからなかった。
- ライセンス認証の手間への利用者の不満は見つからなかった（価格・条件のみ）。
- CX-Programmer単体の近年の評判はコメント欄の断片のみ。
- 三菱FX5のEtherNet/IP、CC-Link IEF Basic設定の使い勝手は情報なし。

## 2. KV STUDIOのドライブレコーダ／リプレイと、ユニットアラームからのジャンプは実際に何をするか

### Takeaway
ドライブレコーダ（正式な画面名は「運転記録」）は、トリガ前後のデバイスの**変化点**とイベントをSDカード等に残し、KV STUDIOのリプレイモードでラダーと一緒に再生する機能。アラームからのジャンプは、利用者ブログでは確認できたが、キーエンス自身の説明は見つけられなかった。

### Cited Findings

#### ドライブレコーダ／リプレイ
- 設定したトリガの前後について全デバイスの変化をラダーと共に記録し、再生できる。だんまり停止など再現しにくいトラブルも自動で保存する、とメーカーは説明 〔メーカー〕〔検索要約〕 — [KV-8000製品ページ](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)
- 記録したデータはタッチパネル(VT5-WX)でも再生できる 〔メーカー〕〔検索要約〕 — [KV-8000製品ページ](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)
- KV REPLAY VIEWER: KV-8000から運転記録を読み出し、リプレイモードで再生するための専用ソフト。再生側ではラダーやデバイス値を編集できない（後半の制限がビューアとKV STUDIOのリプレイのどちらについての記述かは要確認）〔メーカー〕〔検索要約〕 — [キーエンスFAQ2769](https://www.keyence.co.jp/support/user/controls/faq/answer.jsp?faq_id=2769)
- 設定手順: 「運転記録/リプレイ」→「運転記録設定」→「新規」。収集期間（保存先・トリガ前後の時間・トリガ条件）と記録対象デバイスを指定し、PLCに書き込むと開始。運転記録モニタが「収集中」なら有効 〔利用者〕〔検索要約〕 — [momomo-97 設定方法](https://momomo-97.com/how-to-set-the-kv-studio-drive-recorder/) ほか（要約は複数記事を統合）
- SDカード内のrecord.TMNをダブルクリックするとKV STUDIOがリプレイモードで開く。イベント/エラー履歴の行をクリックすると、その発生時点へ再生位置が移る 〔利用者〕〔検索要約〕 — [momomo-97 確認方法](https://momomo-97.com/how-to-check-the-kv-studio-operation-record-drive-recorder-file/)
- 記録するのは変化点なので、記録できる長さは使い方で変わる。公式の時間はなく、ある利用者の体感で停止中約2時間、稼働中約10分 〔利用者〕〔検索要約〕 — [iwashi-ocean ドライブレコーダ](https://iwashi-ocean.com/kv8000-drive/)。同じサイトの別記事は「1分程度なら余裕」と記す — [KV8000雑感](https://iwashi-ocean.com/kv8000-kansou1/)
- 必要環境: KV-8000とKV STUDIO Ver.10以降 〔利用者〕〔検索要約〕 — [denkisekkeijin](https://denkisekkeijin.com/keyence_plc/kv_8000/kv8000_drive_recorder/)
- 対応機種は情報が食い違う。「KV-8000のみ」(2024年8月時点の記事) と「KV-8000とKV-X」の記事がある 〔利用者〕〔検索要約〕 — [syukumemo](https://syukumemo.com/kv-8000-driverecorder/) / [fa-techlab](https://fa-techlab.com/keyence-drive-recorder-setup/)（どちらがどちらの記述かは要約からの推定）。**メーカーの現行説明ではKV-Xのドライブレコーダを前提にしており、KV-Xも対応と見るのが妥当** — [KV Intelligence発表](https://www.keyence.co.jp/news-events/20261102-kv-intelligence.jsp)
- 利用者の評価: 使いやすく便利。欠点は画面を開くのが遅いこと 〔利用者〕〔検索要約〕 — [KV8000雑感](https://iwashi-ocean.com/kv8000-kansou1/)

#### AIによる停止原因調査（2026年11月、KV-Xのみ）
- 「KV Intelligence」の「ディープデバッグ」: 「設備停止原因を教えて」のように文章で聞くと、ドライブレコーダの記録を正常時と比べ、カウント差やON/OFF時間のずれから原因候補を優先度順に出す。例: *1分前、センサ入力が4回反転（チャタリング）*。根拠のタイムチャートは1クリックで開ける。対応はKV-X550/530/520/500 〔メーカー〕〔検索要約〕 — [発表](https://www.keyence.co.jp/news-events/20261102-kv-intelligence.jsp) / [製品紹介](https://www.keyence.co.jp/ss/products/controls/kv-intelligence-pr/)
- 発売日は11月16日とする報道がある 〔報道〕〔検索要約〕 — [highneeds](https://www.highneeds.jp/news/keyence-kv-intelligence-plc-ai-agent-20261102)。実利用での精度評価は未発見

#### ユニットアラームからのジャンプ
- ユニットアラームが出た時、*ソフトの指示に従ってクリックしていけば*、アラームの解説から、異常が起きているコードの行まで移動できる 〔利用者〕〔検索要約〕2021年頃と推定 — [KV8000雑感](https://iwashi-ocean.com/kv8000-kansou1/)
- 関連するメーカー説明: 「CPUエラー W128 ラダーエンザン」（演算エラー）は、[モニタ/シミュレータ]→[エラーモニタ]で詳細と発生箇所を確認できる。CM5157にエラーコード、CM5159〜5160に発生箇所が入る。対象はKV-5500/5000/3000 〔メーカー〕〔検索要約〕 — [キーエンスFAQ20232](https://www.keyence.co.jp/support/user/controls/faq/answer.jsp?faq_id=20232)
- ユニットモニタのエラークリアで、ドライバのアラームと軸エラーをまとめて解除できる（MECHATROLINK-III位置決めユニットの例）〔他社メーカー〕〔検索要約〕 — [オリエンタルモーターFAQ Q492](https://www.orientalmotor.co.jp/ja/support/faq/0492)

### Inferences
- 小さなツールで真似る価値が高いのは映像的な再生そのものより、①変化点だけ残す記録、②止まった瞬間を起点にした前後の保存、③履歴の行を押すとその時刻へ飛ぶ、の3点。
- アラーム表示は「コード＋意味＋該当箇所へのリンク」を1組にする。

### Gaps
- 「ユニットアラームからラダー該当行へのジャンプ」をキーエンスが何と呼び、どのアラームで働くかは未確認（メーカー資料を読めなかった）。
- 記録容量・最大時間・サンプリング周期の公式値、スキャンタイムへの影響は未確認。

## 3. 「なぜ機械が止まったか」を各ツールはどう助けるか

### Takeaway
PLC自身の異常（エラーコード・履歴）はどのツールも調べられる。しかし「条件がそろわず動かない」停止は、基本的に人がラダーをコイルから逆にたどる作業で、これを自動化・時系列化する機能が近年の差別化点になっている（キーエンスの運転記録/AI、三菱のデータフロー解析/システムレコーダ）。

### Cited Findings

#### 共通の現場の手順
- 動かない出力コイルがONかを見て、OFFならそのコイルの条件を上流へたどる 〔利用者〕〔検索要約〕 — [plckouza](https://plckouza.com/st2/st2_1_5.html)
- 表示器の異常名から対応する故障フラグを探し、その条件を追う 〔利用者〕〔検索要約〕 — [note 森野アサ](https://note.com/morimori_morino/n/n8e0bc39db715)（帰属は要約からの推定）
- クロスリファレンスは入口にすぎない。*一覧に出た場所を見ただけで原因が分かるわけではありません。* 〔利用者〕〔検索要約〕 — [denkicontrol](https://denkicontrol.com/articles/gx-works3-cross-reference-basic.html)
- 利用者が「GX Works3を開かずにラダーを追う」ためのCLI/MCPサーバーを自作した例がある 〔利用者〕〔検索要約、題名のみ確認〕 — [Zenn purinzan](https://zenn.dev/purinzan/articles/gx-works3-ladder-cli-mcp)

#### キーエンス KV STUDIO
- エラーモニタ（詳細と発生箇所）→運転記録のリプレイ→（KV-Xのみ）AIのディープデバッグ、という段階。詳細と出典は第2章。[FAQ20232](https://www.keyence.co.jp/support/user/controls/faq/answer.jsp?faq_id=20232) / [KV-8000](https://www.keyence.co.jp/products/controls/plc-building/kv-8000/)
- リレーションマッピングがクロスリファレンスとは別に便利、という評価 〔利用者〕〔検索要約〕 — [KV8000雑感](https://iwashi-ocean.com/kv8000-kansou1/)

#### 三菱 GX Works3
- 診断: CPU診断・ユニット診断でエラーコードを確認し、イベント履歴で各ユニットのエラーと**人の操作**を時系列で見る。*イベント履歴を確認することでエラー以外の情報も見れます* 〔利用者〕〔検索要約〕 — [Qiita firesign2023](https://qiita.com/firesign2023/items/6bc83fb56866581a935f) / [note thomasfa](https://note.com/thomasfa/n/n5012c8cbd40c)
- エラージャンプ: *ジャンプ先が見つかりません*と出る場合があると個人記事が記載。メーカーの改善履歴にも、データ名8文字以上のプログラム等で不正なメッセージが出る問題の修正がある 〔利用者・メーカー〕〔検索要約〕 — [改善履歴](https://dl.mitsubishielectric.co.jp/dl/fa/software/update/plc/0000000378/o_file/record.html) / [note thomasfa](https://note.com/thomasfa/n/n5012c8cbd40c)（個人記事側の帰属は推定）
- データフロー解析でデバッグ工数を短縮、とメーカーが設備トラブル時の活用として紹介 〔メーカー〕〔検索要約〕 — [活用術 Vol.1](https://www.mitsubishielectric.co.jp/fa/solutions/tips/assets/pdf/gxw3_vol1.pdf)
- システムレコーダ: 異常時に稼動状態を*まるごと記録*し*かんたん解析*する。録画はGX VideoViewer、波形はGX LogViewerと、見るソフトが分かれる 〔メーカー〕〔検索要約〕 — [システムレコーダ カタログ](https://dl.mitsubishielectric.co.jp/dl/fa/document/catalog/plcr/l08724/l08724g.pdf)
- GX Works3本体にサンプリングトレースがなく、波形はGX LogViewerで見るという利用者記事 〔利用者〕〔検索要約〕版不明 — [intrefastudio](https://intrefastudio.com/1171)。別に「リアルタイムモニタ」機能の記事もある — [Qiita](https://qiita.com/firesign2023/items/fc80d0288cf766b5097e)

#### オムロン Sysmac Studio
- オンライン接続後、[ツール]→[トラブルシュート、イベントログ]で異常情報を自動収集し、内容と要因を表示 〔メーカー〕〔検索要約〕 — [オムロンFAQ05929](https://faq.fa.omron.co.jp/tech/s/article/faq05929)
- 重い異常（全停止レベル）はツールやHMIからは解除できず、原因を除いてから電源再投入またはコントローラリセットが必要 〔メーカー〕〔検索要約〕 — [W503マニュアル](https://files.omron.eu/downloads/latest/manual/en/w503_nj_nx-series_troubleshooting_manual_users_manual_en.pdf?v=28)
- 時系列の確認はデータトレース 〔メーカー〕〔検索要約〕 — [W501マニュアル](https://files.omron.eu/downloads/latest/manual/en/w501_nj_nx-series_cpu_unit_software_users_manual_en.pdf?v=3)

### Inferences
- 小規模ツールで最も効くのは「止まっている出力（または工程）を選ぶと、いま満たされていない条件だけを出す」画面。既存ツールで人が手作業でしていることの置き換えになる。
- イベント履歴には異常だけでなく、人の操作（書込み・強制・設定変更）も同じ時系列に並べる。
- 異常の表示には「この画面で解除できるか、原因を除いて再起動が要るか」を書く。
- 記録・履歴・波形を別ソフトに分けず、1か所で見せる。
- ジャンプ先が見つからない場合の代わりの表示（名前と番号だけでも出す）を用意する。

### Gaps
- Sysmac Studioで停止原因を調べた日本語の実体験談は見つからなかった。
- 三菱のデータフロー解析・システムレコーダの利用者評価は見つからなかった（メーカー説明のみ）。
- 3製品を「停止原因の特定」で直接比べた記事は見つからなかった。
