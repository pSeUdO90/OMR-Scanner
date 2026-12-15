import ExamTeacherSelect from "./ExamTeacherSelect";
import { useAuth } from "../auth";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

type Row = {
  teacher_id: number;
  teacher_name: string;
  subject: string;
  total: number;
  tagged: number;
  status: string;
};

export default function ExamTaggingStatus({ examId }: { examId: number }) {
  const { user } = useAuth();
  const [ids, setIds] = useState<number[]>([]);
  const [subjects, setSubjects] = useState<number[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [warning, setWarning] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const result = await api.get<{
        teachers: Row[];
        warning: string;
        teacher_ids: number[];
        subject_ids: number[];
      }>(`/api/exams/${examId}/tagging-status`);
      setRows(result.teachers);
      setIds(result.teacher_ids);
      setSubjects(result.subject_ids);
      setWarning(result.warning);
    } catch (e) {
      setWarning(e instanceof Error ? e.message : "Could not load tagging status");
    } finally {
      setBusy(false);
    }
  }, [examId]);

  useEffect(() => {
    void load();
    const refresh = () => {
      void load();
    };
    window.addEventListener("omr-online-synced", refresh);
    return () => window.removeEventListener("omr-online-synced", refresh);
  }, [load]);

  return (
    <section className="card exam-tagging-status">
      <div className="row-actions">
        <h3>Question tagging</h3>
        <button type="button" className="ghost" disabled={busy} onClick={() => void load()}>
          {busy ? "Refreshing…" : "Refresh status"}
        </button>
      </div>

      {rows.length > 0 && (
        <div className="table-scroll">
          <table className="tagging-status-table">
            <thead>
              <tr>
                <th scope="col">Teacher</th>
                <th scope="col">Subject</th>
                <th scope="col">Progress</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.teacher_id}>
                  <td className="table-primary">{r.teacher_name}</td>
                  <td>{r.subject}</td>
                  <td>
                    <span className="tagging-progress">
                      {r.tagged}/{r.total}
                    </span>{" "}
                    tagged
                  </td>
                  <td>
                    <span className={r.status === "complete" ? "tagging-complete" : "tagging-incomplete"}>
                      {r.status === "complete" ? "Complete" : "Incomplete"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!busy && !rows.length && (
        <p className="muted">Incomplete · No subject ranges or teachers yet. Assign teachers below — tagging stays open after evaluation and publishing.</p>
      )}

      {user?.permissions?.exams?.includes("edit") && (
        <details open>
          <summary>Manage teacher allotments</summary>
          <p className="muted">Teachers can keep tagging after evaluation and publishing. Save allotments here anytime.</p>
          <ExamTeacherSelect value={ids} subjects={subjects} disabled={busy} onChange={setIds} />
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const result = await api.put<{ warning: string }>(`/api/exams/${examId}/teacher-allotment`, {
                  teacher_ids: ids,
                });
                await load();
                if (result.warning) setWarning(result.warning);
              } catch (e) {
                setWarning(e instanceof Error ? e.message : "Could not save");
              } finally {
                setBusy(false);
              }
            }}
          >
            Save teacher allotments
          </button>
        </details>
      )}

      {warning && (
        <p className="muted" role="status">
          {warning}
        </p>
      )}
    </section>
  );
}
