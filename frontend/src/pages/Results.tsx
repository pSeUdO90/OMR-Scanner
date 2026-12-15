import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, Navigate, useParams, useLocation } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import PageTitle from "../components/PageTitle";
import ReportResponseBar, { type ReportCounts } from "../components/ReportResponseBar";
import type { MarkingScheme } from "../examMarking";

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

function AccuracyBars({ rows }: { rows: { name: string; accuracy: number | null }[] }) {
  return (
    <div className="accuracy-bars" role="list">
      {rows.map((row) => {
        const value = row.accuracy == null ? 0 : Math.max(0, Math.min(100, row.accuracy));
        return (
          <div className="accuracy-bar-row" role="listitem" key={row.name}>
            <span className="accuracy-bar-label">{row.name}</span>
            <div className="accuracy-bar-track" aria-hidden="true">
              <div className="accuracy-bar-fill" style={{ width: `${value}%` }} />
            </div>
            <strong className="accuracy-bar-value">{row.accuracy == null ? "—" : `${row.accuracy}%`}</strong>
          </div>
        );
      })}
    </div>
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
  const subjects = useMemo(
    () => [...new Set(topics.map(topicSubject))].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" })),
    [topics],
  );
  const leftCount = topics.filter((topic) => topic.left > 0).length;
  const wrongCount = topics.filter((topic) => topic.wrong > 0).length;
  const filter = (
    <label className="topic-subject-filter">
      Subject
      <select value={subjectFilter} onChange={(event) => setSubjectFilter(event.target.value)}>
        <option value="">All subjects</option>
        {subjects.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
    </label>
  );
  return (
    <>
      <details className="card" open>
        <summary>Chapter–topics left by students</summary>
        <p className="muted">Skipped answers across {appeared} eligible students, highest first. Grace questions are excluded.</p>
        {filter}
        <TopicOutcomeTable topics={topics} countKey="left" subjectFilter={subjectFilter} />
        <p className="muted">{leftCount} topic{leftCount === 1 ? "" : "s"} with skips.</p>
      </details>
      <details className="card" open>
        <summary>Chapter–topics marked wrong by students</summary>
        <p className="muted">
          Wrong answers across {appeared} eligible students, highest first.
          {advanced ? " Partial credit is listed in item analysis, not here." : ""} Grace questions are excluded.
        </p>
        {filter}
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
      <summary>Publication and marking history</summary>
      {error ? <p role="alert">{error}</p> : events === null ? <p>Loading history…</p> : events.length ? (
        <ul>{events.map((event) => <li key={event.id}><time dateTime={event.at}>{new Date(event.at).toLocaleString()}</time> · {event.actor} · {event.details}</li>)}</ul>
      ) : <p>No changes have been recorded for this exam yet.</p>}
    </details>
  );
}

export default function Results(){const {id}=useParams();const location=useLocation();const params=new URLSearchParams(location.search);params.set("tab","results");return <Navigate to={`/exams/${id}?${params}${location.hash}`} replace/>;}

export function ExamResultsPanel({examId,embedded=false}:{examId:string;embedded?:boolean}) {
  const id=examId;
  const { user } = useAuth();
  const [data, setData] = useState<Analytics | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = () => api.get<Analytics>(`/api/exams/${id}/results`).then(setData).catch(error=>setErr(error instanceof Error?error.message:"Could not load results"));
  useEffect(() => { load(); }, [id]);
  if (!data) return <p role="status">{err||"Loading…"}</p>;
  const check = data.roster_check;
  const advanced = data.marking_scheme === "iit_jee_adv";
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
      <div className="card">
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
      <div className="card">
        <h3>Subject RWL</h3>
        {data.subjects.map((s) => (
          <div key={subjectKey(s)} style={{ marginBottom: "0.8rem" }}>
            <strong>{s.subject_name}</strong> · accuracy {s.accuracy}% · score {s.score}/{s.max_score}
            {advanced && <> · Partial {s.partial ?? 0}</>}
            <ReportResponseBar counts={s} advanced={advanced} />
          </div>
        ))}
      </div>
      {!!data.subjects.length && (
        <details className="card" open>
          <summary>Subject-wise accuracy</summary>
          <p className="muted">Valid-answer accuracy from 0% to 100% for each subject on this test.</p>
          <AccuracyBars rows={data.subjects.map((s) => ({ name: s.subject_name, accuracy: s.accuracy }))} />
        </details>
      )}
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
        <a className="btn" href={`/api/exams/${id}/results.csv`}>Download RWL CSV</a>
        {data.published && <span className="pill R"> Published</span>}
        {msg && <p>{msg}</p>}
        {err && <p className="error">{err}</p>}
      </div>
      {id && user?.permissions?.reports?.includes("edit") && <PublicationHistory key={id} examId={id}/>}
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
              {data.subjects.map((s) => <Fragment key={subjectKey(s)}>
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
                  {data.subjects.map((s) => {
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
    </>
  );
}
