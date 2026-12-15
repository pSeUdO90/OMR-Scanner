import { useEffect, useState } from "react";
import { api } from "../api";

export const taggingApi = "/api/question-tagging";
const pageSize = 25;
type Status = "pending" | "approved" | "rejected";
type RequestItem = {
  id: number;
  question_id: number;
  question_prompt: string;
  path: string;
  syllabus_label: string;
  submitted_by: string;
  status: Status;
  review_note: string;
  reviewed_by: string | null;
};
type RequestPage = { items: RequestItem[]; total: number };
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "Could not load or review the request.";

export default function QuestionTagRequests({ admin, revision, onReviewed }: {
  admin: boolean;
  revision: number;
  onReviewed: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Status | "">(admin ? "pending" : "");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<RequestPage>();
  const [attempt, setAttempt] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [reviewError, setReviewError] = useState("");
  const [notice, setNotice] = useState("");
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState<number | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setPage(undefined);
    setLoadError("");
    const query = new URLSearchParams({ offset: String(offset), limit: String(pageSize) });
    if (status) query.set("status", status);
    api.get<RequestPage>(`${taggingApi}/requests?${query}`).then(result => {
      if (!active) return;
      if (offset > 0 && result.total <= offset) setOffset(Math.floor(Math.max(0, result.total - 1) / pageSize) * pageSize);
      else setPage(result);
    }, error => { if (active) setLoadError(errorMessage(error)); });
    return () => { active = false; };
  }, [open, status, offset, attempt, revision]);

  async function review(item: RequestItem, decision: "approved" | "rejected") {
    setBusy(item.id);
    setReviewError("");
    setNotice("");
    try {
      await api.put(`${taggingApi}/requests/${item.id}`, { decision, note: notes[item.id] ?? "" });
      setNotes(old => {
        const next = { ...old };
        delete next[item.id];
        return next;
      });
      setNotice(decision === "approved" ? `Request #${item.id} approved and question tagged.` : `Request #${item.id} rejected.`);
      onReviewed();
    } catch (error) {
      setReviewError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  return <details className="card question-bank-result" open={open} onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{admin ? "Review syllabus requests" : "My syllabus requests"}</summary>
    {open && <>
      <div className="row-actions">
        <label>Status<select value={status} onChange={e => { setStatus(e.target.value as Status | ""); setOffset(0); }}>
          <option value="">All requests</option><option value="pending">Pending</option>
          <option value="approved">Approved</option><option value="rejected">Rejected</option>
        </select></label>
        <button type="button" className="secondary" disabled={busy !== null}
          onClick={() => { setAttempt(i => i + 1); setReviewError(""); }}>Refresh requests</button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {reviewError && <p className="error" role="alert">{reviewError}</p>}
      {loadError ? <p className="error" role="alert">{loadError}</p> : !page ?
        <p className="muted" role="status">Loading requests…</p> : !page.items.length ?
        <p className="muted">No matching requests.</p> : <>
          {page.items.map(item => <article key={item.id} className="question-tag-request">
            <p><strong>{item.path}</strong> · {item.status}</p>
            <p className="muted">{item.syllabus_label} · Question #{item.question_id} · Submitted by {item.submitted_by}</p>
            <p className="question-bank-prompt">{item.question_prompt}</p>
            {item.reviewed_by && <p className="muted">Reviewed by {item.reviewed_by}{item.review_note && `: ${item.review_note}`}</p>}
            {admin && item.status === "pending" && <div>
              <label>Review note (optional)<input maxLength={1000} value={notes[item.id] ?? ""}
                onChange={e => setNotes({ ...notes, [item.id]: e.target.value })} /></label>
              <div className="row-actions">
                <button type="button" disabled={busy !== null} onClick={() => void review(item, "approved")}>Approve and tag</button>
                <button type="button" className="secondary" disabled={busy !== null} onClick={() => void review(item, "rejected")}>Reject</button>
              </div>
            </div>}
          </article>)}
          {page.total > pageSize && <nav className="row-actions" aria-label="Syllabus request pages">
            <button type="button" className="secondary" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>Previous requests</button>
            <button type="button" className="secondary" disabled={offset + pageSize >= page.total}
              onClick={() => setOffset(offset + pageSize)}>Next requests</button>
          </nav>}
        </>}
    </>}
  </details>;
}
