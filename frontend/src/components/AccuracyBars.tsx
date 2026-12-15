import "./accuracyBars.css";

export type AccuracyRow = { name: string; accuracy: number | null };

export default function AccuracyBars({
  rows,
  title = "Subject-Wise Accuracy",
  compact = false,
}: {
  rows: AccuracyRow[];
  title?: string;
  compact?: boolean;
}) {
  if (!rows.length) return null;
  return (
    <div className={`accuracy-panel${compact ? " is-compact" : ""}`} aria-label={title}>
      <h3>{title}</h3>
      <div className="accuracy-bars" role="list">
        {rows.map((row) => {
          const value = row.accuracy == null ? 0 : Math.max(0, Math.min(100, row.accuracy));
          return (
            <div className="accuracy-bar-row" role="listitem" key={row.name}>
              <span className="accuracy-bar-label">{row.name}</span>
              <div className="accuracy-bar-track" aria-hidden="true">
                <div className="accuracy-bar-spectrum" />
                <div className="accuracy-bar-cover" style={{ width: `${100 - value}%` }} />
              </div>
              <strong className="accuracy-bar-value">{row.accuracy == null ? "—" : `${row.accuracy}%`}</strong>
            </div>
          );
        })}
      </div>
      <p className="accuracy-bar-legend" aria-hidden="true">
        <span className="accuracy-swatch is-low" /> Low
        <span className="accuracy-swatch is-mid" /> Mid
        <span className="accuracy-swatch is-high" /> High
      </p>
    </div>
  );
}
