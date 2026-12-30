# CLAUDE.md — status-report-app

介護施設の測定結果を評価し「状況報告書」PDF を出力するローカル Web アプリ。
FastAPI + Jinja2 + SQLite。matplotlib(レーダー)/ ReportLab(PDF)。配布は Nuitka standalone(フォルダ配布)。

## 構成

```
run.py                エントリ(app.server.run を呼ぶ)
app/
  config.py           パス解決(frozen/通常・環境変数上書き)
  db.py               SQLite 接続・schema.sql 適用・初回シード
  schema.sql          スキーマ DDL
  domain.py           年代算出(floor→[50,90]クランプ)・★表記
  repo.py             データアクセス層(全 SQL・conn を引数に取る)
  seed.py             既定の評価項目・サンプル基準・エイリアス・固定文言
  templating.py       Jinja2 ラッパ(Starlette 新シグネチャへ橋渡し)
  deps.py             FastAPI DB 依存
  main.py             FastAPI アプリ(lifespan で init_db)
  server.py           空きポート起動 + ブラウザオープン
  services/
    evaluation.py     基準解決 + 一様スコアリング(純関数・テスト対象)
    importer.py       測定結果 .xls/.xlsx 取込・列マッピング・派生(BMI)・未登録警告
    patient_importer.py 利用者 .xls/.xlsx 一括取込(新規/更新・空欄は非上書き)・テンプレ生成
    criteria_importer.py 評価基準Excel(評価項目 改訂案形式)取込: シート=年代±PM・項目名マッピング・正規化・置換
    item_order.py     基準マスタ一覧の ↑↓ による並び替え(区分内のみ・骨密度などの組と SMI/下腿周囲長は 1 まとまり)
    report.py         報告書データ組み立て(表・レーダー・総合評価)
    ranking.py        レーダーの面積(見た目どおり=隣り合う評価の積の和)による測定回内の順位。/ranking のみで PDF には出さない
    radar.py          matplotlib レーダー(画面/PDF 共通・PNG)
    pdf.py            ReportLab 個別/一括 PDF(IPAexフォント登録)
  routers/            home/patients/upload/report/ranking/criteria/pdf_router
  templates/ static/  Jinja2 テンプレート・CSS・同梱フォント
scripts/migrate_excel.py  評価基準Excel取込の CLI 版(criteria_importer を使う)
tests/                評価単体・アプリ結合・(実データ回帰=fixture任意)
```

## 評価エンジンの中核ルール(services/evaluation.py)

- `eval_criteria` 1 行 = 条件(sex/age_band/pacemaker, NULL=全展開)下の「区間下限 threshold → score(1-5) + comment」。
- **基準解決**: 患者属性に適合し最も具体的(非NULL条件が多い)な条件セットを選ぶ。
- **スコアリング**: 方向に依らず「測定値以下で最大の threshold」の行を採用(higher/lower/range/qualitative を一様処理)。
- 未測定(value=None)は measured=False、★☆表記は ☆×5。

## 開発

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
python run.py
```

## 注意

- 個人情報はローカル SQLite のみ。外部送信しない。`*.db` / `data/` / `output/` は Git 管理外。
- `seed.py` の閾値は**サンプル**。実運用値は基準マスタ画面の「評価基準を Excel から取込」
  (`/criteria/import`、取込前に `data/backups/` へ DB を自動バックアップ)で置換する。
  Excel 項目名→アプリ項目名は `criteria_importer.EXCEL_ITEM_MAP`。Excel 側の判定は
  VLOOKUP 近似一致(=測定値以下で最大の下限値)で評価エンジンと同じ。
- 体重増減率は前回比(107%表記)で表示し、評価は Excel と同じ**体重減少率**
  (前回−今回)÷前回×100 で行う(`report._weight_loss_value`)。
- 年代バンド '50' は「50代以下」(59歳以下を一括)。
- 帳票の項目・区分(看護/体力/栄養)・並び順は評価基準 Excel 最終版「グラフ①」の 18 行 + CRP(看護の最後)
  (`seed.REPORT_LAYOUT`。既存 DB へは起動時に 1 回だけ適用し、設定キー
  `report_layout_final_applied` で記録。既定項目は改名されていても取込列名/派生式で特定し、
  施設が既定項目に加えていた有効・区分・順の設定も上書きする。施設独自項目は触らない)。
  PM 有でも下腿周囲長にその年代の基準が無ければ SMI に戻す(`report.items_for_patient`)。
  総合評価は既定 19 行(`seed.layout_item_ids`)だけで数える(区切り 14/8/5 は据え置き)。
  CRP は v1.3.x の DB へは設定キー `report_layout_crp_added` で 1 回だけ追加する。
  `is_active` は画面上「帳票に表示」。身長・体重・筋肉量は非表示だが取込はされ、
  BMI・SMI・体重増減率の算出に使う(`importer.DERIVED_INPUTS`、基準マスタに「取込のみ」と表示)。
- 報告書の行は区分ごとにまとめる(`report.group_by_category`: 区分の順は表示順で最初に出る順、
  区分内は表示順。ただし 骨密度(大腿骨)/(腰椎) や 視力(右)/(左) のようにカッコの前が同じ項目は続けて並べる)。区分欄は画面・PDF とも先頭行だけに出して縦に結合する(`ReportData.category_rowspans`)。
  区分は `domain.normalize_category` で空白・全角半角をそろえて比べる(保存時もそろえ、入力欄は候補から選べる)。
  区分色は `domain.CATEGORY_COLORS` を PDF の表・画面の表・レーダーの扇形の背景で共通に使う。
- 評価基準 Excel の基準値は「この値以上」の区切り。最小の基準値が 0 より大きいブロック
  (CRP の「以下」の書き方など)は取込プレビューで注意を出す。
- 測定結果の列見出しは空白・大文字小文字・全角半角をそろえて照合する(`importer._norm`)。
- 評価基準 Excel の「視力」は、施設が追加した 視力(右)・視力(左) にも同じ基準を取り込む
  (`criteria_importer._eye_items`。Excel に左右別の基準があればそちらを優先)。
- 項目属性 `pm_display`(SMI=PM無のみ / 下腿周囲長=PM有のみ)、`unmeasured_score`・
  `unmeasured_comment`(未計測の HbA1c=★5、血圧=★1)。列追加は `db._ADDED_COLUMNS` で既存 DB に ALTER。
- 総合評価は帳票項目のうち★4以上の個数(14以上/8〜13/5〜7/4以下 → summary_rank_1..4、
  Excel 最終版と同じ)。実測した項目が 1 つも無ければ出さない。
- PDF はコメント長で表の高さが変わるため、`pdf.fitted_flowables` が `FIT_STEPS`
  (表の文字 8→6pt・レーダー縮小)から A4 1 ページに収まる最大段階を選ぶ。
- テンプレート呼び出しは `templates.TemplateResponse("name.html", {"request": request, ...})` 記法(ラッパが新 API に変換)。
- 取込の「空欄」は `None`(未入力=非上書き)、`0`/`無` とは区別する。`_is_blank` で `NaN`/`NaT` を先に弾く。
- `routers/patients.py` / `routers/criteria.py` の `/import*` は静的パスなので `/{pid}`・`/{item_id}` 系より**先に**定義すること。
- フォームのチェックボックスは外すと送信されないので、`Form("")` を既定にする(`Form("1")` だと外せない)。
- Starlette は新シグネチャ、SQLite 接続は `check_same_thread=False`(リクエスト毎に独立接続)。
- 配布は Nuitka standalone(`scripts/build_nuitka.ps1` / `.sh`)。`config.py` は PyInstaller
  (`sys._MEIPASS`)と Nuitka(`__compiled__`)を判別。書き込み先(data/output)は実 exe 隣、
  リソース(templates/static/schema.sql)は `--include-data-*` で同梱し `__file__` 相対で解決。
- アップロード token は `app/uploads.py` の `save_upload`/`resolve_token` 経由(パストラバーサル対策)。
