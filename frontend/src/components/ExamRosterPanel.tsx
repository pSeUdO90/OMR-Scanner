import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { useConfirm } from "./ConfirmProvider";

const labels = {
  ready: "Ready",
  absent: "Confirmed absent",
  missing_scan: "Missing scan",
  needs_review: "Needs review",
  duplicate: "Duplicate scans",
  absence_conflict: "Absent with a scan",
};

type Status = keyof typeof labels;
type RosterSheet = { id: number; filename: string; student_id: number | null; status: string };
export type ExamRoster = {
  captured_at: string | null;
  can_capture: boolean;
  scope_changed: boolean;
  students: {
    student_id: number; roll_no: string; name: string; class_name: string; section: string;
    status: Status; absent: boolean; sheet_ids: number[];
  }[];
  counts: Record<Status, number>;
  unassigned: RosterSheet[];
  outside_roster: RosterSheet[];
  ready_to_publish: boolean;
  teachers?: { id: number; name: string }[];
};

export default function ExamRosterPanel({
  examId, published, onReview,
}: {
  examId: number;
  published: boolean;
  onReview: () => void;
}) {
  const { user } = useAuth();
  const confirm = useConfirm();
  const permissions = user?.permissions;
  const editable = !published && (
    permissions?.exams?.includes("edit") || permissions?.evaluation?.includes("edit")
  );
  const canReview = permissions?.evaluation?.includes("view");
  const [roster, setRoster] = useState<ExamRoster | null>(null);
  const [filter, setFilter] = useState<Status | "all">("all");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const url = `/api/exams/${examId}/roster`;
  useEffect(() => {
    let active = true;
    api.get<ExamRoster>(url).then((value) => {
      if (active) setRoster(value);
    }).catch((failure) => {
      if (active) setError(failure instanceof Error ? failure.message : "Could not load the roster.");
    });
    return () => { active = false; };
  }, [url]);

  async function save(request: () => Promise<ExamRoster>) {
    setError("");
    setBusy(true);
    try {
      setRoster(await request());
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save the roster.");
    } finally {
      setBusy(false);
    }
  }

  if (!roster) return <p role={error ? "alert" : "status"}>{error || "Loading exam roster…"}</p>;
  const { students, counts, captured_at, unassigned, outside_roster } = roster;
  const filtered = filter === "all" ? students : students.filter((row) => row.status === filter);
  return (
    <div className="card">
      <h3>Exam roster</h3>
      <p className="muted">
        {captured_at
          ? "This exam uses a saved roster. Confirm absences and resolve missing or duplicate scans before publishing."
          : "Preview the students expected from this exam’s class, sections and batch. Save the roster to check all expected students before publication."}
      </p>
      {roster.teachers?.length ? <p><strong>Assigned teachers:</strong> {roster.teachers.map((teacher) => teacher.name).join(", ")}</p> : null}
      {roster.scope_changed && <p className="error">The exam’s class, sections, or batch changed. Refresh the roster before taking attendance or publishing.</p>}
      {editable && !captured_at && !roster.can_capture && <p>Select a class, section, or batch on the exam to set up a roster.</p>}
      {editable && roster.can_capture && (
        <button type="button" disabled={busy || (!captured_at && !students.length)} onClick={async () => {
          if (captured_at && !await confirm({
            title: "Refresh exam roster",
            message: "Match this roster to current enrolment. Confirmed absences will be kept for students who are still on the roster.",
            confirmLabel: "Refresh roster",
          })) return;
          await save(() => api.post<ExamRoster>(`${url}/capture`));
        }}>{captured_at ? "Refresh from student records" : "Save exam roster"}</button>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <p><strong>{students.length} expected</strong> · {counts.ready} ready · {counts.absent} confirmed absent · {counts.missing_scan} missing scans</p>
      {(unassigned.length > 0 || outside_roster.length > 0 || counts.needs_review + counts.duplicate + counts.absence_conflict > 0) && (
        <>
          <p>{unassigned.length} unassigned · {outside_roster.length} outside roster · {counts.needs_review} need review · {counts.duplicate} duplicates · {counts.absence_conflict} absence conflicts</p>
          {canReview && <button type="button" className="secondary" onClick={onReview}>Review scans</button>}
        </>
      )}
      {captured_at && roster.ready_to_publish && <p role="status">Roster reconciled. Ready for publication review.</p>}
      {students.length > 0 && (
        <>
          <label>Show students
            <select value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}>
              <option value="all">All students</option>
              {Object.entries(labels).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
            </select>
          </label>
          <div className="table-scroll">
            <table>
              <thead><tr><th>Roll</th><th>Student</th><th>Class / Section</th><th>Status</th>{editable && captured_at && <th>Attendance</th>}</tr></thead>
              <tbody>
                {filtered.map((row) => (
                  <tr key={row.student_id}>
                    <td>{row.roll_no}</td><td>{row.name}</td><td>{[row.class_name, row.section].filter(Boolean).join(" / ") || "—"}</td>
                    <td>{labels[row.status]}</td>
                    {editable && captured_at && <td>
                      {(row.absent || !row.sheet_ids.length) && <button
                        type="button" className="secondary" disabled={busy || roster.scope_changed}
                        aria-label={`${row.absent ? "Undo absence for" : "Confirm absence for"} ${row.name}`}
                        onClick={() => void save(() => api.put<ExamRoster>(`${url}/${row.student_id}/attendance`, { absent: !row.absent }))}
                      >{row.absent ? "Undo absence" : "Confirm absent"}</button>}
                    </td>}
                  </tr>
                ))}
              </tbody>
            </table>
            {filtered.length === 0 && <p>No students have this status.</p>}
          </div>
        </>
      )}
      {!students.length && <p>No students match the current exam roster.</p>}
    </div>
  );
}
