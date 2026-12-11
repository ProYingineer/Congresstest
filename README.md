# Taiwan Congress Raw-Data Monitor（台灣國會純數據監督平台）

完全由政府一手原始資料驅動的立法委員監督平台：先存原始資料、再轉換（ELT），
所有數字可一鍵溯源；不計算總分、不貼標籤，只提供原始比率與「全院／同陣營」雙基準 PR 值，
權重由選民在瀏覽器自行設定。完整規格見 [`docs/SPEC.md`](docs/SPEC.md)，
計算方法與已知限制見 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)。

## 目前完成範圍（Phase 1–4 MVP）

| 階段 | 內容 | 位置 |
|---|---|---|
| 1 | Monorepo、docker-compose（`pgvector/pgvector:pg16`）、Schema migration | `db/migrations/`, `docker-compose.yml` |
| 2 | LYAPI 抓取：委員、委員會、委員提案法律案（含對照表）、記名表決、公報發言；原始回應全數存檔 | `pipelines/tcm/ingest/`, `pipelines/tcm/lyapi.py`, `pipelines/tcm/raw_store.py` |
| 3 | 程序用語清洗、150–400 字切段、實體遮蔽 `mask_entities()`、軌道 A 語料特徵、軌道 B 開源模型分類（選用）、議題標籤與標準化夏農熵、條文差異、黨團一致率、`PERCENT_RANK()` 雙基準 PR | `pipelines/tcm/nlp/`, `pipelines/tcm/transform/`, `db/transforms/`, `db/metrics/` |
| 4 | Next.js 靜態網站：自訂權重排行榜、委員個人頁（雷達圖、雙基準 PR、法案／爭議表決／發言示例，皆附原始資料連結）、方法頁 | `web/` |

尚未實作：維度三（預算把關）、維度五（政治獻金、財產）、政見比對（Phase 5）。

## 快速開始

需要：Python 3.10+、Node.js 20+、Docker（或自備 PostgreSQL 16 + pgvector）。

```bash
cp .env.example .env              # 視需要填 LYAPI_TOKEN 等
docker compose up -d db           # 啟動 PostgreSQL + pgvector，會自動建表

pip install -e "pipelines[dev]"   # 安裝 tcm 指令
tcm migrate                       # 建表（已建過會略過）
tcm all --term 11 --sessions 1-8  # 抓取 → NLP → 指標 → 匯出 JSON/CSV

cd web && npm install && npm run build   # 產生靜態網站到 web/out
npm run dev                               # 或本機預覽 http://localhost:3000
```

Windows PowerShell 一樣使用上面指令（`make` 只是捷徑，可不用）。

### 分步執行

```bash
tcm ingest legislators --term 11
tcm ingest bills    --term 11 --sessions 1-8     # 列表直接帶回對照表（output_fields）；--detail 才逐案補抓
tcm ingest votes    --term 11 [--resolve-source] # --resolve-source：每筆表決再查一次公報原始網址
tcm ingest speeches --term 11 --sessions 1-8     # 院會 + 委員會的委員口頭發言
tcm nlp     --term 11                            # 切段、遮蔽、分類、議題標籤
tcm metrics [--min-chars 2000 --min-votes 10]    # 黨團一致 + 雙基準 PR 快照
tcm export  --term 11                            # web/public/data/*.json + exports/*.csv
```

### 選用元件

* **軌道 B 模型分類**：設定 `LLM_BASE_URL`、`LLM_MODEL`（任何 OpenAI 相容端點，例如 Ollama 的 `http://localhost:11434/v1` + `qwen2.5:14b-instruct`）。只有遮蔽後文字會送出，Prompt 公開於 `pipelines/tcm/rules/classifier_prompt.md`。
* **Embedding 議題分類 + pgvector**：`pip install -e "pipelines[embed]"`，設定 `EMBED_MODEL=BAAI/bge-m3`（1024 維，對應 `VECTOR(1024)`）。
* **原始資料備份到 R2/S3**：`pip install -e "pipelines[s3]"`，設定 `RAW_S3_*` 與 AWS 金鑰。

## 測試

```bash
cd pipelines
pytest -q                                                          # 單元測試
TCM_TEST_DATABASE_URL=postgresql://tcm:tcm@localhost:5432/tcm_test pytest -q   # 加上端到端
```

端到端測試使用依 LYAPI 原始碼欄位定義建構的**合成**回應（非真實委員資料），
跑完 抓取 → NLP → SQL 指標 → 匯出 全流程，並檢查溯源欄位、黨團一致率、爭議案迴避率與雙基準 PR。
注意：該測試會清空 `TCM_TEST_DATABASE_URL` 指向的資料庫 schema，請用獨立的測試資料庫。

## 排程

`.github/workflows/daily-ingest.yml` 每天台灣時間 03:30 執行完整流程並上傳快照與網站成品。
正式上線時請把 `DATABASE_URL` 指向持久化資料庫，避免每天從零重抓。

## 專案結構

```
db/            migrations/（Schema）、transforms/（表決對齊 SQL）、metrics/（指標與 PR SQL）
pipelines/     tcm 套件：lyapi 用戶端、ingest/、nlp/、transform/、rules/（所有規則與門檻）、tests/
web/           Next.js（App Router、Tailwind、靜態匯出）
exports/       每會期指標快照 CSV（由 tcm export 產生）
data/raw/      原始回應存檔（gzip、以 sha256 命名，不進 git）
```

## 資料來源與授權

立法院資料透過 OpenFun 維護的 LYAPI（`https://ly.govapi.tw/v2`）取得，原始來源為立法院議事及公報資訊網、
國會大數據平台。網站上每筆法案連到 `ppg.ly.gov.tw` 議案頁，每段發言連到公報原始文件。
