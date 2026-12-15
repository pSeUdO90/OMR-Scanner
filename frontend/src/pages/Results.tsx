import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, Navigate, useParams, useLocation } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import AccuracyBars from "../components/AccuracyBars";
import PageTitle from "../components/PageTitle";
import ReportResponseBar, { type ReportCounts } from "../components/ReportResponseBar";
import type { MarkingScheme } from "../examMarking";
import { sortBySubjectName, sortSubjectNames } from "../subjectOrder";

type Rwl = ReportCounts & {
  subject_id?: number;
  subject_name: string;
  start_q?: number;
  end_q?: number;
  accuracy: number;
  score: number;
  max_score: number;
  total: number;
};

type TopicDiagnostic = ReportCounts & {
  concept_id: number;
  path: string;
  subject?: string;
  chapter_topic?: string;
  responses: number;
  questions: number[];
};

type Analytics = {
  exam_name: string;
  marking_scheme?: MarkingScheme;
  published: boolean;
  appeared: number;
  excluded_sheets: number;
  average_score: number;
  highest_score: number;
  lowest_score: number;
  overall_rwl: Rwl;
  subjects: Rwl[];
  roster_check?: {
    expected: number; ready: number; absent: number; missing_scan: number;
    ready_to_publish: boolean; scope_changed: boolean;
  };
  topic_diagnostics?: TopicDiagnostic[];
  topic_strengths?: (TopicDiagnostic & { accuracy: number })[];
  difficulty_flags?: {
    question_no: number;
    difficulty: "easy" | "hard";
    flag: "easy_wrong" | "hard_left";
    wrong: number;
    left: number;
    right: number;
  }[];
  results: (ReportCounts & {
    sheet_id: number;
    rank: number;
    roll_no: string;
    name: string;
    class_name: string;
    section: string;
    score: number;
    max_score: number;
    percentage: number;
    subjects: Rwl[];
  })[];
  item_analysis: (ReportCounts & { question_no: number; correct: string; difficulty: number })[];
};

const subjectKey = (s: Rwl) => `${s.subject_id ?? s.subject_name}:${s.start_q ?? ""}-${s.end_q ?? ""}`;

function topicSubject(topic: TopicDiagnostic) {
  return topic.subject || topic.path.split(/\s*[→>]\s*/)[0] || "Unassigned";
}

function topicLabel(topic: TopicDiagnostic) {
  return topic.chapter_topic || topic.path;
}

function SubjectFilter({
  value,
  onChange,
  subjects,
}: {
  value: string;
  onChange: (value: string) => void;
  subjects: string[];
}) {
  return (
    <label className="topic-subject-filter">
      Subject
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All Subjects</option>
        {subjects.map((name) => (
          <option key={name} value={name}>{name}</option>
        ))}
      </select>
    </label>
  );
}

function TopicOutcomeTable({
  topics,
  countKey,
  subjectFilter,
}: {
  topics: TopicDiagnostic[];
  countKey: "left" | "wrong";
  subjectFilter: string;
}) {
  const rows = topics
    .filter((topic) => topic[countKey] > 0)
    .filter((topic) => !subjectFilter || topicSubject(topic) === subjectFilter)
    .sort((a, b) => b[countKey] - a[countKey] || b.questions.length - a.questions.length
      || topicLabel(a).localeCompare(topicLabel(b), undefined, { sensitivity: "base" }));
  if (!rows.length) return <p className="muted">No matching topics for this filter.</p>;
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Subject</th>
            <th>Chapter–Topic</th>
            <th>Questions</th>
            <th>{countKey === "left" ? "Skipped" : "Wrong"}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((topic) => (
            <tr key={`${countKey}-${topic.concept_id}`}>
              <td>{topicSubject(topic)}</td>
              <td>{topicLabel(topic)}</td>
              <td>{topic.questions.map((q) => <a key={q} href={`#item-q${q}`}>Q{q} </a>)}</td>
              <td>{topic[countKey]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TopicReviewSections({ topics, appeared, advanced }: { topics: TopicDiagnostic[]; appeared: number; advanced: boolean }) {
  const [subjectFilter, setSubjectFilter] = useState("");
  const subjects = useMemo(() => sortSubjectNames(topics.map(topicSubject)), [topics]);
  const leftCount = topics.filter((topic) => topic.left > 0).length;
  const wrongCount = topics.filter((topic) => topic.wrong > 0).length;
  const filter = <SubjectFilter value={subjectFilter} onChange={setSubjectFilter} subjects={subjects} />;
  return (
    <>
      <details className="card" open>
        <summary><strong>Chapter–Topics Left By Students</strong></summary>
        <div className="analysis-toolbar">
          <p className="muted">Skipped answers across {appeared} eligible students, highest first. Grace questions are excluded.</p>
          {filter}
        </div>
        <TopicOutcomeTable topics={topics} countKey="left" subjectFilter={subjectFilter} />
        <p className="muted">{leftCount} topic{leftCount === 1 ? "" : "s"} with skips.</p>
      </details>
      <details className="card" open>
        <summary><strong>Chapter–Topics Marked Wrong By Students</strong></summary>
        <div className="analysis-toolbar">
          <p className="muted">
            Wrong answers across {appeared} eligible students, highest first.
            {advanced ? " Partial credit is listed in item analysis, not here." : ""} Grace questions are excluded.
          </p>
          {filter}
        </div>
        <TopicOutcomeTable topics={topics} countKey="wrong" subjectFilter={subjectFilter} />
        <p className="muted">{wrongCount} topic{wrongCount === 1 ? "" : "s"} with wrong answers.</p>
      </details>
    </>
  );
}

function PublicationHistory({ examId }: { examId: string }) {
  const [events, setEvents] = useState<{ id: number; actor: string; at: string; details: string }[] | null>(null);
  const [error, setError] = useState("");
  return (
    <details className="card no-print" onToggle={(event) => {
      if (!event.currentTarget.open) return;
      setError("");
      api.get<NonNullable<typeof events>>(`/api/exams/${examId}/audit`).then(setEvents).catch((failure) => {
        setError(failure instanceof Error ? failure.message : "Could not load publication history.");
      });
    }}>
      <summary>Publication And Marking History</summary>
      {error ? <p role="alert">{error}</p> : events === null ? <p>Loading history…</p> : events.length ? (
        <ul>{events.map((event) => <li key={event.id}><time dateTime={event.at}>{new Date(event.at).toLocaleString()}</time> · {event.actor} · {event.details}</li>)}</ul>
      ) : <p>No changes have been recorded for this exam yet.</p>}
    </details>
  );
}

type PrintSection = "accuracy" | "breakdown" | "left" | "wrong" | "insights" | "topics" | "questions";

function BulkExportModal({
  examId,
  examName,
  students,
  onClose,
}: {
  examId: string;
  examName: string;
  students: { sheet_id: number; name: string; roll_no: string }[];
  onClose: () => void;
}) {
  const [selected, setSelected] = useState(() => new Set(students.map((row) => row.sheet_id)));
  const [sections, setSections] = useState<Record<PrintSection, boolean>>({
    accuracy: true, breakdown: true, left: true, wrong: true, insights: true, topics: true, questions: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function exportSelected() {
    if (!selected.size || busy) return;
    setBusy(true);
    setError("");
    try {
      const cards = [];
      for (const sheetId of selected) {
        cards.push(await api.get(`/api/exams/${examId}/scorecards/${sheetId}`));
      }
      const sheetIds = [...selected];
      const flags = Object.entries(sections).filter(([, on]) => on).map(([key]) => key).join(",");
      const payload = JSON.stringify({ examId, examName, cards, sections: flags });
      // localStorage survives the new tab; sessionStorage does not with noopener/noreferrer.
      localStorage.setItem("omr-bulk-scorecards", payload);
      sessionStorage.setItem("omr-bulk-scorecards", payload);
      const params = new URLSearchParams({ sheets: sheetIds.join(","), sections: flags });
      window.open(`/exams/${examId}/scorecards/bulk-print?${params}`, "_blank", "noopener,noreferrer");
      onClose();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not prepare bulk export.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="bulk-export-title">
      <div className="modal" style={{ maxWidth: 520 }}>
        <h3 id="bulk-export-title">Bulk Export Scorecards</h3>
        <p className="muted">Choose students and which scorecard sections to include in the print / PDF view.</p>
        <fieldset>
          <legend>Students</legend>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={selected.size === students.length}
              onChange={(event) => setSelected(event.target.checked ? new Set(students.map((row) => row.sheet_id)) : new Set())}
            />
            Select all
          </label>
          <div className="table-scroll" style={{ maxHeight: "12rem" }}>
            {students.map((row) => (
              <label key={row.sheet_id} className="inline-check">
                <input
                  type="checkbox"
                  checked={selected.has(row.sheet_id)}
                  onChange={(event) => {
                    const next = new Set(selected);
                    if (event.target.checked) next.add(row.sheet_id);
                    else next.delete(row.sheet_id);
                    setSelected(next);
                  }}
                />
                {row.name} · {row.roll_no}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Include In PDF</legend>
          {([
            ["accuracy", "Subject-Wise Accuracy"],
            ["breakdown", "Subject Breakdown"],
            ["left", "Chapter–Topics Left"],
            ["wrong", "Chapter–Topics Marked Wrong"],
            ["insights", "Learning Insights"],
            ["topics", "Topic Evidence"],
            ["questions", "Question Review"],
          ] as const).map(([key, label]) => (
            <label key={key} className="inline-check">
              <input
                type="checkbox"
                checked={sections[key]}
                onChange={(event) => setSections({ ...sections, [key]: event.target.checked })}
              />
              {label}
            </label>
          ))}
        </fieldset>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="row-actions">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="button" disabled={busy || !selected.size} onClick={() => void exportSelected()}>
            {busy ? "Preparing…" : "Open Print View"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function Results(){const {id}=useParams();const location=useLocation();const params=new URLSearchParams(location.search);params.set("tab","results");return <Navigate to={`/exams/${id}?${params}${location.hash}`} replace/>;}

export function ExamResultsPanel({examId,embedded=false}:{examId:string;embedded?:boolean}) {
  const id=examId;
  const { user } = useAuth();
  const [data, setData] = useState<Analytics | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [bulkOpen, setBulkOpen] = useState(false);
  const load = () => api.get<Analytics>(`/api/exams/${id}/results`).then(setData).catch(error=>setErr(error instanceof Error?error.message:"Could not load results"));
  useEffect(() => { load(); }, [id]);
  if (!data) return <p role="status">{err||"Loading…"}</p>;
  const check = data.roster_check;
  const advanced = data.marking_scheme === "iit_jee_adv";
  const subjects = sortBySubjectName(data.subjects, (row) => row.subject_name);
  return (
    <>
      {!embedded&&<PageTitle icon="results" subtitle={advanced
        ? "Right, Wrong, Left (unattempted). Partial credit is reported separately. Invalid responses receive that question’s wrong-answer mark."
        : "Right, Wrong, Left (unattempted). Invalid responses receive the same marks as wrong answers."}>
        RWL analysis — {data.exam_name}
      </PageTitle>}
      {data.excluded_sheets > 0 && <p className="error">{data.excluded_sheets} sheet(s) excluded from rankings. Resolve failed, unmatched, unevaluated, or duplicate sheets before publishing.</p>}
      <div className="grid">
        <div className="card"><div className="muted">Appeared</div><div className="stat">{data.appeared}</div></div>
        <div className="card"><div className="muted">Average</div><div className="stat">{data.average_score}</div></div>
        <div className="card"><div className="muted">Highest</div><div className="stat">{data.highest_score}</div></div>
        <div className="card"><div className="muted">Lowest</div><div className="stat">{data.lowest_score}</div></div>
      </div>
      <div className="results-rwl-row">
        <div className="card results-rwl-panel">
          <h3>Overall RWL</h3>
          <p>
            <span className="pill R">R {data.overall_rwl.right}</span>{" "}
            <span className="pill W">W {data.overall_rwl.wrong}</span>{" "}
            <span className="pill L">L {data.overall_rwl.left}</span>{" "}
            <span className="pill I">I {data.overall_rwl.invalid}</span>
            {advanced && <>{" "}<span className="pill report-partial">Partial {data.overall_rwl.partial ?? 0}</span></>}
          </p>
          <ReportResponseBar counts={data.overall_rwl} advanced={advanced} />
        </div>
        <div className="card results-rwl-panel">
          <h3>Subject RWL</h3>
          <div className="rwl-legend" aria-label="Response colour legend">
            <span><i className="is-r" /> Right</span>
            <span><i className="is-w" /> Wrong</span>
            <span><i className="is-l" /> Left</span>
            <span><i className="is-i" /> Invalid</span>
            {advanced && <span><i className="is-p" /> Partial</span>}
          </div>
          <div className="subject-rwl-compact">
            {subjects.map((s) => (
              <div className="subject-rwl-row" key={subjectKey(s)}>
                <strong>{s.subject_name}</strong>
                <ReportResponseBar counts={s} advanced={advanced} />
                <span className="subject-rwl-meta">{s.accuracy}% · {s.score}/{s.max_score}</span>
              </div>
            ))}
          </div>
        </div>
        {!!subjects.length && (
          <div className="card results-rwl-panel">
            <AccuracyBars compact rows={subjects.map((s) => ({ name: s.subject_name, accuracy: s.accuracy }))} />
          </div>
        )}
      </div>
      <div className="card">
        {check && (
          <div>
            <p><strong>Roster check:</strong> {check.expected} expected · {check.ready} ready · {check.absent} confirmed absent · {check.missing_scan} missing scans</p>
            {!check.ready_to_publish && <p className="error">{check.scope_changed ? "Refresh the roster to match the current exam." : "Finish roster reconciliation before publishing."}</p>}
            {user?.permissions?.exams?.includes("view") && <p><Link to={`/exams/${id}?tab=roster`}>Open exam roster</Link></p>}
          </div>
        )}
        {user?.permissions?.reports?.includes("edit") && !data.published && <button disabled={Boolean(check && !check.ready_to_publish)} onClick={async () => {
          setErr("");
          try {
            await api.post(`/api/exams/${id}/publish`);
            setMsg("Results published.");
            load();
          } catch (error) {
            setErr(error instanceof Error ? error.message : "Publish failed");
          }
        }}>Publish results</button>}{" "}
        <a className="btn" href={`/api/exams/${id}/results.xlsx`}>Export RWL Excel</a>{" "}
        <a className="btn" href={`/api/exams/${id}/results.csv`}>Download RWL CSV</a>{" "}
        {data.published && (
          <button type="button" className="secondary" onClick={() => setBulkOpen(true)}>Bulk Export Scorecards</button>
        )}
        {data.published && <span className="pill R"> Published</span>}
        {msg && <p>{msg}</p>}
        {err && <p className="error">{err}</p>}
      </div>
      {id && user?.permissions?.reports?.includes("edit") && <PublicationHistory key={id} examId={id}/>}
      {!!(data.topic_strengths?.length || data.difficulty_flags?.length) && (
        <div className="card">
          <h3>Learning Insights</h3>
          <p className="muted">
            Strengths to keep, plus difficulty bands from teacher-tagged easy/hard items. Skips often mean not taught or
            rushed; wrongs mean misconception.
          </p>
          {!!data.topic_strengths?.length && (
            <>
              <h4>Strengths To Keep</h4>
              <ul className="insight-list">
                {data.topic_strengths.map((row) => (
                  <li key={`strength-${row.concept_id}`}>
                    <strong>{row.chapter_topic || row.path}</strong> · {row.subject} · {row.accuracy}% · Q
                    {row.questions.join(", Q")}
                  </li>
                ))}
              </ul>
            </>
          )}
          {!!data.difficulty_flags?.length && (
            <>
              <h4>Question Difficulty Band</h4>
              <p>
                Easy wrongs:{" "}
                {data.difficulty_flags.filter((row) => row.flag === "easy_wrong").map((row) => `Q${row.question_no}`).join(", ") || "—"}
              </p>
              <p>
                Hard left blank:{" "}
                {data.difficulty_flags.filter((row) => row.flag === "hard_left").map((row) => `Q${row.question_no}`).join(", ") || "—"}
              </p>
            </>
          )}
        </div>
      )}
      {!!data.topic_diagnostics?.length && (
        <TopicReviewSections topics={data.topic_diagnostics} appeared={data.appeared} advanced={advanced} />
      )}
      <div className="card">
        <h3>Rank list</h3>
        <p className="muted">W includes invalid responses. The detailed analysis counts them separately.{advanced && " R/W/L excludes partially correct responses; see the adjacent Partial counts."}</p>
        {!data.published && <p className="muted">Student scorecards become available after the results are published.</p>}
        <div className="table-scroll"><table>
          <thead>
            <tr>
              <th>Rank</th><th>Roll no</th><th>Name</th><th>R</th><th>W</th><th>L</th>{advanced && <th>Partial</th>}<th>Score</th><th>%</th>
              {subjects.map((s) => <Fragment key={subjectKey(s)}>
                <th>{s.subject_name} R/W/L</th>{advanced && <th>{s.subject_name} Partial</th>}
              </Fragment>)}
              <th>Student scorecard</th>
            </tr>
          </thead>
          <tbody>
            {data.results.map((r) => {
              const bySubject = new Map(r.subjects.map((sub) => [subjectKey(sub), sub]));
              return (
                <tr key={r.sheet_id}>
                  <td>{r.rank}</td><td>{r.roll_no}</td><td>{r.name}</td>
                  <td>{r.right}</td><td>{r.wrong + r.invalid}</td><td>{r.left}</td>
                  {advanced && <td>{r.partial ?? 0}</td>}
                  <td>{r.score}/{r.max_score}</td><td>{r.percentage}</td>
                  {subjects.map((s) => {
                    const key = subjectKey(s);
                    const sub = bySubject.get(key);
                    return <Fragment key={key}>
                      <td>{sub ? `${sub.right}/${sub.wrong + sub.invalid}/${sub.left}` : "—"}</td>
                      {advanced && <td>{sub ? sub.partial ?? 0 : "—"}</td>}
                    </Fragment>;
                  })}
                  <td>{data.published ? <Link to={`/exams/${id}/scorecards/${r.sheet_id}`} aria-label={`Scorecard for ${r.name}`}>Open</Link> : "Not published"}</td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
      </div>
      <div className="card">
        <h3>Item analysis</h3>
        <p className="muted">Difficulty is the share of students who did not get the item {advanced ? "fully right" : "right"}.</p>
        <div className="table-scroll" style={{ maxHeight: "28rem", overflow: "auto" }}>
        <table>
          <thead><tr><th>Q</th><th>Key</th><th>R</th><th>W</th><th>L</th><th>I</th>{advanced && <th>Partial</th>}<th>Difficulty</th></tr></thead>
          <tbody>
            {data.item_analysis.map((item) => (
              <tr key={item.question_no} id={`item-q${item.question_no}`}>
                <td>{item.question_no}</td>
                <td>{item.correct}</td>
                <td>{item.right}</td>
                <td>{item.wrong}</td>
                <td>{item.left}</td>
                <td>{item.invalid}</td>
                {advanced && <td>{item.partial ?? 0}</td>}
                <td>{item.difficulty}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </div>
      {bulkOpen && (
        <BulkExportModal
          examId={id}
          examName={data.exam_name}
          students={data.results.map((row) => ({ sheet_id: row.sheet_id, name: row.name, roll_no: row.roll_no }))}
          onClose={() => setBulkOpen(false)}
        />
      )}
    </>
  );
}
