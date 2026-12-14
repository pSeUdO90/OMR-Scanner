import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import PageTitle from "../components/PageTitle";

type Rwl = {
  subject_name: string;
  right: number;
  wrong: number;
  left: number;
  invalid: number;
  accuracy: number;
  score: number;
  max_score: number;
  total: number;
};

type Analytics = {
  exam_name: string;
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
  topic_diagnostics?: {
    concept_id: number; path: string; responses: number; questions: number[];
    right: number; wrong: number; left: number; invalid: number;
  }[];
  results: {
    sheet_id: number;
    rank: number;
    roll_no: string;
    name: string;
    class_name: string;
    section: string;
    right: number;
    wrong: number;
    left: number;
    invalid: number;
    score: number;
    max_score: number;
    percentage: number;
    subjects: Rwl[];
  }[];
  item_analysis: { question_no: number; correct: string; right: number; wrong: number; left: number; invalid: number; difficulty: number }[];
};

function Bar({ r }: { r: Rwl }) {
  const t = Math.max(r.total, 1);
  return (
    <div className="bar" title={`R ${r.right} W ${r.wrong} L ${r.left}`}>
      <span className="r" style={{ width: `${(r.right / t) * 100}%` }} />
      <span className="w" style={{ width: `${(r.wrong / t) * 100}%` }} />
      <span className="l" style={{ width: `${(r.left / t) * 100}%` }} />
      <span className="i" style={{ width: `${(r.invalid / t) * 100}%` }} />
    </div>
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

export default function Results() {
  const { id } = useParams();
  const { user } = useAuth();
  const [data, setData] = useState<Analytics | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = () => api.get<Analytics>(`/api/exams/${id}/results`).then(setData);
  useEffect(() => { load(); }, [id]);
  if (!data) return <p>Loading…</p>;
  const check = data.roster_check;
  return (
    <>
      <PageTitle icon="results" subtitle="Right, Wrong, Left (unattempted). Invalid responses receive the same marks as wrong answers.">
        RWL analysis — {data.exam_name}
      </PageTitle>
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
        </p>
        <Bar r={data.overall_rwl} />
      </div>
      <div className="card">
        <h3>Subject RWL</h3>
        {data.subjects.map((s) => (
          <div key={s.subject_name} style={{ marginBottom: "0.8rem" }}>
            <strong>{s.subject_name}</strong> · accuracy {s.accuracy}% · score {s.score}/{s.max_score}
            <Bar r={s} />
          </div>
        ))}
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
        <a className="btn" href={`/api/exams/${id}/results.csv`}>Download RWL CSV</a>
        {data.published && <span className="pill R"> Published</span>}
        {msg && <p>{msg}</p>}
        {err && <p className="error">{err}</p>}
      </div>
      {id && user?.permissions?.reports?.includes("edit") && <PublicationHistory key={id} examId={id}/>}
      {!!data.topic_diagnostics?.length && <div className="card">
        <h3>Topics to review with the class</h3>
        <p className="muted">Based on wrong and skipped answers across {data.appeared} eligible students. Check the linked question numbers before deciding to reteach. Grace questions are excluded.</p>
        <div className="table-scroll"><table>
          <thead><tr><th>Topic</th><th>Questions</th><th>Responses</th><th>Wrong</th><th>Skipped</th><th>Invalid</th></tr></thead>
          <tbody>{data.topic_diagnostics.map((topic) => <tr key={topic.concept_id}>
            <td>{topic.path}</td>
            <td>{topic.questions.map(q => <a key={q} href={`#item-q${q}`}>Q{q} </a>)}</td>
            <td>{topic.responses}</td><td>{topic.wrong}</td><td>{topic.left}</td><td>{topic.invalid}</td>
          </tr>)}</tbody>
        </table></div>
      </div>}
      <div className="card">
        <h3>Rank list</h3>
        <p className="muted">W includes invalid responses. The detailed analysis counts them separately.</p>
        {!data.published && <p className="muted">Student scorecards become available after the results are published.</p>}
        <table>
          <thead>
            <tr>
              <th>Rank</th><th>Roll no</th><th>Name</th><th>R</th><th>W</th><th>L</th><th>Score</th><th>%</th>
              {data.subjects.map((s) => <th key={s.subject_name}>{s.subject_name} R/W/L</th>)}
              <th>Student scorecard</th>
            </tr>
          </thead>
          <tbody>
            {data.results.map((r) => {
              const bySubject = new Map(r.subjects.map((sub) => [sub.subject_name, sub]));
              return (
                <tr key={r.roll_no + r.rank}>
                  <td>{r.rank}</td><td>{r.roll_no}</td><td>{r.name}</td>
                  <td>{r.right}</td><td>{r.wrong + r.invalid}</td><td>{r.left}</td>
                  <td>{r.score}/{r.max_score}</td><td>{r.percentage}</td>
                  {data.subjects.map((s) => {
                    const sub = bySubject.get(s.subject_name);
                    return <td key={s.subject_name}>{sub ? `${sub.right}/${sub.wrong + sub.invalid}/${sub.left}` : "—"}</td>;
                  })}
                  <td>{data.published ? <Link to={`/exams/${id}/scorecards/${r.sheet_id}`} aria-label={`Scorecard for ${r.name}`}>Open</Link> : "Not published"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>Item analysis</h3>
        <p className="muted">Difficulty is the share of students who did not get the item right.</p>
        <div className="table-scroll" style={{ maxHeight: "28rem", overflow: "auto" }}>
        <table>
          <thead><tr><th>Q</th><th>Key</th><th>R</th><th>W</th><th>L</th><th>I</th><th>Difficulty</th></tr></thead>
          <tbody>
            {data.item_analysis.map((item) => (
              <tr key={item.question_no} id={`item-q${item.question_no}`}>
                <td>{item.question_no}</td>
                <td>{item.correct}</td>
                <td>{item.right}</td>
                <td>{item.wrong}</td>
                <td>{item.left}</td>
                <td>{item.invalid}</td>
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
