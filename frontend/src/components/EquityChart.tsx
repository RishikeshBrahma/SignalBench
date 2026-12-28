import type { EquityPoint } from "../types/api";

type Props = {
  points: EquityPoint[];
  label: string;
};

export function EquityChart({ points, label }: Props) {
  if (points.length === 0) {
    return <p className="empty-note">No equity observations were returned.</p>;
  }
  const width = 760;
  const height = 220;
  const inset = 12;
  const equities = points.map((point) => point.equity);
  const min = Math.min(...equities);
  const max = Math.max(...equities);
  const spread = max - min || 1;
  const coords = points.map((point, index) => ({
    x: inset + (index / Math.max(points.length - 1, 1)) * (width - inset * 2),
    y: height - inset - ((point.equity - min) / spread) * (height - inset * 2),
  }));
  const line = coords.map(({ x, y }) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${inset},${height - inset} ${line} ${width - inset},${height - inset}`;
  const first = points[0];
  const last = points[points.length - 1];

  return (
    <div className="chart-frame">
      <svg
        className="equity-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${label} equity curve from ${first.date.slice(0, 10)} to ${last.date.slice(0, 10)}`}
      >
        <line x1={inset} y1={height - inset} x2={width - inset} y2={height - inset} className="chart-axis" />
        <polygon points={area} className="chart-area" />
        <polyline points={line} className="chart-line" />
        <circle cx={coords.at(-1)?.x} cy={coords.at(-1)?.y} r="4" className="chart-endpoint" />
      </svg>
      <div className="chart-range">
        <span>{new Date(first.date).toLocaleDateString()}</span>
        <span>Equity in USD</span>
        <span>{new Date(last.date).toLocaleDateString()}</span>
      </div>
      <div className="chart-values">
        <span>Low <strong>{min.toLocaleString(undefined, { maximumFractionDigits: 2 })}</strong></span>
        <span>High <strong>{max.toLocaleString(undefined, { maximumFractionDigits: 2 })}</strong></span>
      </div>
    </div>
  );
}
