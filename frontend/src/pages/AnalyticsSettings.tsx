import { FormEvent, useEffect, useState } from "react";
import { api, type Exam } from "../api";
import PageTitle from "../components/PageTitle";
import "./analytics.css";

type Toggle = { student: boolean; admin: boolean };
type Policy = { student_rank: boolean; student_percentile: boolean; batch_average: boolean; batch_highest: boolean };
type Settings = {
  general: {
    enabled: boolean;
    feature_flag: boolean;
    default_audience: string;
    preserve_legacy_reports: boolean;
    bulk_limit: number;
    retention_days: number;
  };
  rules: {
    min_topic_evidence: number;
    accuracy_threshold: number;
    coverage_threshold: number;
    skip_severity_pct: number;
    wrong_severity_pct: number;
    peer_min_cohort: number;
    student_page_cap: number;
    admin_page_max: number;
    weighted_priority_enabled: boolean;
  };
  appearance: { school_name: string; footer_text: string; margin_mm: number; body_pt: number; heading_pt: number };
  display: Record<string, Toggle>;
  exam_policies: Record<string, Policy>;
};

type SettingsPayload = { version: number; settings: Settings; source?: string; defaults?: Settings };

const TABS = ["General", "Student Report", "Administrative Report", "Examination Policies", "Analytics Rules", "Appearance", "Access & Privacy"] as const;

const DISPLAY_LABELS: Record<string, string> = {
  official_score: "Official score",
  subject_scores: "Subject scores",
  accuracy_attempt: "Accuracy and attempt rate",
  rwl_counts: "Right, wrong and skipped counts",
  strengths: "Strengths and evidence",
  flag_topics: "Topic categories and question references",
  question_refs: "Question references",
  marks_recovery: "Marks recovery",
  chapter_heatmap: "Chapter heatmap",
  personal_targets: "Personal targets",
  score_scenarios: "Static score scenarios",
  detailed_peer_charts: "Detailed peer charts",
  peer_recommendations: "Peer-derived recommendations",
  batch_average: "Batch average",
  batch_highest: "Batch highest",
  routine_rank: "Routine-test rank",
  competitive_rank_percentile: "Competitive rank and internal percentile",
  difficulty_indicator: "Difficulty indicator",
  historical_self: "Historical self-comparison",
  teacher_recommendations: "Teacher recommendations",
  confidential_notes: "Confidential notes",
};

const LOCKED_STUDENT = new Set(["detailed_peer_charts", "confidential_notes"]);

export default function AnalyticsSettingsPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("General");
  const [data, setData] = useState<SettingsPayload | null>(null);
  const [draft, setDraft] = useState<Settings | null>(null);
  const [exams, setExams] = useState<Exam[]>([]);
  const [examId, setExamId] = useState(0);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const dirty = Boolean(data && draft && JSON.stringify(data.settings) !== JSON.stringify(draft));

  function load(nextExamId = examId) {
    const path = nextExamId ? `/api/analytics/settings?exam_id=${nextExamId}` : "/api/analytics/settings";
    api
      .get<SettingsPayload>(path)
      .then((payload) => {
        setData(payload);
        setDraft(structuredClone(payload.settings));
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load settings."));
  }

  useEffect(() => {
    load(0);
    api.get<Exam[]>("/api/exams").then(setExams).catch(() => setExams([]));
    // The first load is the institution policy.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !data) return;
    setError("");
    setMessage("");
    const path = examId ? `/api/analytics/settings?exam_id=${examId}` : "/api/analytics/settings";
    try {
      const saved = await api.put<SettingsPayload>(path, {
        settings: draft,
        expected_version: data.version,
        notes: examId ? "Exam override from Analytics Settings" : "Updated from Analytics Settings",
      });
      setData(saved);
      setDraft(structuredClone(saved.settings));
      setMessage(`Saved ${saved.source || "institution"} settings. Version ${saved.version}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save settings.");
    }
  }

  function setToggle(key: string, audience: "student" | "admin", checked: boolean) {
    if (!draft) return;
    if (audience === "student" && LOCKED_STUDENT.has(key)) return;
    setDraft({
      ...draft,
      display: { ...draft.display, [key]: { ...draft.display[key], [audience]: checked } },
    });
  }

  if (!draft || !data) {
    return (
      <>
        <PageTitle icon="settings">Analytics Settings</PageTitle>
        {error ? <p className="error">{error}</p> : <p role="status">Loading settings…</p>}
      </>
    );
  }

  const audience = tab === "Administrative Report" ? "admin" : "student";

  return (
    <>
      <PageTitle
        icon="settings"
        subtitle="Institution defaults, then the exam-type policy, then an explicit exam override. The student page cap and the admin maximum are fixed."
      >
        Analytics Settings
      </PageTitle>
      <div className="card">
        <p className="muted">
          Effective source: {data.source || "institution"}. Settings version {data.version}.
          {dirty ? " Unsaved changes." : ""}
        </p>
        <label>
          Exam override
          <select
            value={examId || ""}
            onChange={(event) => {
              const next = Number(event.target.value) || 0;
              setExamId(next);
              setMessage("");
              load(next);
            }}
          >
            <option value="">Institution defaults</option>
            {exams.map((exam) => (
              <option key={exam.id} value={exam.id}>
                {exam.name}
              </option>
            ))}
          </select>
        </label>
        <div className="view-toggle" role="tablist" aria-label="Settings tabs">
          {TABS.map((name) => (
            <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>
              {name}
            </button>
          ))}
        </div>
        <form className="exam-form" onSubmit={(event) => void save(event)}>
          {tab === "General" && (
            <fieldset>
              <legend>General</legend>
              <label className="inline-check">
                <input type="checkbox" checked={draft.general.enabled} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, enabled: event.target.checked } })} />
                Enable Analytics reports
              </label>
              <label className="inline-check">
                <input type="checkbox" checked={draft.general.feature_flag} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, feature_flag: event.target.checked } })} />
                Feature flag (keep legacy Reports available while this is on)
              </label>
              <label className="inline-check">
                <input type="checkbox" checked={draft.general.preserve_legacy_reports} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, preserve_legacy_reports: event.target.checked } })} />
                Preserve legacy RWL exports
              </label>
              <div className="row">
                <label>
                  Default audience
                  <select value={draft.general.default_audience} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, default_audience: event.target.value } })}>
                    <option value="student">Student</option>
                    <option value="admin">Administrative</option>
                  </select>
                </label>
                <label>
                  Bulk limit
                  <input type="number" min={1} max={500} value={draft.general.bulk_limit} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, bulk_limit: Number(event.target.value) } })} />
                </label>
                <label>
                  Download retention (days)
                  <input type="number" min={1} max={90} value={draft.general.retention_days} onChange={(event) => setDraft({ ...draft, general: { ...draft.general, retention_days: Number(event.target.value) } })} />
                </label>
              </div>
            </fieldset>
          )}
          {(tab === "Student Report" || tab === "Administrative Report") && (
            <fieldset>
              <legend>{tab}</legend>
              <p className="muted">
                {tab === "Student Report"
                  ? "Detailed peer charts and confidential notes stay off for students, including in the API."
                  : "Administrative reports can show peer response shares, batch figures and confidential notes."}
                The question performance map is not part of the student report.
              </p>
              <table className="analytics-table">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>{audience === "student" ? "Student" : "Admin"}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(draft.display).map(([key, toggle]) => (
                    <tr key={key}>
                      <td>{DISPLAY_LABELS[key] || key}</td>
                      <td>
                        <input
                          type="checkbox"
                          checked={toggle[audience]}
                          disabled={audience === "student" && LOCKED_STUDENT.has(key)}
                          onChange={(event) => setToggle(key, audience, event.target.checked)}
                          aria-label={DISPLAY_LABELS[key] || key}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </fieldset>
          )}
          {tab === "Examination Policies" && (
            <fieldset>
              <legend>Examination Policies</legend>
              <p className="muted">Daily and chapter tests do not show a student rank. Mock and grand tests can. Unknown exam types stay off.</p>
              <table className="analytics-table">
                <thead>
                  <tr>
                    <th>Exam type</th>
                    <th>Student rank</th>
                    <th>Student percentile</th>
                    <th>Batch average</th>
                    <th>Batch highest</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(draft.exam_policies).map(([kind, policy]) => (
                    <tr key={kind}>
                      <td>{kind}</td>
                      {(["student_rank", "student_percentile", "batch_average", "batch_highest"] as const).map((field) => (
                        <td key={field}>
                          <input
                            type="checkbox"
                            checked={policy[field]}
                            onChange={(event) =>
                              setDraft({
                                ...draft,
                                exam_policies: { ...draft.exam_policies, [kind]: { ...policy, [field]: event.target.checked } },
                              })
                            }
                            aria-label={`${kind} ${field}`}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </fieldset>
          )}
          {tab === "Analytics Rules" && (
            <fieldset>
              <legend>Analytics Rules</legend>
              <div className="row">
                <label>
                  Minimum topic evidence
                  <input type="number" min={1} max={100} value={draft.rules.min_topic_evidence} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, min_topic_evidence: Number(event.target.value) } })} />
                </label>
                <label>
                  Accuracy threshold %
                  <input type="number" min={0} max={100} value={draft.rules.accuracy_threshold} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, accuracy_threshold: Number(event.target.value) } })} />
                </label>
                <label>
                  Coverage threshold %
                  <input type="number" min={0} max={100} value={draft.rules.coverage_threshold} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, coverage_threshold: Number(event.target.value) } })} />
                </label>
                <label>
                  Skip severity %
                  <input type="number" min={0} max={100} value={draft.rules.skip_severity_pct} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, skip_severity_pct: Number(event.target.value) } })} />
                </label>
                <label>
                  Wrong severity %
                  <input type="number" min={0} max={100} value={draft.rules.wrong_severity_pct} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, wrong_severity_pct: Number(event.target.value) } })} />
                </label>
                <label>
                  Peer minimum cohort
                  <input type="number" min={1} max={500} value={draft.rules.peer_min_cohort} onChange={(event) => setDraft({ ...draft, rules: { ...draft.rules, peer_min_cohort: Number(event.target.value) } })} />
                </label>
              </div>
              <p className="muted">
                Student reports stay at {draft.rules.student_page_cap} pages. Administrative reports stay at or under {draft.rules.admin_page_max} pages.
                Weighted priority remains off until the weights are calibrated. Topics are sorted by recoverable marks.
              </p>
            </fieldset>
          )}
          {tab === "Appearance" && (
            <fieldset>
              <legend>Appearance</legend>
              <label>
                School name
                <input value={draft.appearance.school_name} onChange={(event) => setDraft({ ...draft, appearance: { ...draft.appearance, school_name: event.target.value } })} />
              </label>
              <label>
                Footer
                <input value={draft.appearance.footer_text} onChange={(event) => setDraft({ ...draft, appearance: { ...draft.appearance, footer_text: event.target.value } })} />
              </label>
              <p className="muted">Body text stays at {draft.appearance.body_pt} pt and headings at {draft.appearance.heading_pt} pt, with {draft.appearance.margin_mm} mm margins. Colours are paired with counts.</p>
            </fieldset>
          )}
          {tab === "Access & Privacy" && (
            <fieldset>
              <legend>Access & Privacy</legend>
              <p>
                Administrators can open administrative reports, confidential notes and approved targets. Staff with Reports access can open the student report and the legacy exports.
                Teacher accounts stay on question tagging. Student and parent sign-in is not part of this desktop build, so those audiences are not exposed on an unauthenticated API.
              </p>
              <p className="muted">Downloads expire after the retention period and are not published as static files. A bulk export uses one audience at a time.</p>
            </fieldset>
          )}
          {error && <p className="error" role="alert">{error}</p>}
          {message && <p role="status">{message}</p>}
          <div className="row-actions">
            <button type="button" className="secondary" disabled={!dirty} onClick={() => setDraft(structuredClone(data.settings))}>
              Cancel
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => data.defaults && setDraft(structuredClone(data.defaults))}
            >
              Reset to defaults
            </button>
            {examId > 0 && (
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  void api.del(`/api/analytics/settings/override/${examId}`).then(() => {
                    setMessage("Exam override removed.");
                    load(examId);
                  });
                }}
              >
                Clear exam override
              </button>
            )}
            <button type="submit" disabled={!dirty}>
              Save Settings
            </button>
          </div>
        </form>
      </div>
    </>
  );
}
