import type { MetricKey, PR } from "./types";

// What each metric means and how it is computed — shown next to every number.
export const METRIC_HELP: Record<MetricKey, string> = {
  substance_ratio: "實質政策討論字數 ÷ 扣除程序發言後的總發言字數",
  topic_diversity_entropy: "實質段落在 8 類國政議題上的標準化夏農熵 H'（0 = 只談一類，1 = 平均分布）",
  committee_focus_ratio: "在所屬常設委員會會議的發言字數 ÷ 總發言字數",
  bill_pass_rate: "主提案法律案中，進入實質審查或三讀的比例",
  avg_diff_char_ratio: "主提案條文對照表的平均實質變動字元比例（只改標點為 0）",
  bipartisan_rate: "主提案中，有另一陣營委員共同提案或連署的比例",
  party_loyalty_rate: "記名表決中，與所屬黨團多數票一致的比例",
  controversial_absence_rate: "正反票差 < 15% 的爭議表決中，未投票或棄權的比例",
  long_term_focus_ratio: "實質發言中涉及少子化、能源轉型、勞健保財務、長照、國防、AI 法規的字數比例",
};

export type Direction = "higher" | "lower";

export interface WeightSetting {
  weight: number; // 0–100
  direction: Direction;
}

// Starting point only — every value is editable by the voter, and the page
// says so. Party loyalty starts at 0 because whether loyalty is "good" is
// exactly the kind of value judgement this project leaves to the voter.
export const DEFAULT_WEIGHTS: Record<MetricKey, WeightSetting> = {
  substance_ratio: { weight: 50, direction: "higher" },
  topic_diversity_entropy: { weight: 50, direction: "higher" },
  committee_focus_ratio: { weight: 50, direction: "higher" },
  bill_pass_rate: { weight: 50, direction: "higher" },
  avg_diff_char_ratio: { weight: 50, direction: "higher" },
  bipartisan_rate: { weight: 50, direction: "higher" },
  party_loyalty_rate: { weight: 0, direction: "lower" },
  controversial_absence_rate: { weight: 50, direction: "lower" },
  long_term_focus_ratio: { weight: 50, direction: "higher" },
};

/** Weighted mean of (possibly reversed) PR values over the metrics this
 *  legislator has data for. Returns score in [0,100] and coverage. */
export function personalScore(pr: PR, weights: Record<MetricKey, WeightSetting>) {
  let num = 0;
  let den = 0;
  let used = 0;
  let wanted = 0;
  for (const [k, w] of Object.entries(weights) as [MetricKey, WeightSetting][]) {
    if (w.weight <= 0) continue;
    wanted++;
    const v = pr[k];
    if (v === undefined || v === null) continue;
    const x = w.direction === "higher" ? v : 1 - v;
    num += w.weight * x;
    den += w.weight;
    used++;
  }
  return { score: den > 0 ? (100 * num) / den : null, used, wanted };
}

export const fmtPct = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;

export const fmtNum = (v: number | null | undefined, digits = 3) =>
  v === null || v === undefined ? "—" : v.toFixed(digits);

export const fmtMetric = (unit: "ratio" | "index", v: number | null | undefined) =>
  unit === "ratio" ? fmtPct(v) : fmtNum(v);

export const sessionLabel = (s: string) => {
  const [t, x] = s.split("-");
  return x === "ALL" ? `第${t}屆（全屆）` : `第${t}屆第${x}會期`;
};
