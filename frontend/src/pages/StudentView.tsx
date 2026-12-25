import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, Student } from "../api";
import { useAuth } from '../auth';
import PageTitle from "../components/PageTitle";
import ReportResponseBar, { type ReportCounts } from "../components/ReportResponseBar";
import StudentPerformance from "../components/StudentInsights";
import type { MarkingScheme } from "../examMarking";

type Rwl = ReportCounts & {
  subject_name: string;
  start_q?: number;
  accuracy: number;
  score: number;
  max_score: number;
  total: number;
};

type ExamHistory = ReportCounts & {
  exam_id: number;
  exam_name: string;
  exam_date: string;
  exam_type: string;
  marking_scheme?: MarkingScheme;
  test_id: string;
  test_no: string;
  status: string;
  score: number;
  max_score: number;
  percentage: number;
  overall_rwl: Rwl;
  subjects: Rwl[];
};

export default function StudentView() {
  const { user } = useAuth();
  const { id } = useParams();
  const [student, setStudent] = useState<Student | null>(null);
  const [exams, setExams] = useState<ExamHistory[]>([]);
  const [resultsLoading,setResultsLoading]=useState(false);
  const [err, setErr] = useState("");
  const [view,setView]=useState<'performance'|'tests'>('performance');

  useEffect(() => {
    let active = true;
    setStudent(null);setExams([]);setErr('');
    api.get<Student>(`/api/students/${id}`)
      .then((data) => {
        if (!active) return;
        setStudent(data);
      })
      .catch((error) => {
        if (!active) return;
        setErr(error instanceof Error ? error.message : "Could not load student");
      });
    return () => { active = false; };
  }, [id]);

  useEffect(() => {
    if (view !== 'tests') return;
    let active = true;
    setResultsLoading(true);
    api.get<{ student: Student; exams: ExamHistory[] }>(`/api/students/${id}/results`)
      .then((data) => {
        if (!active) return;
        setExams(data.exams || []);
      })
      .catch((error) => {
        if (active) setErr(error instanceof Error ? error.message : "Could not load results");
      }).finally(()=>{if(active)setResultsLoading(false);});
    return () => { active = false; };
  }, [id, view]);

  if (err) return <p className="error">{err}</p>;
  if (!student) return <p>Loading…</p>;

  return (
    <>
      <p className="muted"><Link to="/students">← Students</Link></p>
      <PageTitle icon="students" actions={user?.role === 'admin' ? <Link className="btn secondary" to={'/student-profiles/' + student.id}>Open profile</Link> : undefined}>
        {student.name}
      </PageTitle>
      <p className="muted">
        Roll {student.roll_no} · {student.gender} · Class {student.class_name}-{student.section} · {student.session}
      </p>
      <div className="tabs no-print"><button type="button" className={view==='performance'?'active':''} onClick={()=>setView('performance')}>Combined performance</button><button type="button" className={view==='tests'?'active':''} onClick={()=>setView('tests')}>Individual test results</button></div>
      {view==='performance'&&<StudentPerformance key={student.id} studentId={student.id}/>}
      {view==='tests'&&<>
      {resultsLoading&&<p role="status">Loading individual test results…</p>}
      {!resultsLoading&&exams.length === 0 && <p className="muted">No evaluated exams yet for this student.</p>}
      {exams.map((exam) => {
        const advanced = exam.marking_scheme === "iit_jee_adv";
        return (
        <div className="card" key={exam.exam_id}>
          <h3>
            <Link to={`/exams/${exam.exam_id}/results`}>{exam.exam_name}</Link>
          </h3>
          <p className="muted">
            {exam.exam_type} · {exam.exam_date}
            {exam.test_id ? ` · Test ID ${exam.test_id}` : ""}
            {exam.test_no ? ` · Test No ${exam.test_no}` : ""}
            {" · "}{exam.status}
          </p>
          <p>
            <span className="pill R">R {exam.right}</span>{" "}
            <span className="pill W">W {exam.wrong}</span>{" "}
            <span className="pill L">L {exam.left}</span>{" "}
            <span className="pill I">I {exam.invalid}</span>
            {advanced && <>{" "}<span className="pill report-partial">Partial {exam.partial ?? 0}</span></>}
            {" · "}{exam.score}/{exam.max_score} ({exam.percentage}%)
          </p>
          <h4>Overall RWL</h4>
          <ReportResponseBar counts={exam.overall_rwl} advanced={advanced} />
          {exam.subjects.map((s) => (
            <div key={`${s.subject_name}:${s.start_q ?? ""}`} style={{ marginTop: "0.7rem" }}>
              <strong>{s.subject_name}</strong> · accuracy {s.accuracy}% · {s.score}/{s.max_score}
              {advanced && <> · Partial {s.partial ?? 0}</>}
              <ReportResponseBar counts={s} advanced={advanced} />
            </div>
          ))}
        </div>
        );
      })}
      </>}
    </>
  );
}
