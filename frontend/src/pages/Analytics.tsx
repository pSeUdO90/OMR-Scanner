import { useEffect, useState } from "react";
import { api, Exam } from "../api";
import { useAuth } from "../auth";
import Reports from "./Reports";

type Settings = Record<string, boolean | number>;
const labels: Record<string, string> = {
  student_enabled: "Enable Student Report", admin_enabled: "Enable Administrative Report",
  strengths: "Strength Analysis", learning_gaps: "Learning Gap Analysis",
  question_references: "Question References", marks_recovery: "Marks Recovery",
  student_peer_charts: "Student Peer Charts", student_batch_average: "Student Batch Average",
  student_routine_rank: "Student Rank in Routine Tests", student_mock_rank: "Student Rank in Mock Tests",
  student_mock_percentile: "Student Percentile in Mock Tests", admin_peer_charts: "Administrative Peer Charts",
  peer_recommendations: "Peer-Based Recommendations", difficulty: "Question Difficulty",
  historical_progress: "Historical Progress", personal_targets: "Personal Targets",
  chapter_heatmap: "Chapter Heatmap", strength_accuracy: "Minimum Strength Accuracy (%)",
  strength_coverage: "Minimum Strength Coverage (%)", strength_min_questions: "Minimum Strength Questions",
  peer_min_students: "Minimum Peer Sample", history_tests: "Historical Test Count"
};
function ReportSettings() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [scope, setScope] = useState("");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const url = "/api/analytics/settings" + (scope ? "?exam_id=" + scope : "");
  useEffect(() => { api.get("/api/exams").then(setExams).catch(() => setError("Unable to load exams")); }, []);
  useEffect(() => {
    let active = true;
    setSettings(null); setError("");
    api.get(url).then(data => { if (active) setSettings(data); }).catch(() => { if (active) setError("Unable to load settings"); });
    return () => { active = false; };
  }, [url]);
  async function save(reset = false) {
    setBusy(true); setError("");
    try {
      if (reset) { await api.del(url); setSettings(await api.get(url)); }
      else setSettings(await api.put(url, settings));
    } catch { setError("Unable to save settings"); }
    finally { setBusy(false); }
  }
  return <div className="card exam-form">
    <h2>Report Settings</h2>
    <p className="muted">Configuration is stored per institution or examination. Report rendering integration is pending.</p>
    <label>Configuration Scope<select disabled={busy} value={scope} onChange={e => setScope(e.target.value)}>
      <option value="">Institution Defaults</option>
      {exams.map(exam => <option key={exam.id} value={exam.id}>{exam.name}</option>)}
    </select></label>
    {error && <p role="alert">{error}</p>}
    {settings && <form onSubmit={e => { e.preventDefault(); void save(); }}>
      {Object.entries(settings).map(([key, value]) => <label key={key}>
        {labels[key] || key}
        {typeof value === "boolean" ? <input type="checkbox" checked={value} disabled={busy} onChange={e => setSettings({...settings, [key]: e.target.checked})} /> :
          <input type="number" required min={key === "peer_min_students" ? 2 : key.endsWith("accuracy") || key.endsWith("coverage") ? 0 : 1} max={key.endsWith("accuracy") || key.endsWith("coverage") || key === "history_tests" ? 100 : undefined} step={key.endsWith("accuracy") || key.endsWith("coverage") ? "any" : 1} value={value} disabled={busy} onChange={e => setSettings({...settings, [key]: Number(e.target.value)})} />}
      </label>)}
      <div className="row-actions"><button disabled={busy} type="submit">Save Settings</button>
      <button disabled={busy} type="button" className="secondary" onClick={() => void save(true)}>Reset to Defaults</button></div>
    </form>}
    <p>Single-Test Student Report: 2 Pages. Administrative Report: Maximum 8 Pages. Question Performance Map: Removed from planned reports.</p>
  </div>;
}
export default function Analytics() {
  const { user } = useAuth();
  const [tab, setTab] = useState("reports");
  return <>
    <h1>Analytics</h1>
    <div className="row-actions">
      <button onClick={() => setTab("reports")}>Reports</button>
      {user?.role === "admin" && <button onClick={() => setTab("settings")}>Report Settings</button>}
    </div>
    {tab === "settings" && user?.role === "admin" ? <ReportSettings /> : <Reports />}
  </>;
}
