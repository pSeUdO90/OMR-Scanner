export default function StatusBadge({ status }: { status: string }) {
  return <span className="status-pill" data-status={status}>{status.replace(/_/g, ' ')}</span>;
}
