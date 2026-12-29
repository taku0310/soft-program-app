# Siemens TIA Portal / STEP 7 Classic と Rockwell Studio 5000 / Logix Echo の使い勝手

**読み方(必読)**
- 調査日: 2026-12-29。**本メモの全項目が「検索要約のみ」**。本文を読めたページは0件である(plctalk.net、support.industry.siemens.com、docs.tia.siemens.cloud、rockwellautomation.com、dmcinfo.com、industrialmonitordirect.com への取得はすべて ENOTFOUND)。
- 〈 〉内の英文は**検索要約に出てきた語句**で、原文と一字一句同じかは未確認。**引用符つきの引用として報告書に載せないこと**。
- 種別: 【利用者】=フォーラム投稿、【メーカー】=公式文書、【集約】=第三者ブログ・比較サイト。
- 投稿日・版は分かるものだけ記載。「時期不明」は確認できなかったもので、直近5年以内とは限らない。
- 「出所はスレッド候補」とあるものは、要約が複数スレッドをまとめており、どの投稿か特定できていない。
- Reddit は検索ツールが対象外(アクセス不可)で、**r/PLC の意見は1件も含まない**。

## 1. 利用者は何を褒め、何に不満を持つか(監視、強制、I/Oツリー、機器設定、転送、版、速度、ライセンス)

### Takeaway
TIA Portal は診断と一体感が褒められ、重さ・画面の煩雑さ・版の縛りが嫌われる。Studio 5000 は画面の分かりやすさとオンライン編集の感覚が褒められるが、v34以降のオンライン時の遅さと、版ごとの別インストールが嫌われる。強制は両者とも「PCを外してもコントローラ側に残る」点が危険の核で、Rockwell は「値がある」と「有効である」を分けて示す。

### Cited Findings

**全体の評価**
- 【利用者】TIA は STEP 7 Classic より〈massive improvement〉、使いやすさは〈light-years ahead〉という肯定意見と、遅いという否定意見が並存する(V15前後、時期不明。出所はスレッド候補) — [TIA v15 と 5.6 の比較](https://www.plctalk.net/forums/threads/how-well-does-tia-v15-compare-to-step7-5-6.122771/)、[the good, the bad and the ugly](https://www.plctalk.net/forums/threads/tia-portal-the-good-the-bad-and-the-ugly.93147/)
- 【利用者】TIA を複数ツール中の最下位、Studio 5000 を2位とした投稿。理由は〈bloated and heavy〉と相互参照の表示。別の人は画面を〈clunky〉、ウィンドウやダイアログの手順が多く大規模案件では面倒と評価(約9年前の古い意見) — [最終的な意見は?](https://www.plctalk.net/qanda/showthread.php?t=107323)
- 【利用者】Studio 5000 は画面の使い方が効率的で見た目と操作感が最良、TIA は単純な作業が複雑(時期不明) — [Migration from Siemens to Rockwell](https://www.plctalk.net/qanda/showthread.php?p=920940)
- 【利用者】逆に TIA のほうが Studio 5000 より良いとする意見もある — [最も使われるPLCは?](https://www.plctalk.net/forums/threads/what-are-the-most-commonly-used-plcs-today.118703/)
- 【利用者】Siemens から移った人は〈AB just works〉で、以前のような通信やファームウェアの問題がないとし、TIA は Studio 5000 に比べ〈so slow now〉とする発言もある。一方、Siemens の〈diagnostics is excellent〉、自作案件への診断追加も〈super easy〉との評価もある(出所はスレッド候補、時期不明) — [Rockwell v Tia Portal](https://www.plctalk.net/forums/threads/rockwell-v-tia-portal.121862/page-2)、[Rockwell から Siemens への移行相談](https://plctalk.net/threads/advice-needed-siemens-from-rockwell-move.108828)
- 【集約】G2 で Studio 5000 は 4.4/5(50件)。TIA の対応ページは見つからず比較不可 — [G2](https://www.g2.com/compare/labview-vs-studio-5000)

**オンライン監視**
- 【利用者】良い点(Siemens): 呼び出し元を指定して、ファンクションブロックの**特定のインスタンス**を監視できる。Rockwell のエディタにはないとの発言(v34の話題のスレッド) — [V34 の話題](https://www.plctalk.net/forums/threads/any-news-on-studio-5000-designer-v34-yet.129997/page-6)
- 【利用者】注意点(Classic): 呼び出し元の指定は、同じFBから同じブロックを複数回呼ぶ場合に効かないことがある。インスタンスDBを直接見る。インスタンスDBが古いと表示がおかしくなる(古いスレッド) — [Step 7 V5.5 monitoring FB online](https://www.plctalk.net/forums/threads/step-7-v5-5-monitoring-fb-online.76763/)、[Monitor in FC](https://www.plctalk.net/forums/threads/monitor-in-fc-siemens.32789/)
- 【利用者】悪い点(Rockwell): v36以降の CompactLogix(v36、v38)でオンラインにするのに 10〜60秒かかる(比較的新しいスレッド) — [v36+ running slow while online](https://www.plctalk.net/forums/threads/studio-5000-v36-running-slow-while-online.149915/)
- 【利用者】悪い点(Rockwell): v34以降は検索・置換とモジュールのプロパティを開くのが非常に遅い — [v34 and later responsiveness](https://www.plctalk.net/forums/threads/studio-5000-v34-and-later-responsiveness.142324/)
- 【利用者】悪い点(Rockwell): オンライン編集の "Finalizing" で固まり強制終了が必要 — [Very slow interface while online](https://www.plctalk.net/forums/threads/very-slow-studio-5000-interface-while-online.117041/)。CompactLogix の編集に 5〜10分 — [VERY Laggy](https://www.plctalk.net/forums/threads/studio-5000-very-laggy.111447/page-2)(いずれも古めで時期不明)
- 【利用者】遅さの原因として v28以降が使う Adobe Acrobat のサービス(一部の版で修正済み)、RSLinx と FactoryTalk Linx の同時動作が挙がる(出所はスレッド候補) — [Very slow interface while online](http://www.plctalk.net/qanda/showthread.php?t=117041)

**ウォッチ表**
- 【利用者】良い点(TIA): 表にタグを足して監視ボタンを押すだけ。DB内の値も変更できる。オンライン中にオペランドを右クリックして Modify Operand でも変更できる — [TIA Portal: change tag value](https://www.plctalk.net/forums/threads/tia-portal-change-tag-value.105562/)、[PLCSIM で値を変える方法](https://www.plctalk.net/forums/threads/s7-plcsim-whats-the-correct-way-to-modify-values.139124/)
- 【利用者】悪い点(TIA): 便利だが〈still limited〉。タグ参照を含む表がほしいという機能要望が出ている — [Feature Request: Table with tags reference](https://support.industry.siemens.com/forum/WW/en/posts/feature-request-table-with-tags-reference/206947?page=0&pageSize=10)
- 【利用者】悪い点(TIA): PLCSIM の I/O はTIA側のウォッチ表で変更できず、PLCSIM 側に同じ表を作る必要がある — [Siemens フォーラム 261756](https://support.industry.siemens.com/forum/ww/en/posts/can-t-modify-i-o-values-using-watch-table-with-plcsim/261756)
- 【利用者】悪い点(Studio 5000): Quick Watch の一覧を単体で書き出し・読み込みできない。一覧をファイルで直すにはL5K/L5X経由の再ダウンロードが要るとされる。回避策は、呼ばれない専用ルーチンに見たいタグを並べること — [Import Watch Window?](https://www.plctalk.net/forums/threads/studio-5000-import-watch-window.136216/)

**強制(フォース)と、忘れられた強制**
- 【メーカー】Rockwell の FORCE LED は3状態。消灯=強制値なし、点滅=強制値はあるが無効、点灯=強制が有効(**値はないこともある**) — [1756-PM004](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)
- 【メーカー】5580 も黄の点滅・点灯で同じ区別。有効にした瞬間、既存の強制値がすべて効く — [5580 状態表示](https://www.rockwellautomation.com/en-hu/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/status-indicators/controller-status-indicators.html)
- 【メーカー】オンラインツールバーは I/O強制と SFC強制を別々に、Enabled/Disabled と Installed/None Installed で示す。強制はPCでなくコントローラが保持し、**PCを外しても残る**。1つ消しても「有効」は残り、次に入れた強制は即座に効く(出所はRockwell文書の候補) — [1756-PM004](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)、[Enable All I/O Forces](https://www.rockwellautomation.com/en-il/docs/studio-5000-logix-designer/37-00/contents-ditamap/studio-5000-logix-designer/navigating-the-application/-product_name_rsl5k--application-main-window/-product_name_rsl5k--application-commands/io-forcing---enable-all-i-o-forces-command.html)
- 【メーカー】強制が有効なプロジェクトをダウンロードすると、完了後に有効・無効のどちらにするか尋ねる(出所は同上の候補) — [1756-PM004](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm004_-en-p.pdf)
- 【利用者】「有効だが値なし」が最も危ない。確認を忘れて次の強制を入れると即座に効く — [Forces Grayed Out](https://plctalk.net/threads/forces-grayed-out.122119/page-2)
- 【利用者】探し方: 検索の "Find All Forces"、タグ一覧の Force Mask 列。HMI表示用には GSV の ForceStatus。古い RSLogix 5000 は "No Forces"/"Forces" の2択だった(出所はスレッド候補) — [how to find forces](https://www.plctalk.net/forums/threads/how-to-find-forces-in-rslogic-5000.67838/)、[Forces in Studio 5000](https://www.plctalk.net/forums/threads/forces-in-studio-5000.138182/)、[FactoryTalk Force Bit](https://www.plctalk.net/threads/factorytalk-force-bit.116377/)
- 【利用者】不満: ルーチンもタグも消したのに "SFC Forces Enabled" が点滅し続け、検索しても何も出ない。"Remove All SFC Forces" で解消(出所は上記スレッドの候補) — [Find All Forces button](http://www.plctalk.com/qanda/showthread.php?p=708923)
- 【メーカー】TIA: 強制表の Start or replace forcing と Stop forcing で操作する — [S7-1200 強制表](https://docs.tia.siemens.cloud/r/simatic_s7_1200_manual_collection_enus_20/online-and-diagnostic-tools/monitoring-and-modifying-values-in-the-cpu/forcing-values-in-the-cpu/using-the-force-table)
- 【集約】S7-1500 の強制は TIA を閉じても、電源を入れ直しても残る(**メーカー文書では確認できず**) — [tryplc](https://tryplc.com/learn/st/testing-and-debugging)
- 【利用者】S7 で黄の MAINT LED が点いた原因は強制が有効なこと。強制表を見て解除せよとの回答。つまり**強制専用でなく「保守要求」と同じ灯り**で気づく — [maintenance demanded error](https://support.industry.siemens.com/forum/WW/en/posts/maintenance-demanded-error/138578?page=0&pageSize=10)
- 【メーカー】CPU 1516 の説明書も、MAINT LED に影響する事象として強制を挙げる(点灯の組み合わせは未確認) — [CPU 1516-3](https://cache.industry.siemens.com/dl/files/914/59191914/att_915307/v1/s71500_cpu1516_3_pn_dp_manual_en-US_en-US.pdf)。**矛盾**: 専用の force LED が点くとする集約記事もある — [集約記事](https://industrialmonitordirect.com/blogs/knowledgebase/siemens-tia-portal-force-table-how-to-force-plc-tags)
- 【メーカー】S7-1200 G2 は空のメモリカードを挿すと、プログラムと一緒に**強制値もカードへ写す**(強制がカードとともに移りうる) — [S7-1200 G2 マニュアル](https://support.industry.siemens.com/dl/files/011/109972011/att_1308257/v1/S71200_G2_system_manual_en-US.pdf)

**I/Oツリーの故障表示**
- 【メーカー】Studio 5000: 接続が切れたモジュールに黄の三角と「!」。プロパティの Connection タブに故障コードと説明が出る。オンラインヘルプでコード検索もできる — [1756-UM009](https://literature.rockwellautomation.com/idc/groups/literature/documents/um/1756-um009_-en-p.pdf)、[5094-UM005](https://literature.rockwellautomation.com/idc/groups/literature/documents/um/5094-um005_-en-p.pdf)
- 【メーカー】TIA: プロジェクトツリーの診断アイコンの右下に、比較結果の小さな記号を重ねる。下位のどこかに差があることを示す記号は上位の階層に出る — [診断記号の説明](https://docs.tia.siemens.cloud/r/simatic_et_200clean_manual_collection_frfr_20/function-manuals/diagnostics-function-manuals/diagnostics/configuring-and-determining-system-diagnostics/options-for-displaying-system-diagnostics/diagnostics-information-in-step-7/explanation-of-diagnostics-symbols)

**EtherNet/IP・PROFINET の機器設定**
- 【利用者】つまずき(Siemens): プロジェクトに機器名を付けても実機は知らない。実機への名前の割り当てが別に要る — [Siemens フォーラム 139488](https://support.industry.siemens.com/tf/ww/en/posts/ethernet-communication-through-switch/139488)
- 【メーカー】ネットワークビューで線を右クリックし Assign device name、見つかった機器の一覧から選ぶ。規則に合わない名前は TIA が自動変換し、変換後の名前が機器に入る — [診断ガイド](https://support.industry.siemens.com/cs/attachments/98210758/98210758_User_defined_diagnostics_DOC_V34_en.pdf)、[V20 名前とIPの割り当て](https://docs.tia.siemens.cloud/r/en-us/v20/editing-devices-and-networks/creating-configurations/configuring-profinet-io/configure-profinet-io/addressing-profinet-devices/assigning-the-device-name-and-ip-address)
- 【利用者】良い点: 名前やGSDMLの版の不一致も、TIAのオンライン診断は〈very good diagnostics〉でたいてい原因に届く(時期不明) — [Profinet problem](https://www.plctalk.net/forums/threads/profinet-problem.138197/)
- 【利用者】つまずき(Rockwell): 専用プロファイル(AOP)がない機器は Generic Ethernet Module で登録し、アセンブリ番号やサイズの間違いが不通の原因になる(出所はスレッド候補) — [EDS not registered](http://www.plctalk.net/qanda/showthread.php?p=753083)、[SMC SI unit](https://plctalk.net/threads/need-help-for-smc-si-unit.121197)
- 【利用者】つまずき(Rockwell): AOPを入れても不通。I/O構成の**リビジョン**を実機に合わせたら通った。実機の値は別ツール RSLinx で調べた — [Stratix 5700](https://www.plctalk.net/forums/threads/stratix-5700-vs-studio-5000.138924/)

**転送・オンライン変更**
- 【メーカー】S7-1200(V4以上)/1500 は、最適化アクセスのブロックで予備領域を使えば STOP も再初期化もなしに変更を入れられる。FB/DB の既定の予備は 100バイト — [ID 76278125](https://support.industry.siemens.com/cs/document/76278125/download-blocks-without-putting-the-s7-1200-s7-1500-cpu-in-stop?dti=0&lc=en-MU)
- 【利用者】不満: その機能を有効にしたDBでは、既存タグの改名や型変更ができない — [S7-1500 reinitialization](https://www.plctalk.net/forums/threads/s7-1500-reinitialization-of-data-blocks-tag-tables.114563/)
- 【利用者】オンライン変更と立ち上げ時の遅さが、v5.6 と比べた最大の問題との声 — [TIA v15 と 5.6 の比較](https://www.plctalk.net/forums/threads/how-well-does-tia-v15-compare-to-step7-5-6.122771/)
- 【利用者】流儀の違い: Siemens はオフラインで直し、変えたブロックだけ転送する — [Siemens online edits](https://www.plctalk.net/forums/threads/siemens-online-edits.122040/)。Rockwell の AOI は稼働中のオンライン変更に向かない — [Rockwell v Tia Portal](https://www.plctalk.net/forums/threads/rockwell-v-tia-portal.121862/page-2)
- 【利用者】S7-300 はコメントもシンボルもCPUに残らないが、S7-1500 はコメントとシンボルごと吸い上げられる — [TIA V13 S7-300 tags](https://www.plctalk.net/forums/threads/tia-portal-v13-s7-300-tags.124175/)
- 【集約】Rockwell は v21以降、コメントをコントローラに保存できる。無効のままダウンロードされた実機からは戻らない — [集約記事](https://industrialmonitordirect.com/blogs/knowledgebase/uploading-rslogix-5000-projects-stamps-change-log)

**版の互換性**
- 【利用者】TIA V17 は V16 のプロジェクトを、更新せずには開けない — [Siemens フォーラム 276790](https://support.industry.siemens.com/tf/ww/en/posts/tia-porta-v17-cannot-open-v16-and-v17-open-button-greyed-out/276790)。V20 で開くと V20 に移行され、古いままの実機に繋ぐには旧版を並べて入れる(出所はスレッド候補) — [Getting back in the swing of siemens](https://www.plctalk.net/forums/threads/getting-back-in-the-swing-of-siemens.145153/)
- 【メーカー】V19 Update 2 または V18 Update 4 を入れると、入っている旧版(V14〜V18)が開けなくなる不具合を Siemens が認めた。対処は最新の Cloud Connector を入れること — [ID 109972630](https://support.industry.siemens.com/cs/document/109972630/tia-portal-crash-when-opening-previous-versions-after-v19-update-2-or-v18-update-4-installation?dti=0&lc=en-WW)
- 【利用者】WinCC Professional を除き、多くの部品は複数の版を並べて入れられる — [Windows 10 and Multiple Versions of TIA](https://support.industry.siemens.com/forum/WW/en/posts/windows-10-and-multiple-versions-of-tia/202333)
- 【利用者】Classic: 古い設備は STEP 7 V5 なら今も簡単にオンラインにして直せる。TIA への移行には機械の停止が要る(出所はスレッド候補) — [Help with Siemens software](https://www.plctalk.net/qanda/showthread.php?p=940138)
- 【利用者】Rockwell は主要なファームウェア版ごとに別インストール。数が多いと時間がかかり、新しい版が古い版を遅くするとの声もある — [Multiple versions of Logix 5000](https://www.plctalk.net/forums/threads/multiple-versions-of-logix-5000.136315/)。ファームウェアを戻すのは容易だが、プログラムを古い版へ戻すのは難しく L5K 経由になる — [older firmware](https://www.plctalk.net/forums/threads/making-studio-5000-work-with-older-firmware.132441/)

**速度・安定性**
- 【利用者】TIA は STEP 7 Classic の〈100 times slower〉との誇張気味の声(古い)。V17 の遅さではウイルス対策や WMI タスクの確認が助言された — [Why Tia Portal is deadslow](https://support.industry.siemens.com/forum/ww/en/posts/why-tia-portal-is-deadslow/72280?page=1&pageSize=10)、[Slow operation of TIA PORTAL](https://support.industry.siemens.com/forum/WW/en/posts/slow-operation-of-tia-portal/272467)
- 【利用者】V15.1 で約2週間に1回落ちる人と、2年で1回だけの人がいる。こまめな保存とSSD・十分なRAMが助言(出所はスレッド候補) — [TIA v15 と 5.6 の比較](https://www.plctalk.net/forums/threads/how-well-does-tia-v15-compare-to-step7-5-6.122771/)

**ライセンス**
- 【集約】価格の記載は互いに矛盾する(TIA 1,500〜15,000ドルと 2,500〜5,000ドル超、Studio 5000 2,000〜20,000ドルと 1,000〜3,000ドル超)。**数値は使わないほうがよい** — [plccode.ai](https://plccode.ai/studio-5000-and-tia-portal-licensing-and-cost)、[maskcontrols](https://maskcontrols.com/blog/siemens-tia-portal-vs-allen-bradley-studio-5000-guide/)
- 【利用者】TIA は新しい版のライセンスで旧版も使えるとの回答(例: V16 のライセンスで V15.1) — [TIA Older Versions](https://www.plctalk.net/forums/threads/tia-older-versions.130187/)

**FactoryTalk Logix Echo(シミュレータ)**
- 【利用者】V36以上なら Emulate よりはるかに簡単で速い。コントローラ型式を変えずに済み、I/O を消さなくてよい。CompactLogix も使える。ただし一部をツリー上で禁止(inhibit)する必要がある(出所はスレッド候補) — [RSLogix Emulator 5000](https://www.plctalk.net/forums/threads/rslogix-emulator-5000.144621/)、[rs5000 Emulate](https://www.plctalk.net/forums/threads/rs5000-emulate.139208/)
- 【利用者】Echo は L7x 以下、Emulate は L8x に非対応で対象が分かれる。費用は年約1,600ポンドとの投稿(古い可能性) — [Studio 5000 Logix Emulate](https://www.plctalk.net/forums/threads/studio-5000-logix-emulate.138384/)
- 【メーカー】**Webページ**、モジュール検出、モジュール・外部機器の診断は再現しない — [9310-GR001](https://literature.rockwellautomation.com/idc/groups/literature/documents/gr/9310-gr001_-en-p.pdf)。初期版(1.00.00)には、時間がたつと Logix Designer が切断される既知の不具合があった(後の版での修正は未確認) — [リリースノート](https://compatibility.rockwellautomation.com/GeneratedReleaseNote.aspx?v1=58814)

### Inferences
- 強制の表示は「値の有無」と「有効・無効」の2軸で示し、件数、一覧、一括解除を1か所に置くのがよい。検索で出ないのに点滅が残る Rockwell の例は、表示と一覧が別の情報源だと信用を失うことを示す。
- 強制は「保守要求」など別の警告に混ぜず、専用の帯で常時示すほうがよい。
- 機器設定では「設定上の値」と「実機の値(名前、リビジョン)」を横に並べ、違いを同じ画面で直せると、両社の代表的なつまずきを避けられる。
- ウォッチ表は、保存・書き出し・読み込みを最初から備える価値がある。

### Gaps
- Reddit r/PLC は未調査(アクセス不可)。
- 投稿の正確な日付と版は、本文を開けないためほとんど不明。
- S7-1500 の強制が電源断後も残るかは、メーカー文書で未確認。
- Rockwell のライセンス認証(FactoryTalk Activation)への利用者の意見は見つからず。

## 2. オンラインとオフラインの違いをどう示すか

### Takeaway
TIA はツリーの各ブロックに一致・相違・片側のみの記号を付け、差は上位にも伝える。Studio 5000 は接続時に全体を照合し、合わなければ「アップロードかダウンロードか」を選ばせる。どこが違うかの詳細は別製品の比較ツールになる。

### Cited Findings
- 【メーカー】TIA V20 の比較エディタは、一致、相違、オフラインのみ、オンラインのみ、下位に相違あり、に加えて「**判定できない**」(保護されたCPUで権限がない場合など)を区別する — [比較エディタの概要](https://docs.tia.siemens.cloud/r/en-us/v20/editing-project-data/comparing-project-data/using-the-compare-editor/overview-of-the-compare-editor)、[オフライン/オンライン比較](https://docs.tia.siemens.cloud/r/en-us/v20/editing-project-data/comparing-project-data/comparing-offline/online)
- 【メーカー】ツリーには「下位にハードウェアの差がある」「下位にソフトウェアの差がある」という別々の記号がある — [診断記号の説明](https://docs.tia.siemens.cloud/r/simatic_et_200clean_manual_collection_frfr_20/function-manuals/diagnostics-function-manuals/diagnostics/configuring-and-determining-system-diagnostics/options-for-displaying-system-diagnostics/diagnostics-information-in-step-7/explanation-of-diagnostics-symbols)
- 【メーカー】緑は一致(V10.5 の入門書)。その他の意味はツールチップで示される — [STEP 7 Basic V10.5](https://cache.industry.siemens.com/dl/files/542/40263542/att_829827/v1/GS_STEP7Bas105enUS.pdf)
- 【集約】色の説明は記事ごとに食い違う。「緑=一致、青=片側のみ、橙=内容が相違」とするものと、「橙の三角=相違」「赤/橙=相違」とするものがある。メーカー文書では青と橙の意味を確認できず — [plccode.ai](https://plccode.ai/how-to-compare-two-programs-in-tia-portal)、[集約記事](https://industrialmonitordirect.com/blogs/knowledgebase/tia-portal-s7-1200-fixing-offlineonline-configuration-mismatch)
- 【メーカー】転送時の同期: CPUで消されたブロックは自動で同期できず、両側で食い違う変更は手で直す — [V20 ダウンロード概要](https://docs.tia.siemens.cloud/r/en-us/v20/compiling-and-downloading-plc-programs/downloading-blocks-for-s7-1200/1500-s7-1200-s7-1500/introduction-to-downloading-blocks-s7-1200-s7-1500)
- 【利用者】アップロードやダウンロードの前に比較を実行して差を見るのが習慣 — [synchronize datablock on download](https://www.plctalk.net/forums/threads/tia-portal-synchronize-datablock-on-download.123437/)
- 【メーカー】Rockwell(v37): 自動で照合できないと、開いているプロジェクトがコントローラ内のものと一致しない旨を示す — [Correlate a project](https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/37-00/contents-ditamap/studio-5000-logix-designer/about_rsl5k_project_components/correlate-a-project-with-a-controller.html)
- 【利用者】照合は作成時とダウンロード時の印(スタンプ)の比較から始まる。違えば「新しいファイルへアップロード」「既存ファイルへアップロード」「ダウンロードして上書き」から選ぶ — [Upload project rslogix5000](http://www.plctalk.net/qanda/showthread.php?t=117260)
- 【メーカー】シリアル番号が違うと「別のコントローラかもしれない」と警告する(v37) — [シリアル番号の不一致](https://www.rockwellautomation.com/en-in/docs/studio-5000-logix-designer/37-00/contents-ditamap/studio-5000-logix-designer/about-tool-windows/notification-or-error-messages/offline_project_controller_sn_mismatch.html)
- 【集約】コントローラの変更履歴があふれると差分だけの照合ができず、全体のアップロードになる — [集約記事](https://industrialmonitordirect.com/blogs/knowledgebase/uploading-rslogix-5000-projects-stamps-change-log)
- 【メーカー】5580 の変更検出: ダウンロードや変更のたびに新しい Audit Value ができ、対象の種類をマスクで選べる — [Change Detection](https://www.rockwellautomation.com/en-id/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/develop-secure-applications/change-detection.html)。v30以降は変更の記録がコントローラログにも載る — [1756-PM015](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm015_-en-p.pdf)
- 【メーカー】比較ツールが、同じファイルなのに差ありと出す不具合があった(v10で確認、v11.00.00で修正) — [リリースノート](https://compatibility.rockwellautomation.com/GeneratedReleaseNote.aspx?v1=60854)(3件のうちどのノートかは未特定)
- 【利用者】比較ツールは、LIM命令の下限値の変更など細かい差まで見つける — [Logix Designer Compare Tool](https://www.plctalk.net/forums/threads/logix-designer-compare-tool.146941/)

### Inferences
- 小さなWebツールでも、項目ごとに「一致/相違/片側のみ/**確認できない**」の4状態を持ち、親にも伝えるとよい。色だけに頼ると意味が伝わらない(解説記事ですら食い違う)ので、文字も添える。
- 変更検出の番号を1つ持てば、「前回見た時から変わったか」を安く示せる。
- 上書きの前に、どちらを正とするかを言葉で選ばせ、違う機器への接続はシリアル番号で止める。

### Gaps
- Studio 5000 の接続中の画面で、差が常時どう見えるか(状態表示の細部)は未確認。
- STEP 7 Classic の差の表示は、今回は情報なし。

## 3. 機械が止まった理由をどう探せるか

### Takeaway
「CPUが止まった理由」は、両社ともログ(S7の診断バッファ、Logix の Major Faults)で探せる。「CPUは動いているのに機械が動かない理由」は、Siemens は ProDiag、Rockwell は相互参照とトレンドと自作ロジックに頼る形になる。ProDiag の利用者の声は見つからなかった。

### Cited Findings
- 【メーカー】S7-1500 の診断バッファは発生順で最新が先頭。RUN→STOP の遷移も残る。Online & Diagnostics から開き、STOP中も診断できる — [S7-1500 システム診断](https://support.industry.siemens.com/cs/attachments/68011497/68011497_S7-1500_Diagnose_DOKU_v20_en.pdf)
- 【メーカー】CPU 1513-1 PN は最大1,000件、うち500件が停電後も残る — [技術仕様](https://docs.tia.siemens.cloud/r/simatic_s7_1500_et_200mp_manual_collection_zhcn_21/device-specific-information/central-processing-units/cpu-1513-1-pn-6es7513-1am03-0ab0/technical-specifications/technical-specifications?contentId=1Md6PXHkn9b9BUwQKOusIg)
- 【メーカー】S7-1500 は S7-300/400 よりエラーで STOP になることがずっと少ない — [S7-1500 入門書](https://support.industry.siemens.com/dl/files/272/71704272/att_92235/v1/s71500_getting_started_en-US_en-US.pdf)
- 【メーカー】ProDiag: 監視は**プログラムでなく設定**で行い、ユーザープログラムを変えない。種類はオペランド、インターロック、動作、反応、位置。プログラミング装置なしで操作パネルから診断できる。1プロジェクト最大100個のProDiag FB、1個に1,000監視(V2.0以上) — [ProDiag PLC V6.0](https://support.industry.siemens.com/cs/attachments/109740151/109740151_ProDiag_PLC_DOC_V60_en.pdf)、[ProDiag HMI](https://support.industry.siemens.com/cs/attachments/109740151/109740151_ProDiagHMI_DOC_V2_en.pdf)
- 【利用者】相互参照の限界(Siemens): コードを追うもので**実行を追わない**。同じブロックを別の引数で何度も呼ぶ場合や間接アドレスは出ない(古いスレッド、出所は候補) — [multiple instance block](https://plctalk.net/threads/siemens-s7-multiple-instance-block.59716)、[How to find the references to a DB?](https://www.plctalk.net/forums/threads/how-to-find-the-references-to-a-db.68744/)
- 【利用者】TIA内蔵トレースは信号数とデータ長に限りがあり、自作の記録コードを書く人がいる(出所はスレッド候補) — [Better troubleshooting experience](https://plctalk.net/threads/better-troubleshooting-experience-for-siemens-plcs.141479)
- 【メーカー】Logix: 重故障でロジックが止まり、OK LED が赤点滅。Controller Properties の Major Faults / Minor Faults タブで見て、Clear Majors で消す — [1756-PM014](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm014_-en-p.pdf)、[Clear faults v37](https://www.rockwellautomation.com/en-il/docs/studio-5000-logix-designer/37-00/contents-ditamap/studio-5000-logix-designer/controller-properties/clear-faults.html)
- 【メーカー】キースイッチで消しても**故障の記録は残る**。I/O接続の故障が Major Faults タブに出るのは、モジュール側で「接続失敗で重故障にする」設定にした時だけ。利用者定義の故障は番号990〜999 — [1756-PM014](https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm014_-en-p.pdf)
- 【メーカー】故障コードと対処の表は別のExcelファイルで配布 — [1756-RD001](https://literature.rockwellautomation.com/idc/groups/literature/documents/rd/1756-rd001_-en-p.xlsx)
- 【メーカー】5580 の自動診断は v33以降で既定で有効。機器単位でも切れる — [Automatic Diagnostics](https://www.rockwellautomation.com/en-id/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/troubleshoot-the-controller/automatic-diagnostics.html)
- 【メーカー】Logix Designer のトレンド: タグが多く周期が速すぎるとサンプルが抜け、バッファが小さいと記録が止まる(v38) — [View trend errors](https://www.rockwellautomation.com/en-ua/docs/studio-5000-logix-designer/38-02/contents-ditamap/studio-5000-logix-designer/trends/view-trend-errors.html)。なお要約にある「最大8本」は別製品 View Designer の値 — [Traces](https://www.rockwellautomation.com/en-us/docs/studio-5000-view-designer/10-00/studio-5000-view-designer-help-ditamap/-st5k--view-designer-help/display-data-on-a-trend-chart/traces.html)
- 【利用者】一瞬の異常は、値の飛びをトリガにし、**数十スキャン前から**毎スキャン記録するのが有効 — [PIDE output intermittently](https://plctalk.net/threads/pide-output-changing-to-100-intermittently.133527)
- 【集約】想定外の位置で止まったら、オンライン監視で「最初に偽になった条件」を探す — [zbotic](https://zbotic.in/plc-troubleshooting-common-faults-and-how-to-fix-them/)

### Inferences
- 最上部に「停止の直接原因1件+時刻+対処」を置き、コードと対処を同じ画面に出すと、別ファイルで調べる手間がなくなる。
- 故障を消した後も履歴を残す。通信故障は設定によらず必ず履歴に載せる。
- 「CPUの停止」と「機械の待ち(条件未成立)」は別の問いとして分ける。後者は、待っている条件と、最初に偽になった条件の表示が役立つ。
- トリガ前を含む短い記録が、間欠的な異常に効く。

### Gaps
- ProDiag を実際に使った人の評価、費用への不満は見つからず。
- 診断バッファから該当ブロックへ飛ぶ機能と、古い項目の上書き順は未確認。

## 4. PLC内蔵Webサーバは何を提供し、どう評価されているか

### Takeaway
Siemens は診断・保守・自作ページ・Web API まで広い。不満は証明書とHTTPS、自作ページの更新の手間に集まる。Rockwell 5580 は読み取り専用の診断ページのみで、v33以降は既定で無効。利用者の評価は両社とも少ない。

### Cited Findings

**Siemens**
- 【メーカー】ファームウェア V4.0 で新しいデザインになった。主なページは Overview、Diagnostics、User program、Messages and DataLogs、Maintenance。STEP 7 で有効・無効を選ぶ — [FW V4.0 の案内](https://support.industry.siemens.com/cs/document/109972775/new-firmware-version-v4-0-for-simatic-s7-1500-and-et-200-cpus?dti=0&lc=en-WW)、[Webサーバ説明書](https://support.industry.siemens.com/cs/attachments/109977246/s71500_webserver_function_manual_en-US_en-US.pdf)
- 【メーカー】V4.0 は、プログラムや通信の負荷によるSTOPを調べるための実行時間のグラフ、利用者・役割・権限の一元管理、Web API の拡張を加えた — [FW V4.0 の案内](https://support.industry.siemens.com/cs/document/109972775/new-firmware-version-v4-0-for-simatic-s7-1500-and-et-200-cpus?dti=0&lc=en-WW)
- 【メーカー】CPU構成のバックアップと復元は S7-1500 V2.0以上 — [Webサーバの情報 V20](https://docs.tia.siemens.cloud/r/en-us/v20/configuring-automation-systems/configuring-the-web-server-s7-300-s7-400-s7-1500/information-about-the-web-server-s7-300-s7-400-s7-1500)
- 【集約】ブラウザだけでCPU状態、診断バッファ、変数監視、ファイル取得ができ、立ち上げと遠隔の故障調査に〈very useful〉 — [instrumentationtools](https://instrumentationtools.com/web-server-feature-in-s7-1500-plc/)
- 【利用者】不満: 自作ページの直しにはハードウェア構成の転送、つまり **CPU STOP** が要る。HMIとしての機能は〈very basic〉。S7-1500 の新しいファームウェアでは STOP なしで可能なはずとの補足(S7-1200のスレッド、時期不明) — [User-defined web pages](http://www.plctalk.net/qanda/archive/index.php/t-131869.html)
- 【集約】自作ページはタグを増やすほど読み込みが遅くなる(出所は候補) — [DMC](https://www.dmcinfo.com/blog/28315/siemens-s7-1200-web-server-tutorial-from-getting-started-to-html5-user-defined-pages/)
- 【メーカー】自己署名証明書だと Chrome などがキャッシュを制限する。**IPアドレスを変えるたびに証明書を作り直す**。パスワード付き利用者の管理と診断のCSV保存には、CA署名の証明書が要る。証明書だけではアクセス制限にならない — [Webサーバ説明書](https://support.industry.siemens.com/cs/attachments/109977246/s71500_webserver_function_manual_en-US_en-US.pdf)
- 【利用者】不満: 古い S7-1200 は TLS 1.2 に非対応で、今のブラウザからHTTPSで開けない — [Siemens フォーラム 295772](https://support.industry.siemens.com/forum/pt/en/posts/i-cant-access-the-web-server-on-s7-1200-when-https-is-activated/295772)
- 【利用者】不満: 約30分でログインが切れ、自動取得が再ログインになる(古い1件) — [Siemens フォーラム 110993](https://support.industry.siemens.com/forum/WW/en/posts/s7-1200-web-server-login-problem/110993)

**Rockwell**
- 【メーカー】5580 のページは**読み取り専用**。Home(機器情報、状態、4文字表示とLEDの現在値)、Faults(重・軽故障)、Diagnostics(通信)、Tasks(制御用と通信用のCPU使用率、タスク一覧)、Browse Chassis(同じシャーシのモジュール、バックプレーン、接続の統計) — [Controller Webpages](https://www.rockwellautomation.com/en-id/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/troubleshoot-the-controller/controller-webpages.html)
- 【メーカー】v33以降は**既定で無効**。Controller Properties の Security タブで有効にする。MSG命令でも切り替えられるが、**チェックボックスには反映されず、画面と実際が食い違う** — [無効化](https://www.rockwellautomation.com/en-id/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/develop-secure-applications/disable-controller-webpages-via-logix-designer.html)、[MSGで無効化](https://www.rockwellautomation.com/en-us/docs/technical/logix5000/_online/1756-um543/controllogix-5580-and-guardlogix-5580-controllers-/develop-secure-applications/use-a-cip-generic-msg-to-disable-the-controller-we.html)。冗長構成は非対応 — [1756-UM543](https://literature.rockwellautomation.com/idc/groups/literature/documents/um/1756-um543_-en-p.pdf)
- 【メーカー】1756-EWEB(別モジュール)は自作ページとタグの読み書きができるが、**自作ページは明示しない限りアクセス制限なし** — [ENET-UM527](https://literature.rockwellautomation.com/idc/groups/literature/documents/um/enet-um527_-en-p.pdf)
- 【利用者】EWEB は3世代前のハードウェアで2008年頃からほぼ手が入っておらず、終売と思うとの声(公式の終売情報は未確認) — [1756-EWEB question](https://plctalk.net/threads/1756-eweb-question.86850)、[Set Value Via Webpage](https://www.plctalk.net/forums/threads/control-logix-set-value-via-webpage.130959/)
- 【利用者】不満: EN2T の使用率が100%になると、ping は通るのに診断ページが開けない。**一番見たい時に見られない**(約14年前) — [1756-en2t](https://www.plctalk.net/forums/threads/1756-en2t.74806/)

### Inferences
- 5580 の5ページ構成(概要、故障、通信、タスク負荷、モジュール)は、小さな監視画面の最小構成の手本になる。
- 読み取り専用を基本とし、書き込みは権限を分けて明示的に許す設計が、両社の考えと合う。
- 証明書はIP変更で壊れない運用と、初回接続の案内が要る。
- 高負荷時も状態だけは返せるよう、軽い状態ページを分ける価値がある。
- 画面やページの更新に、制御の停止を伴わせない。

### Gaps
- Webサーバの新デザイン(V4.0)と5580のページに対する利用者の評価は見つからず。
- S7-1500 のWebウォッチ表とモジュール状態ページの、現行版での扱いは未確認。
