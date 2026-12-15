import "./reportResponseBar.css";

export type ReportCounts = {
  right: number;
  wrong: number;
  left: number;
  invalid: number;
  partial?: number;
};

export default function ReportResponseBar({ counts: r, advanced }: { counts: ReportCounts & { total: number }; advanced?: boolean }) {
  const total = Math.max(r.total, 1);
  const partial = r.partial ?? 0;
  return (
    <div className="bar" title={`R ${r.right} W ${r.wrong} L ${r.left}${advanced ? ` I ${r.invalid} · Partial ${partial}` : ""}`}>
      <span className="r" style={{ width: `${(r.right / total) * 100}%` }} />
      <span className="w" style={{ width: `${(r.wrong / total) * 100}%` }} />
      <span className="l" style={{ width: `${(r.left / total) * 100}%` }} />
      <span className="i" style={{ width: `${(r.invalid / total) * 100}%` }} />
      {advanced && <span className="report-partial-segment" style={{ width: `${(partial / total) * 100}%` }} />}
    </div>
  );
}
