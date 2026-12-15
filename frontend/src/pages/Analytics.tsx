import { Link, Navigate, Route, Routes } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import { api, authFileUrl, type Exam } from "../api";
import PageTitle from "../components/PageTitle";
import Reports from "./Reports";
import AnalyticsSettingsPage from "./AnalyticsSettings";
import AnalyticsReportPrint from "./AnalyticsReportPrint";
import { AcademicAnalytics, CumulativeAnalytics, InterventionsPage, StudentAnalytics } from "./AnalyticsWorkspaces";
import "./analytics.css";

type ResultRow = { sheet_id: number; name: string; roll_no: string; rank?: number };
type ResultsPayload = { published?: boolean; results: ResultRow[] };

type Status = {
  enabled: boolean;
  version: number;
  analytics_version: string;
  preserve_legacy_reports: boolean;
  student_page_cap: number;
  admin_page_max: number;
};

function AnalyticsHome() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get<Status>("/api/analytics/status")
      .then(setStatus)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load analytics status."));
  }, []);

  return (
    <div className="analytics-hub">
      <PageTitle
        icon="reports"
        subtitle="Student Learning Diagnostic & Counselling — compare to diagnose; personalise to improve; compete to excel."
      >
        Analytics
      </PageTitle>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {status && (
        <p className="muted">
          Analytics {status.analytics_version}
          {status.enabled ? " enabled" : " disabled"} · settings v{status.version} · student report{" "}
          {status.student_page_cap} pages · admin max {status.admin_page_max} pages
          {status.preserve_legacy_reports ? " · legacy RWL exports preserved" : ""}
        </p>
      )}
      <div className="analytics-grid">
        <Link className="analytics-tile" to="/analytics/reports">
          <strong>Reports</strong>
          <span>Legacy RWL Excel/CSV exports and exam results entry points.</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/generate">
          <strong>Generate Diagnostic</strong>
          <span>Student (2-page) or Administrative (≤8-page) printable learning reports.</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/students">
          <strong>Student Analytics</strong>
          <span>Open a published scorecard, then print the personal learning report.</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/cumulative">
          <strong>Cumulative</strong>
          <span>Comparable test trends and topic recurrence (uses student profile history).</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/academic">
          <strong>Academic</strong>
          <span>Subject, chapter and topic aggregates across published exams.</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/interventions">
          <strong>Interventions</strong>
          <span>Assignments, due dates and reassessment status (profile workflow).</span>
        </Link>
        <Link className="analytics-tile" to="/analytics/settings">
          <strong>Analytics Settings</strong>
          <span>Institution defaults, exam policies, display toggles and page caps.</span>
        </Link>
      </div>
    </div>
  );
}

function GenerateReport() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [examId, setExamId] = useState(0);
  const [students, setStudents] = useState<ResultRow[]>([]);
  const [sheetId, setSheetId] = useState(0);
  const [audience, setAudience] = useState<"student" | "admin">("student");
  const [published, setPublished] = useState(false);
  const [error, setError] = useState("");
  const [loadingStudents, setLoadingStudents] = useState(false);
  const [busy, setBusy] = useState(false);
  const [jobNote, setJobNote] = useState("");

  const publishedExams = useMemo(
    () => exams.filter((exam) => exam.status === "published" || exam.status === "evaluated"),
    [exams],
  );
  const exam = publishedExams.find((row) => row.id === examId) || null;
  const student = students.find((row) => row.sheet_id === sheetId) || null;

  useEffect(() => {
    api
      .get<Exam[]>("/api/exams")
      .then((rows) => {
        const listed = rows.filter((item) => item.name !== "Process OMR Exam");
        setExams(listed);
        const ready =
          listed.find((item) => item.status === "published") ||
          listed.find((item) => item.status === "evaluated") ||
          listed[0];
        if (ready) setExamId(ready.id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load exams."));
  }, []);

  useEffect(() => {
    if (!examId) {
      setStudents([]);
      setSheetId(0);
      setPublished(false);
      return;
    }
    let active = true;
    setLoadingStudents(true);
    setError("");
    api
      .get<ResultsPayload>(`/api/exams/${examId}/results`)
      .then((payload) => {
        if (!active) return;
        const rows = [...(payload.results || [])].sort((a, b) =>
          a.name.localeCompare(b.name, undefined, { sensitivity: "base" }),
        );
        setStudents(rows);
        setPublished(Boolean(payload.published));
        setSheetId(rows[0]?.sheet_id || 0);
      })
      .catch((err) => {
        if (!active) return;
        setStudents([]);
        setSheetId(0);
        setPublished(false);
        setError(err instanceof Error ? err.message : "Could not load students for this exam.");
      })
      .finally(() => {
        if (active) setLoadingStudents(false);
      });
    return () => {
      active = false;
    };
  }, [examId]);

  const canOpen = Boolean(examId && sheetId && published);

  async function downloadOne() {
    if (!canOpen || busy) return;
    setBusy(true);
    setError("");
    setJobNote("");
    try {
      const job = await api.post<{ download_url: string; page_count: number; warnings: string[] }>("/api/analytics/reports", {
        exam_id: examId,
        sheet_id: sheetId,
        audience,
      });
      setJobNote(`${job.page_count} page${job.page_count === 1 ? "" : "s"} · settings checked`);
      window.open(authFileUrl(job.download_url), "_blank", "noopener");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate the PDF.");
    } finally {
      setBusy(false);
    }
  }

  async function downloadBulk() {
    if (!examId || !published || busy || !students.length) return;
    setBusy(true);
    setError("");
    setJobNote("");
    try {
      const payload = await api.post<{ reports: { download_url: string; page_count: number }[] }>("/api/analytics/reports/bulk", {
        exam_id: examId,
        sheet_ids: students.map((row) => row.sheet_id),
        audience,
      });
      setJobNote(`${payload.reports.length} ${audience} PDF${payload.reports.length === 1 ? "" : "s"} ready. Open each download from the print preview if the browser blocks extra tabs.`);
      payload.reports.slice(0, 3).forEach((job) => window.open(authFileUrl(job.download_url), "_blank", "noopener"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate the bulk export.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageTitle icon="reports" subtitle="Uses the same calculations for student and admin audiences; PDFs are static print views.">
        Generate Diagnostic Report
      </PageTitle>
      <div className="card exam-form">
        <div className="row">
          <label>
            Exam
            <select
              value={examId || ""}
              onChange={(e) => {
                setExamId(Number(e.target.value) || 0);
                setSheetId(0);
              }}
            >
              {!publishedExams.length && <option value="">No evaluated exams yet</option>}
              {publishedExams.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {item.exam_date} · {item.status}
                </option>
              ))}
            </select>
          </label>
          <label>
            Student
            <select
              value={sheetId || ""}
              disabled={!examId || loadingStudents || !students.length}
              onChange={(e) => setSheetId(Number(e.target.value) || 0)}
            >
              {loadingStudents && <option value="">Loading students…</option>}
              {!loadingStudents && !students.length && <option value="">No scored students</option>}
              {students.map((row) => (
                <option key={row.sheet_id} value={row.sheet_id}>
                  {row.name} · {row.roll_no}
                  {row.rank != null ? ` · Rank ${row.rank}` : ""}
                </option>
              ))}
            </select>
          </label>
          <label>
            Audience
            <select value={audience} onChange={(e) => setAudience(e.target.value as "student" | "admin")}>
              <option value="student">Student (exactly 2 pages)</option>
              <option value="admin">Administrative (max 8 pages)</option>
            </select>
          </label>
        </div>
        {exam && (
          <p className="muted">
            {exam.exam_type}
            {student ? ` · ${student.name} (${student.roll_no})` : ""}
            {published ? " · Published results" : " · Publish the exam before generating a diagnostic report"}
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {jobNote && <p role="status">{jobNote}</p>}
        <div className="row-actions">
          {canOpen ? (
            <Link className="btn secondary" to={`/analytics/print/${examId}/${sheetId}?audience=${audience}`}>
              Open Print Preview
            </Link>
          ) : (
            <button type="button" disabled>
              Open Print Preview
            </button>
          )}
          <button type="button" disabled={!canOpen || busy} onClick={() => void downloadOne()}>
            {busy ? "Generating…" : "Download PDF"}
          </button>
          <button type="button" className="secondary" disabled={!published || !students.length || busy} onClick={() => void downloadBulk()}>
            Bulk {audience === "student" ? "Student" : "Administrative"} PDFs
          </button>
        </div>
      </div>
    </>
  );
}

export default function Analytics() {
  return (
    <Routes>
      <Route index element={<AnalyticsHome />} />
      <Route path="reports" element={<Reports />} />
      <Route path="generate" element={<GenerateReport />} />
      <Route path="students" element={<StudentAnalytics />} />
      <Route path="cumulative" element={<CumulativeAnalytics />} />
      <Route path="academic" element={<AcademicAnalytics />} />
      <Route path="interventions" element={<InterventionsPage />} />
      <Route path="settings" element={<AnalyticsSettingsPage />} />
      <Route path="print/:examId/:sheetId" element={<AnalyticsReportPrint />} />
      <Route path="*" element={<Navigate to="/analytics" replace />} />
    </Routes>
  );
}

