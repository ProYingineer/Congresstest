import Leaderboard from "./components/Leaderboard";
import { getAllSnapshots, getLegislators, getMeta } from "@/lib/data";

export default function Home() {
  const meta = getMeta();
  if (!meta) {
    return (
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-6 text-sm">
        <p className="font-semibold">尚無資料。</p>
        <p className="mt-2">請先執行資料管線：<code>tcm all --term 11</code>，它會把快照寫入
          <code> web/public/data/</code>，再重新建置網站。</p>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">第 {meta.term} 屆立法委員：原始指標與百分位數</h1>
        <p className="mt-1 text-sm text-slate-600">
          快照時間 {new Date(meta.generated_at).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" })}
          {meta.git_sha && <>・計算程式版本 <code>{meta.git_sha.slice(0, 7)}</code></>}
          ・委員 {meta.source_counts.legislators} 位・法案 {meta.source_counts.bills} 件・記名表決 {meta.source_counts.votes} 次・發言段落 {meta.source_counts.segments} 段
        </p>
      </div>
      <Leaderboard meta={meta} legislators={getLegislators()} snapshots={getAllSnapshots(meta)} />
    </div>
  );
}
