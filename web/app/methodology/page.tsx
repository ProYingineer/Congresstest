import { METRIC_HELP } from "@/lib/metrics";
import { getMeta } from "@/lib/data";

const REPO_PATHS = [
  ["抓取（LYAPI 用戶端、原始資料庫存）", "pipelines/tcm/lyapi.py, pipelines/tcm/raw_store.py"],
  ["程序用語、實體遮蔽、語料特徵規則", "pipelines/tcm/rules/*.yaml"],
  ["模型分類 Prompt（只看遮蔽後文字）", "pipelines/tcm/rules/classifier_prompt.md"],
  ["條文差異計算", "pipelines/tcm/transform/bill_diff.py"],
  ["黨團一致與票差計算（SQL）", "db/transforms/020_votes_alignment.sql"],
  ["指標與雙基準 PR 計算（SQL）", "db/metrics/030_metrics_snapshot.sql"],
];

export default function Methodology() {
  const meta = getMeta();
  return (
    <article className="prose max-w-3xl space-y-6 text-sm leading-7">
      <h1 className="text-xl font-semibold">方法與溯源</h1>
      <section>
        <h2 className="font-semibold">設計原則</h2>
        <ul className="list-disc pl-5">
          <li>先存原始資料，再轉換（ELT）。每一筆 API 回應原封不動壓縮存檔並記錄 sha256。</li>
          <li>資料庫每一筆紀錄都保留原始網址；網站每個表格都有「原始資料」連結。</li>
          <li>不計算單一總分、不貼「優秀／待觀察」標籤，只提供原始比率與百分位數（PR）。</li>
          <li>雙基準線：同時提供「全院委員」與「同陣營委員」的 PR，避免因執政／在野的議事角色不同而誤判。</li>
          <li>權重由你在瀏覽器中自行設定。</li>
          <li>沒有「政治口號黑名單」。發言分類只依客觀語料特徵，以及把政黨、人名、陣營遮蔽後的模型判斷。</li>
        </ul>
      </section>
      <section>
        <h2 className="font-semibold">指標定義</h2>
        <ul className="list-disc pl-5">
          {(meta?.metrics ?? []).map((m) => (
            <li key={m.key}><b>{m.label}</b>（{m.dimension}）：{METRIC_HELP[m.key]}</li>
          ))}
        </ul>
        <p>樣本門檻：發言少於 2,000 字、可比較的表決少於 10 次、爭議表決少於 3 次時，該指標顯示為「—」且不參與 PR 排名。</p>
      </section>
      <section>
        <h2 className="font-semibold">已知限制</h2>
        <ul className="list-disc pl-5">
          <li>「未投票」包含缺席、請假、出席未按表決器及擔任主席，公報無法區分；院長、副院長主持院會時的未投票會被計入。</li>
          <li>公報約晚開會兩週出刊；公聽會、黨團協商尚無逐字發言索引。</li>
          <li>議題分類的預設版本為關鍵字詞典，設定嵌入模型（EMBED_MODEL）後改用語意相似度。</li>
          <li>預算把關（維度三）、政治獻金與財產（維度五）、政見比對尚在後續階段。</li>
        </ul>
      </section>
      <section>
        <h2 className="font-semibold">開源程式位置</h2>
        <ul className="list-disc pl-5">
          {REPO_PATHS.map(([a, b]) => <li key={a}>{a}：<code>{b}</code></li>)}
        </ul>
        <p>每個會期的指標快照另以 CSV 匯出於 <code>exports/</code>，可自行重算驗證。</p>
      </section>
    </article>
  );
}
