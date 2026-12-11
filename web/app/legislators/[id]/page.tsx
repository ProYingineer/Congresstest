import Link from "next/link";
import { notFound } from "next/navigation";
import Radar from "@/app/components/Radar";
import { getLegislatorDetail, getLegislators, getMeta } from "@/lib/data";
import { METRIC_HELP, fmtMetric, fmtPct, sessionLabel } from "@/lib/metrics";

export function generateStaticParams() {
  const ids = getLegislators().map((l) => ({ id: l.legislator_id }));
  // static export needs at least one param; "_" renders a not-found page
  return ids.length ? ids : [{ id: "_" }];
}

export const dynamicParams = false;

const Src = ({ href }: { href: string }) => (
  <a href={href} target="_blank" rel="noopener noreferrer"
     className="text-xs text-sky-700 underline decoration-dotted hover:text-sky-900">原始資料</a>
);

export default async function LegislatorPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const meta = getMeta();
  const d = getLegislatorDetail(id);
  if (!meta || !d) notFound();
  const leg = d.legislator;
  const order = (s: string) => (s.endsWith("ALL") ? 999 : Number(s.split("-")[1]));
  const metrics = [...d.metrics].sort((a, b) => order(b.session_id) - order(a.session_id));
  const term = metrics.find((m) => m.session_id.endsWith("ALL")) ?? metrics[0];

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start gap-6">
        {leg.photo_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={leg.photo_url} alt="" className="h-28 w-24 rounded object-cover" />
        )}
        <div>
          <h1 className="text-2xl font-semibold">{leg.name}</h1>
          <p className="text-sm text-slate-600">
            {leg.party}（黨團：{leg.caucus ?? "—"}）・{leg.constituency}・
            {leg.is_ruling_party ? "執政陣營" : "在野陣營"}
            {!leg.is_active && "・已離職"}
          </p>
          <p className="text-sm text-slate-600">目前委員會：{leg.current_committee ?? "—"}</p>
          <p className="mt-1"><Src href={leg.source_url} /></p>
        </div>
      </div>

      {term && (
        <section className="grid gap-6 rounded-lg border border-slate-200 bg-white p-4 md:grid-cols-[auto_1fr]">
          <div>
            <h2 className="mb-2 font-semibold">百分位數雷達圖（{sessionLabel(term.session_id)}）</h2>
            <Radar metrics={meta.metrics} series={[
              { label: "全院基準 PR", pr: term.pr_all_legislators, color: "#0f766e" },
              { label: "同陣營基準 PR", pr: term.pr_same_camp, color: "#7c3aed" },
            ]} />
            <p className="max-w-md text-xs text-slate-500">PR 只表示在群體中的相對位置，不代表好壞；方向請自行判斷。空心點為樣本不足。</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate-500">
                <tr><th className="py-1">指標</th>
                  {metrics.map((m) => <th key={m.session_id} className="px-2 py-1 whitespace-nowrap">{sessionLabel(m.session_id)}</th>)}
                </tr>
              </thead>
              <tbody>
                {meta.metrics.map((mm) => (
                  <tr key={mm.key} className="border-t border-slate-100">
                    <td className="py-1.5 pr-2" title={METRIC_HELP[mm.key]}>
                      {mm.label}<div className="text-[11px] text-slate-400">{METRIC_HELP[mm.key]}</div>
                    </td>
                    {metrics.map((m) => (
                      <td key={m.session_id} className="px-2 tabular-nums">
                        {fmtMetric(mm.unit, m[mm.key])}
                        <div className="text-[11px] text-slate-400">
                          PR {m.pr_all_legislators?.[mm.key] !== undefined ? Math.round(100 * m.pr_all_legislators[mm.key]!) : "—"}
                          {" / "}{m.pr_same_camp?.[mm.key] !== undefined ? Math.round(100 * m.pr_same_camp[mm.key]!) : "—"}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
                <tr className="border-t border-slate-100 text-xs text-slate-500">
                  <td className="py-1.5">樣本：發言字數／主提案／投票</td>
                  {metrics.map((m) => (
                    <td key={m.session_id} className="px-2 tabular-nums">
                      {m.n_speech_chars.toLocaleString()}／{m.n_bills}／{m.n_votes_cast}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
            <p className="mt-1 text-[11px] text-slate-400">PR 欄位格式：全院 / 同陣營（0–100）。</p>
          </div>
        </section>
      )}

      {term?.topic_distribution && (
        <section className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 font-semibold">實質發言議題分布（{sessionLabel(term.session_id)}）</h2>
          <p className="mb-3 text-xs text-slate-500">所屬委員會：{d.committees.map((c) => `${c.session_id} ${c.committee_name}`).join("、") || "—"}（議題集中可能反映委員會分工）</p>
          <div className="space-y-1">
            {Object.entries(term.topic_distribution).sort((a, b) => b[1] - a[1]).map(([t, p]) => (
              <div key={t} className="flex items-center gap-2 text-sm">
                <span className="w-32 shrink-0">{t}</span>
                <div className="h-3 rounded bg-slate-600" style={{ width: `${Math.max(2, p * 100) * 3}px` }} />
                <span className="tabular-nums text-slate-500">{fmtPct(p)}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-semibold">主提案法律案（{d.bills.length}）</h2>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr><th>日期</th><th>名稱</th><th>狀態</th><th>實質變動</th><th>跨陣營</th><th></th></tr>
          </thead>
          <tbody>
            {d.bills.map((b) => (
              <tr key={b.bill_id} className="border-t border-slate-100">
                <td className="py-1 pr-2 whitespace-nowrap tabular-nums">{b.proposal_date}</td>
                <td className="pr-2">{b.title}</td>
                <td className="pr-2 whitespace-nowrap">{b.status}{b.passed_third ? "（三讀）" : b.reached_review ? "（已實質審查）" : ""}</td>
                <td className="pr-2 tabular-nums">{b.is_punctuation_only ? "僅標點" : fmtPct(b.diff_char_ratio)}</td>
                <td className="pr-2">{b.is_bipartisan ? "是" : "否"}</td>
                <td><Src href={b.source_url} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-semibold">爭議表決（正反票差 &lt; 15%）中的投票</h2>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr><th>日期</th><th>議題</th><th>票數 贊/反/棄</th><th>本人</th><th>與黨團多數</th><th></th></tr>
          </thead>
          <tbody>
            {d.controversial_votes.map((v) => (
              <tr key={v.vote_id} className="border-t border-slate-100">
                <td className="py-1 pr-2 whitespace-nowrap tabular-nums">{v.vote_date}</td>
                <td className="pr-2">{v.subject}</td>
                <td className="pr-2 tabular-nums">{v.yes_count}/{v.no_count}/{v.abstain_count}</td>
                <td className="pr-2">{v.choice}</td>
                <td className="pr-2">{v.is_party_majority_aligned === null ? "—" : v.is_party_majority_aligned ? "一致" : "不一致"}</td>
                <td><Src href={v.source_url} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {d.sample_segments.length > 0 && (
        <section className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 font-semibold">實質發言段落示例（引用最多者）</h2>
          <ul className="space-y-3 text-sm">
            {d.sample_segments.map((s) => (
              <li key={s.segment_id} className="border-l-2 border-slate-300 pl-3">
                <div className="text-xs text-slate-500">{s.meeting_date}・{s.committee_name}・引用 {s.citation_count}・{s.topic_tags?.join("、")}{" "}<Src href={s.source_url} /></div>
                <p className="mt-1 text-slate-700">{s.raw_text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <p className="text-sm"><Link href="/" className="text-sky-700 hover:underline">← 回排行</Link></p>
    </div>
  );
}
