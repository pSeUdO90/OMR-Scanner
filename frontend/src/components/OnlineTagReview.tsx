import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { ConceptNode, MappingDoc } from "../syllabus";
import { useConfirm } from "./ConfirmProvider";

type Review = {
  curriculum_id: number; question_no: number; concept_ids: number[];
  primary_concept_id: number | null; suggestion: string; fingerprint: string; reason: string;
};
type Queue = { rows: Review[]; mapping_revision: number };

export default function OnlineTagReview({ doc, nodes, idle, reload }: {
  doc: MappingDoc; nodes: ConceptNode[]; idle: boolean; reload: () => Promise<void>;
}) {
  const [queue, setQueue] = useState<Queue | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const confirm = useConfirm();
  const path = `/api/online-tagging/review/${doc.exam_id}`;
  const stale = queue !== null && queue.mapping_revision !== doc.revision;

  useEffect(() => {
    let active = true;
    const check = () => api.get<Queue>(path)
      .then(result => { if (active) setQueue(result); })
      .catch(() => { /* Keep the last known queue; the next check retries. */ });
    void check();
    const timer = window.setInterval(() => void check(), 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [path, doc.revision]);

  async function decide(row: Review, decision: "apply" | "keep") {
    if (busy || !idle || stale) return;
    if (decision === "apply" && !await confirm({
      title: `Use online tags for Q${row.question_no}?`,
      message: "This replaces only the question’s concept tags. Marks and answer keys are unchanged.",
      confirmLabel: "Use online tags",
    })) return;
    setBusy(true); setError("");
    try {
      await api.post(`${path}/${row.curriculum_id}/${row.question_no}`, {
        decision, fingerprint: row.fingerprint, expected_revision: doc.revision,
      });
      if (decision === "apply") await reload();
      setQueue(await api.get<Queue>(path));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not resolve this online tag.");
    } finally { setBusy(false); }
  }

  if (!queue) return null;
  const labels = (ids: number[], primary: number | null | undefined, sameSyllabus = true) => ids
    .map(id => `${(sameSyllabus && nodes.find(node => node.id === id)?.path) || `Concept #${id}`}${ids.length > 1 && id === primary ? " (primary)" : ""}`)
    .join(" · ") || "No tags";
  return <details className="card">
    <summary>Online tag review · {queue.rows.length} pending{stale ? " · Reload to see saved changes" : ""}</summary>
    <p className="muted">GVOMR fills untagged questions automatically. Review conflicting tags and suggestions here.</p>
    {stale && <div className="row-actions">
      <p>The saved mappings have changed. {idle ? "Reload to see the latest tags." : "Finish or discard your unsaved edits before reloading."}</p>
      <button type="button" className="secondary" disabled={!idle || busy} onClick={() => void reload()}>Reload mapping</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {queue.rows.map(row => {
      const current = doc.questions.find(q => q.question_no === row.question_no);
      return <section className="card" key={`${row.curriculum_id}:${row.question_no}`}>
        <h4>Question {row.question_no}</h4>
        <p>{row.reason}</p>
        <p><strong>Local:</strong> {labels(current?.concept_ids || [], current?.primary_concept_id)}</p>
        <p><strong>Online:</strong> {labels(row.concept_ids, row.primary_concept_id, row.curriculum_id === doc.curriculum_id)}</p>
        {row.suggestion && <p><strong>Suggested entry:</strong> {row.suggestion}. To accept it, add it in the <Link to="/syllabus">Syllabus library</Link>, then tag this question and close the review.</p>}
        <div className="row-actions">
          {!row.suggestion && <button type="button" disabled={!idle || stale || busy || row.curriculum_id !== doc.curriculum_id}
            onClick={() => void decide(row, "apply")}>Use online tags</button>}
          <button type="button" className="secondary" disabled={!idle || stale || busy}
            onClick={() => void decide(row, "keep")}>{row.suggestion ? "Close review" : "Keep local tags"}</button>
        </div>
      </section>;
    })}
  </details>;
}
