import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Exam } from "../api";
import PageTitle from "../components/PageTitle";

type ExamStudent = {
  sheet_id: number;
  student_id: number;
  name: string;
  roll_no: string;
  class_name: string;
  section: string;
  score: number;
  max_score: number;
};

type Academic = {
  exam_name: string;
  students: number;
  distribution: Record<string, number>;
  subjects: { subject_name: string; right: number; wrong: number; left: number; score: number; max_score: number; accuracy: number }[];
  question_map: null;
};

type SeriesPoint = {
  exam_name: string;
  exam_date: string | null;
  score: number;
  max_score: number;
  accuracy: number | null;
  comparable: boolean;
};

type Intervention = {
  id: number;
  label: string;
  status: string;
  due_date: string | null;
  shared_with_student: boolean;
};

function usePublishedExams() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [examId, setExamId] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    api
      .get<Exam[]>("/api/exams")
      .then((rows) => {
        const published = rows.filter((row) => row.status === "published");
        setExams(published);
        if (published[0]) setExamId(published[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load exams."));
  }, []);
  return { exams, examId, setExamId, error };
}

function ExamPicker({ exams, examId, onChange }: { exams: Exam[]; examId: number; onChange: (id: number) => void }) {
  return (
    <label>
      Published exam
      <select value={examId || ""} onChange={(event) => onChange(Number(event.target.value) || 0)}>
        {!exams.length && <option value="">No published exam</option>}
        {exams.map((exam) => (
          <option key={exam.id} value={exam.id}>
            {exam.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function StudentAnalytics() {
  const { exams, examId, setExamId, error } = usePublishedExams();
  const [students, setStudents] = useState<ExamStudent[]>([]);
  useEffect(() => {
    if (!examId) {
      setStudents([]);
      return;
    }
    api
      .get<{ students: ExamStudent[] }>(`/api/analytics/exams/${examId}/students`)
      .then((payload) => setStudents(payload.students))
      .catch(() => setStudents([]));
  }, [examId]);
  return (
    <>
      <PageTitle icon="reports" subtitle="Open a published scorecard, the personal report, or the student profile. No sample student is stored here.">
        Student Analytics
      </PageTitle>
      <div className="card exam-form">
        {error && <p className="error">{error}</p>}
        <ExamPicker exams={exams} examId={examId} onChange={setExamId} />
        <table className="analytics-table">
          <thead>
            <tr>
              <th>Student</th>
              <th>Roll</th>
              <th>Score</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {students.map((row) => (
              <tr key={row.sheet_id}>
                <td>{row.name}</td>
                <td>{row.roll_no}</td>
                <td>
                  {row.score} / {row.max_score}
                </td>
                <td>
                  <Link to={`/analytics/print/${examId}/${row.sheet_id}?audience=student`}>Report</Link>
                  {" · "}
                  <Link to={`/students/${row.student_id}`}>Profile</Link>
                </td>
              </tr>
            ))}
            {!students.length && (
              <tr>
                <td colSpan={4}>No evaluated students for this published exam.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function AcademicAnalytics() {
  const { exams, examId, setExamId, error } = usePublishedExams();
  const [data, setData] = useState<Academic | null>(null);
  useEffect(() => {
    if (!examId) return;
    api
      .get<Academic>(`/api/analytics/exams/${examId}/academic`)
      .then(setData)
      .catch(() => setData(null));
  }, [examId]);
  return (
    <>
      <PageTitle icon="reports" subtitle="Subject totals and the score distribution from the published result. Individual questions stay out of this view.">
        Academic Analytics
      </PageTitle>
      <div className="card exam-form">
        {error && <p className="error">{error}</p>}
        <ExamPicker exams={exams} examId={examId} onChange={setExamId} />
        {data && (
          <>
            <p className="muted">
              {data.exam_name} · {data.students} students
            </p>
            <p>
              {Object.entries(data.distribution)
                .map(([band, count]) => `${band}%: ${count}`)
                .join(" · ")}
            </p>
            <table className="analytics-table">
              <thead>
                <tr>
                  <th>Subject</th>
                  <th>Right</th>
                  <th>Wrong</th>
                  <th>Skipped</th>
                  <th>Score</th>
                  <th>Accuracy</th>
                </tr>
              </thead>
              <tbody>
                {data.subjects.map((row) => (
                  <tr key={row.subject_name}>
                    <td>{row.subject_name}</td>
                    <td>{row.right}</td>
                    <td>{row.wrong}</td>
                    <td>{row.left}</td>
                    <td>
                      {row.score} / {row.max_score}
                    </td>
                    <td>{row.accuracy}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </>
  );
}

export function CumulativeAnalytics() {
  const { exams, examId, setExamId, error } = usePublishedExams();
  const [students, setStudents] = useState<ExamStudent[]>([]);
  const [studentId, setStudentId] = useState(0);
  const [series, setSeries] = useState<SeriesPoint[]>([]);
  const [pooled, setPooled] = useState<number | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (!examId) return;
    api.get<{ students: ExamStudent[] }>(`/api/analytics/exams/${examId}/students`).then((payload) => {
      setStudents(payload.students);
      setStudentId(payload.students[0]?.student_id || 0);
    });
  }, [examId]);
  useEffect(() => {
    if (!studentId) return;
    api
      .get<{ series: SeriesPoint[]; pooled_accuracy: number | null; note: string }>(`/api/analytics/cumulative?student_id=${studentId}`)
      .then((payload) => {
        setSeries(payload.series);
        setPooled(payload.pooled_accuracy);
        setNote(payload.note);
      });
  }, [studentId]);
  return (
    <>
      <PageTitle icon="reports" subtitle="Comparable published tests only. Rates are pooled from counts, and a topic that was not tested again is not treated as resolved.">
        Cumulative Analytics
      </PageTitle>
      <div className="card exam-form">
        {error && <p className="error">{error}</p>}
        <div className="row">
          <ExamPicker exams={exams} examId={examId} onChange={setExamId} />
          <label>
            Student
            <select value={studentId || ""} onChange={(event) => setStudentId(Number(event.target.value) || 0)}>
              {students.map((row) => (
                <option key={row.student_id} value={row.student_id}>
                  {row.name} · {row.roll_no}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="muted">
          Pooled accuracy {pooled == null ? "unavailable" : `${Math.round(pooled * 10) / 10}%`}. {note}
        </p>
        <table className="analytics-table">
          <thead>
            <tr>
              <th>Test</th>
              <th>Date</th>
              <th>Score</th>
              <th>Accuracy</th>
              <th>Comparable</th>
            </tr>
          </thead>
          <tbody>
            {series.map((row) => (
              <tr key={`${row.exam_name}-${row.exam_date}`}>
                <td>{row.exam_name}</td>
                <td>{row.exam_date || "—"}</td>
                <td>
                  {row.score} / {row.max_score}
                </td>
                <td>{row.accuracy == null ? "Unavailable" : `${row.accuracy}%`}</td>
                <td>{row.comparable ? "Yes" : "No"}</td>
              </tr>
            ))}
            {!series.length && (
              <tr>
                <td colSpan={5}>No published history for this student.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function InterventionsPage() {
  const { exams, examId, setExamId, error } = usePublishedExams();
  const [students, setStudents] = useState<ExamStudent[]>([]);
  const [studentId, setStudentId] = useState(0);
  const [rows, setRows] = useState<Intervention[]>([]);
  const [label, setLabel] = useState("");
  const [due, setDue] = useState("");
  const [message, setMessage] = useState("");
  const [formError, setFormError] = useState("");

  function reload(id: number) {
    if (!id) return;
    api.get<{ interventions: Intervention[] }>(`/api/analytics/interventions?student_id=${id}`).then((payload) => setRows(payload.interventions));
  }

  useEffect(() => {
    if (!examId) return;
    api.get<{ students: ExamStudent[] }>(`/api/analytics/exams/${examId}/students`).then((payload) => {
      setStudents(payload.students);
      const next = payload.students[0]?.student_id || 0;
      setStudentId(next);
      reload(next);
    });
  }, [examId]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!studentId || !label.trim()) return;
    setFormError("");
    try {
      await api.post("/api/analytics/interventions", {
        student_id: studentId,
        exam_id: examId || null,
        label: label.trim(),
        status: "assigned",
        due_date: due || null,
        shared_with_student: false,
      });
      setLabel("");
      setMessage("Intervention recorded. It stays off the student report until it is shared.");
      reload(studentId);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not save the intervention.");
    }
  }

  return (
    <>
      <PageTitle icon="reports" subtitle="Assignments move from identified to verified. Sharing with the student is a separate choice.">
        Interventions
      </PageTitle>
      <div className="card exam-form">
        {error && <p className="error">{error}</p>}
        <div className="row">
          <ExamPicker exams={exams} examId={examId} onChange={setExamId} />
          <label>
            Student
            <select
              value={studentId || ""}
              onChange={(event) => {
                const next = Number(event.target.value) || 0;
                setStudentId(next);
                reload(next);
              }}
            >
              {students.map((row) => (
                <option key={row.student_id} value={row.student_id}>
                  {row.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <table className="analytics-table">
          <thead>
            <tr>
              <th>Action</th>
              <th>Status</th>
              <th>Due</th>
              <th>Shared</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.label}</td>
                <td>{row.status.replaceAll("_", " ")}</td>
                <td>{row.due_date || "—"}</td>
                <td>{row.shared_with_student ? "Yes" : "No"}</td>
              </tr>
            ))}
            {!rows.length && (
              <tr>
                <td colSpan={4}>No interventions recorded.</td>
              </tr>
            )}
          </tbody>
        </table>
        <form onSubmit={(event) => void submit(event)}>
          <div className="row">
            <label>
              Action
              <input value={label} onChange={(event) => setLabel(event.target.value)} placeholder="Guided practice" />
            </label>
            <label>
              Due date
              <input type="date" value={due} onChange={(event) => setDue(event.target.value)} />
            </label>
          </div>
          {formError && <p className="error">{formError}</p>}
          {message && <p role="status">{message}</p>}
          <button type="submit" disabled={!studentId || !label.trim()}>
            Assign
          </button>
        </form>
      </div>
    </>
  );
}
