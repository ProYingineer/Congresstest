"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  DEFAULT_WEIGHTS, METRIC_HELP, fmtMetric, personalScore, sessionLabel,
  type WeightSetting,
} from "@/lib/metrics";
import type { Legislator, Meta, MetricKey, SnapshotRow } from "@/lib/types";

interface Props {
  meta: Meta;
  legislators: Legislator[];
  snapshots: Record<string, SnapshotRow[]>;
}

type Baseline = "all" | "camp";

export default function Leaderboard({ meta, legislators, snapshots }: Props) {
  const [session, setSession] = useState(meta.sessions.find((s) => s.endsWith("ALL")) ?? meta.sessions[0]);
  const [baseline, setBaseline] = useState<Baseline>("all");
  const [weights, setWeights] = useState<Record<MetricKey, WeightSetting>>(DEFAULT_WEIGHTS);
  const [camp, setCamp] = useState<"all" | "ruling" | "opposition">("all");
  const [query, setQuery] = useState("");

  const byId = useMemo(() => Object.fromEntries(legislators.map((l) => [l.legislator_id, l])), [legislators]);

  const rows = useMemo(() => {
    return (snapshots[session] ?? [])
      .map((r) => {
        const leg = byId[r.legislator_id];
        const pr = baseline === "all" ? r.pr_all_legislators : r.pr_same_camp;
        return { r, leg, ...personalScore(pr ?? {}, weights) };
      })
      .filter((x) => x.leg)
      .filter((x) => camp === "all" || (camp === "ruling") === x.leg.is_ruling_party)
      .filter((x) => !query || x.leg.name.includes(query) || (x.leg.constituency ?? "").includes(query))
      .sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  }, [snapshots, session, baseline, weights, camp, query, byId]);

  const setW = (k: MetricKey, patch: Partial<WeightSetting>) =>
    setWeights((w) => ({ ...w, [k]: { ...w[k], ...patch } }));

  const dims = Array.from(new Set(meta.metrics.map((m) => m.dimension)));

  return (
    <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
      <aside className="space-y-5 rounded-lg border border-slate-200 bg-white p-4 lg:sticky lg:top-4 lg:self-start">
        <div>
          <h2 className="font-semibold">你的權重</h2>
          <p className="mt-1 text-xs text-slate-500">
            本站不計算官方總分。下方排序只是用「你設定的權重」對各指標百分位數（PR）取加權平均，
            全部在你的瀏覽器計算。預設值只是起點，請自行調整；「黨團一致率」預設權重為 0。
          </p>
        </div>
        <label className="block text-sm">
          期間
          <select className="mt-1 w-full rounded border px-2 py-1" value={session}
                  onChange={(e) => setSession(e.target.value)}>
            {meta.sessions.map((s) => <option key={s} value={s}>{sessionLabel(s)}</option>)}
          </select>
        </label>
        <fieldset className="text-sm">
          <legend>百分位數基準線</legend>
          <div className="mt-1 flex gap-3">
            {(["all", "camp"] as Baseline[]).map((b) => (
              <label key={b} className="flex items-center gap-1">
                <input type="radio" checked={baseline === b} onChange={() => setBaseline(b)} />
                {b === "all" ? "全院委員" : "同陣營委員"}
              </label>
            ))}
          </div>
        </fieldset>
        {dims.map((d) => (
          <div key={d} className="space-y-3">
            <h3 className="border-b pb-1 text-xs font-semibold text-slate-500">{d}</h3>
            {meta.metrics.filter((m) => m.dimension === d).map((m) => (
              <div key={m.key} className="text-sm">
                <div className="flex items-center justify-between">
                  <span title={METRIC_HELP[m.key]}>{m.label}</span>
                  <span className="tabular-nums text-slate-500">{weights[m.key].weight}</span>
                </div>
                <input type="range" min={0} max={100} step={5} className="w-full"
                       value={weights[m.key].weight}
                       onChange={(e) => setW(m.key, { weight: Number(e.target.value) })}
                       aria-label={`${m.label} 權重`} />
                <div className="flex gap-3 text-xs text-slate-500">
                  {(["higher", "lower"] as const).map((dir) => (
                    <label key={dir} className="flex items-center gap-1">
                      <input type="radio" name={`dir-${m.key}`} checked={weights[m.key].direction === dir}
                             onChange={() => setW(m.key, { direction: dir })} />
                      {dir === "higher" ? "越高越好" : "越低越好"}
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ))}
        <button className="w-full rounded border px-2 py-1 text-sm hover:bg-slate-50"
                onClick={() => setWeights(DEFAULT_WEIGHTS)}>重設權重</button>
      </aside>

      <section>
        <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          <input placeholder="搜尋姓名或選區" className="rounded border px-2 py-1"
                 value={query} onChange={(e) => setQuery(e.target.value)} />
          <select className="rounded border px-2 py-1" value={camp}
                  onChange={(e) => setCamp(e.target.value as typeof camp)}>
            <option value="all">全部陣營</option>
            <option value="ruling">執政陣營</option>
            <option value="opposition">在野陣營</option>
          </select>
          <span className="text-slate-500">{rows.length} 位</span>
        </div>
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-3 py-2">#</th>
                <th className="px-3 py-2">委員</th>
                <th className="px-3 py-2">你的加權 PR</th>
                {meta.metrics.map((m) => (
                  <th key={m.key} className="px-2 py-2 whitespace-nowrap" title={METRIC_HELP[m.key]}>{m.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ r, leg, score, used, wanted }, i) => (
                <tr key={r.legislator_id} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-3 py-2 tabular-nums text-slate-400">{i + 1}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <Link href={`/legislators/${leg.legislator_id}/`} className="font-medium hover:underline">
                      {leg.name}
                    </Link>
                    <div className="text-xs text-slate-500">{leg.caucus ?? leg.party}・{leg.constituency}</div>
                  </td>
                  <td className="px-3 py-2 tabular-nums">
                    {score === null ? "—" : score.toFixed(1)}
                    {used < wanted && <span className="ml-1 text-xs text-amber-600" title="部分指標樣本不足，未納入">
                      ({used}/{wanted})</span>}
                  </td>
                  {meta.metrics.map((m) => (
                    <td key={m.key} className="px-2 py-2 tabular-nums text-slate-700">
                      {fmtMetric(m.unit, r[m.key])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          原始比率欄位為該委員在此期間的實際數值；「—」代表樣本不足（例如發言少於門檻、無主提案、爭議表決少於 3 次）。
        </p>
      </section>
    </div>
  );
}
