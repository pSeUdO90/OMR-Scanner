import { useEffect, useState } from "react";
import { api, Exam } from "../api";
import { classAssignmentLabel } from "../academics";
import { ViewLink } from "../components/ActionButtons";
import { Icon, iconPaths } from "../components/Icons";
import PageTitle from "../components/PageTitle";

export default function Reports() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [examId, setExamId] = useState(0);
  const exam = exams.find((item) => item.id === examId) || null;

  useEffect(() => {
    api.get<Exam[]>("/api/exams").then((rows: Exam[]) => {
      const listed = rows.filter((item) => item.name !== "Process OMR Exam");
      setExams(listed);
      const ready = listed.find((item) => item.status === "evaluated" || item.status === "published") || listed[0];
      if (ready) setExamId(ready.id);
    });
  }, []);

  return (
    <>
      <PageTitle icon="reports" subtitle={exam?.marking_scheme === "iit_jee_adv"
        ? "Export exam marks and Right / Wrong / Left counts. Partial credit is reported separately."
        : "Select an exam to export the full Right / Wrong / Left report for every student."}>
        Reports
      </PageTitle>
      <div className="card exam-form">
        <div className="form-section">
          <h3>Exam</h3>
          <div className="row">
            <label>Select exam
              <select value={examId} onChange={(e) => setExamId(Number(e.target.value))}>
                {exams.length === 0 && <option value={0}>No exams yet</option>}
                {exams.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} · {item.exam_date} · {item.status}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        {exam && (
          <div className="form-section">
            <p className="muted">
              {exam.exam_type}
              {exam.batch ? ` · Batch ${exam.batch}` : ""}
              {` · ${classAssignmentLabel(exam)}`}
              {exam.section ? ` · Sections ${exam.section}` : ""}
              {exam.test_id ? ` · Test ID ${exam.test_id}` : ""}
              {" · "}{exam.evaluated_count}/{exam.sheet_count} sheets scored
            </p>
            <div className="row-actions">
              <a className="btn" href={`/api/exams/${exam.id}/results.xlsx`}>
                <Icon path={iconPaths.download} size={16} /> Export RWL Excel
              </a>
              <a className="btn secondary" href={`/api/exams/${exam.id}/results.csv`}>
                <Icon path={iconPaths.reports} size={16} /> Export RWL CSV
              </a>
              <ViewLink to={`/exams/${exam.id}/results`}>View results</ViewLink>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
