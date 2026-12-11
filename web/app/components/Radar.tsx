import type { MetricMeta, PR } from "@/lib/types";

interface Props {
  metrics: MetricMeta[];
  series: { label: string; pr: PR; color: string }[];
  size?: number;
}

/** Plain-SVG radar of percentile ranks (0–100). No chart library, so the
 *  rendering is as auditable as the numbers. Missing values sit at the centre
 *  and are drawn as hollow points. */
export default function Radar({ metrics, series, size = 380 }: Props) {
  const c = size / 2;
  const r = c - 70;
  const n = metrics.length;
  const angle = (i: number) => -Math.PI / 2 + (2 * Math.PI * i) / n;
  const pt = (i: number, v: number) => [c + r * v * Math.cos(angle(i)), c + r * v * Math.sin(angle(i))];

  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="w-full max-w-md" role="img"
         aria-label="各指標百分位數雷達圖">
      {[0.25, 0.5, 0.75, 1].map((g) => (
        <polygon key={g} fill="none" stroke="#e2e8f0"
                 points={metrics.map((_, i) => pt(i, g).join(",")).join(" ")} />
      ))}
      {metrics.map((m, i) => {
        const [x, y] = pt(i, 1);
        const [lx, ly] = pt(i, 1.2);
        return (
          <g key={m.key}>
            <line x1={c} y1={c} x2={x} y2={y} stroke="#e2e8f0" />
            <text x={lx} y={ly} fontSize="11" textAnchor="middle" dominantBaseline="middle" fill="#475569">
              {m.label}
            </text>
          </g>
        );
      })}
      {series.map((s) => (
        <g key={s.label}>
          <polygon fill={s.color} fillOpacity={0.15} stroke={s.color} strokeWidth={2}
                   points={metrics.map((m, i) => pt(i, s.pr[m.key] ?? 0).join(",")).join(" ")} />
          {metrics.map((m, i) => {
            const v = s.pr[m.key];
            const [x, y] = pt(i, v ?? 0);
            return <circle key={m.key} cx={x} cy={y} r={3.5} stroke={s.color}
                           fill={v === undefined ? "white" : s.color} />;
          })}
        </g>
      ))}
      <g fontSize="11">
        {series.map((s, i) => (
          <g key={s.label} transform={`translate(12, ${size - 14 - i * 16})`}>
            <rect width="10" height="10" y="-9" fill={s.color} />
            <text x="16" fill="#334155">{s.label}</text>
          </g>
        ))}
      </g>
    </svg>
  );
}
