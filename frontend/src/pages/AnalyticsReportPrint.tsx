import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, authFileUrl } from "../api";
import PageTitle from "../components/PageTitle";
import "./analytics.css";

type Snapshot = {
  meta: {
    exam_name: string;
    exam_date?: string;
    exam_type: string;
    audience: "student" | "admin";
    limitations: string[];
    omitted_topic_count: number;
    settings_version: number;
  };
  student: { name: string; roll_no: string; class_name: string; section: string; session: string };
  score: {
    official_score: number;
    max_score: number;
    percentage: number | null;
    right: number;
    wrong: number;
    skipped: number;
    invalid: number;
    grace?: number;
    accuracy: number | null;
    coverage: number | null;
    attempt_rate: number | null;
    marks_gap: number;
    correct_marks?: number | null;
    wrong_marks?: number | null;
    blank_marks?: number | null;
  };
  subjects: { subject_name: string; right: number; wrong: number; skipped: number; score: number; max_score: number; accuracy: number | null; marks_gap: number }[];
  strengths: { chapter_topic: string; subject_name: string; accuracy: number | null; coverage?: number | null; band: string; questions: number[]; right?: number; eligible?: number }[];
  flags: {
    both: FlagRow[];
    skip_only: FlagRow[];
    wrong_only: FlagRow[];
  };
  priorities: { label: string; subject_name: string; category: string; marks_gap: number; questions: number[]; action: string }[];
  scenarios: { label: string; projected_score: number; gain: number }[];
  standing: { cohort_name: string; cohort_size: number; rank: number | null; percentile: number | null; batch_average: number | null; shown: boolean } | null;
};

type FlagRow = {
  chapter_topic: string;
  subject_name: string;
  skip_questions: number[];
  wrong_questions: number[];
  marks_gap: number;
  peers?: {
    recommendation?: string;
    suppressed?: boolean;
    correct_share?: number | null;
    peer_right?: number;
    peer_wrong?: number;
    peer_left?: number;
    response_denominator?: number;
  };
};

const pct = (value: number | null | undefined) => (value == null ? "Unavailable" : `${Math.round(value * 100) / 100}%`);

const SHORT: Record<string, string> = { physics: "Phy", chemistry: "Chem", botany: "Bot", zoology: "Zoo", biology: "Bio", mathematics: "Maths", maths: "Maths" };

function shortSubject(name: string) {
  return SHORT[name.trim().toLowerCase()] || (name.length <= 8 ? name : name.slice(0, 3));
}

function topicName(label: string) {
  const parts = label.split("·");
  return (parts[parts.length - 1] || label).trim();
}

function CountBar({ parts, slim = false }: { parts: { value: number; color: string }[]; slim?: boolean }) {
  const total = parts.reduce((sum, part) => sum + Math.max(part.value, 0), 0) || 1;
  return (
    <div className={slim ? "count-bar slim" : "count-bar"}>
      {parts.map((part) =>
        part.value > 0 ? (
          <span key={part.color} style={{ width: `${(part.value / total) * 100}%`, background: part.color }}>
            {!slim && part.value / total > 0.08 ? part.value : ""}
          </span>
        ) : null,
      )}
    </div>
  );
}

function splitMarks(skips: number, wrongs: number, gap: number, score: Snapshot["score"]) {
  if (score.correct_marks == null || score.wrong_marks == null) return null;
  const skipUnit = score.correct_marks - (score.blank_marks || 0);
  const wrongUnit = score.correct_marks - score.wrong_marks;
  const skipMarks = skips * skipUnit;
  const wrongMarks = wrongs * wrongUnit;
  if (Math.abs(skipMarks + wrongMarks - gap) > 0.75) return null;
  return { skipMarks, wrongMarks };
}

function FlagTable({ title, rows, detailed }: { title: string; rows: FlagRow[]; detailed: boolean }) {
  return (
    <section>
      <h3>{title}</h3>
      <table className="analytics-table">
        <thead>
          <tr>
            <th>Topic / Question IDs (S = Skip, W = Wrong)</th>
            <th>{detailed ? "Peer Responses R / W / S" : "Guidance"}</th>
            {detailed ? <th>Correct %</th> : null}
            <th>Gap</th>
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map((row) => {
              const skips = row.skip_questions.length ? row.skip_questions.join(", ") : "-";
              const wrongs = row.wrong_questions.length ? row.wrong_questions.join(", ") : "-";
              const peers = row.peers;
              const showPeers = detailed && peers && !peers.suppressed && peers.correct_share != null;
              return (
                <tr key={`${title}-${row.chapter_topic}-${row.subject_name}`}>
                  <td>
                    <strong>
                      {shortSubject(row.subject_name)} | {topicName(row.chapter_topic)}
                    </strong>
                    <br />
                    <small>
                      S: {skips} | W: {wrongs}
                    </small>
                  </td>
                  <td>
                    {showPeers ? (
                      <CountBar
                        parts={[
                          { value: peers?.peer_right || 0, color: "#16856B" },
                          { value: peers?.peer_wrong || 0, color: "#C84949" },
                          { value: peers?.peer_left || 0, color: "#D99A27" },
                        ]}
                      />
                    ) : detailed && peers?.suppressed ? (
                      "Cohort too small"
                    ) : (
                      peers?.recommendation || "Review this topic with the question references."
                    )}
                  </td>
                  {detailed ? <td>{showPeers ? pct(peers?.correct_share) : "—"}</td> : null}
                  <td>{row.marks_gap}</td>
                </tr>
              );
            })
          ) : (
            <tr>
              <td>None in this category</td>
              <td>—</td>
              {detailed ? <td>—</td> : null}
              <td>—</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function PerformanceBlock({ data }: { data: Snapshot }) {
  const score = data.score;
  const attempts = score.right + score.wrong;
  const eligible = attempts + score.skipped;
  const split = splitMarks(score.skipped, score.wrong, score.marks_gap, score);
  const ranked = [...data.subjects].sort((a, b) => b.marks_gap - a.marks_gap);
  const pair = ranked.length >= 2 ? ranked[0].marks_gap + ranked[1].marks_gap : 0;
  return (
    <>
      <header className="analytics-header">
        <div>
          <h1>{data.student.name}</h1>
          <p>
            Roll {data.student.roll_no}
            {data.student.class_name ? ` | Class ${data.student.class_name}` : ""}
            {data.student.section ? ` Section ${data.student.section}` : ""}
            {data.meta.exam_type ? ` | ${data.meta.exam_type}` : ""}
            {` | ${data.meta.exam_name}`}
            {data.meta.exam_date ? ` | ${data.meta.exam_date}` : ""}
          </p>
        </div>
        <h2 className="glance-title">Performance At A Glance</h2>
      </header>
      <div className="analytics-kpis">
        <div>
          <span>Official Score</span>
          <strong>
            {score.official_score} / {score.max_score}
          </strong>
          <em>{pct(score.percentage)}</em>
        </div>
        <div>
          <span>Accuracy</span>
          <strong>{pct(score.accuracy)}</strong>
          <em>
            {score.right} / {attempts || "—"}
          </em>
        </div>
        <div>
          <span>Attempt Rate</span>
          <strong>{pct(score.attempt_rate)}</strong>
          <em>
            {attempts} / {eligible || "—"}
          </em>
        </div>
      </div>
      <h3>
        {score.right + score.wrong + score.skipped + score.invalid} Questions | {score.right} Correct, {score.wrong} Wrong, {score.skipped} Skipped
      </h3>
      <p>
        <span className="flag-strength">Correct</span> / <span className="flag-wrong">Wrong</span> / <span className="flag-skip">Skipped</span>
      </p>
      <CountBar
        parts={[
          { value: score.right, color: "#16856B" },
          { value: score.wrong, color: "#C84949" },
          { value: score.skipped, color: "#D99A27" },
        ]}
      />
      <h2>Subject Performance</h2>
      <table className="analytics-table">
        <thead>
          <tr>
            <th>Subject</th>
            <th>Question Outcomes</th>
            <th>R / W / S</th>
            <th>Score</th>
            <th>Accuracy</th>
          </tr>
        </thead>
        <tbody>
          {data.subjects.map((row) => (
            <tr key={row.subject_name}>
              <td>{row.subject_name}</td>
              <td>
                <CountBar
                  parts={[
                    { value: row.right, color: "#16856B" },
                    { value: row.wrong, color: "#C84949" },
                    { value: row.skipped, color: "#D99A27" },
                  ]}
                />
              </td>
              <td>
                {row.right} / {row.wrong} / {row.skipped}
              </td>
              <td>
                {row.score}/{row.max_score}
              </td>
              <td>{pct(row.accuracy)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2>{score.marks_gap} Marks Below Maximum</h2>
      <p>
        {split
          ? `${split.skipMarks} from skips (${score.skipped} x ${score.correct_marks! - (score.blank_marks || 0)}) + ${split.wrongMarks} from wrong answers (${score.wrong} x ${score.correct_marks! - score.wrong_marks!}). `
          : ""}
        {ranked.length >= 2 && score.marks_gap
          ? `${ranked[0].subject_name} and ${ranked[1].subject_name} account for ${pair} marks (${Math.round((1000 * pair) / score.marks_gap) / 10}%). `
          : ""}
        Recovery is a theoretical ceiling, not a forecast.
      </p>
      <h2>Strengths To Maintain | 100% Attempted Accuracy</h2>
      <table className="analytics-table">
        <thead>
          <tr>
            <th>Direct Topic Label</th>
            <th>Correct / Skipped</th>
            <th>Coverage</th>
          </tr>
        </thead>
        <tbody>
          {data.strengths.length ? (
            data.strengths.map((row) => {
              const right = row.right ?? row.questions.length;
              const eligible = row.eligible ?? right;
              const skipped = Math.max(eligible - right, 0);
              return (
                <tr key={`${row.subject_name}-${row.chapter_topic}`}>
                  <td>
                    {shortSubject(row.subject_name)} | {topicName(row.chapter_topic)}
                  </td>
                  <td>
                    <CountBar
                      parts={[
                        { value: right, color: "#16856B" },
                        { value: skipped, color: "#D99A27" },
                      ]}
                    />
                  </td>
                  <td>{row.coverage == null ? "Unavailable" : `${right}/${eligible} = ${Math.round(row.coverage)}%`}</td>
                </tr>
              );
            })
          ) : (
            <tr>
              <td>No strength met the evidence rule</td>
              <td>—</td>
              <td>Unavailable</td>
            </tr>
          )}
        </tbody>
      </table>
      <h2>Where The Marks Can Be Recovered</h2>
      <div className="analytics-cards">
        {data.subjects.map((row) => {
          const parts = splitMarks(row.skipped, row.wrong, row.marks_gap, score);
          return (
            <div className="recover-card" key={row.subject_name}>
              <small>{row.subject_name}</small>
              <strong>{row.marks_gap} Marks</strong>
              <CountBar
                slim
                parts={
                  parts
                    ? [
                        { value: parts.skipMarks, color: "#D99A27" },
                        { value: parts.wrongMarks, color: "#C84949" },
                      ]
                    : [
                        { value: row.skipped, color: "#D99A27" },
                        { value: row.wrong, color: "#C84949" },
                      ]
                }
              />
              <small>{parts ? `${parts.skipMarks} Skip / ${parts.wrongMarks} Wrong` : `${row.skipped} Skip / ${row.wrong} Wrong`}</small>
            </div>
          );
        })}
      </div>
      <p>Theoretical marks gap by subject; not a predicted score gain.</p>
    </>
  );
}

export default function AnalyticsReportPrint() {
  const { examId, sheetId } = useParams();
  const [params] = useSearchParams();
  const audience = (params.get("audience") === "admin" ? "admin" : "student") as "student" | "admin";
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [jobNote, setJobNote] = useState("");

  useEffect(() => {
    if (!examId || !sheetId) return;
    api
      .get<Snapshot>(`/api/analytics/students/${sheetId}/exams/${examId}/snapshot?audience=${audience}`)
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load analytics snapshot."));
  }, [examId, sheetId, audience]);

  const title = useMemo(() => {
    if (!data) return "Analytics Report";
    return audience === "student"
      ? `${data.student.roll_no} ${data.student.name} — Learning Report`
      : `${data.student.roll_no} ${data.student.name} — Academic Diagnostic`;
  }, [data, audience]);

  useEffect(() => {
    if (!title) return;
    const previous = document.title;
    document.title = title;
    return () => {
      document.title = previous;
    };
  }, [title]);

  function print() {
    document.querySelectorAll<HTMLDetailsElement>(".analytics-report details").forEach((el) => {
      el.open = true;
    });
    window.setTimeout(() => window.print(), 150);
  }

  async function downloadPdf() {
    if (!examId || !sheetId || busy) return;
    setBusy(true);
    setJobNote("");
    try {
      const job = await api.post<{ download_url: string; page_count: number; warnings: string[] }>("/api/analytics/reports", {
        exam_id: Number(examId),
        sheet_id: Number(sheetId),
        audience,
      });
      setJobNote(`Server PDF · ${job.page_count} page${job.page_count === 1 ? "" : "s"}${job.warnings?.length ? ` · ${job.warnings.length} note(s)` : ""}`);
      window.open(authFileUrl(job.download_url), "_blank", "noopener");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate the PDF.");
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <>
        <PageTitle icon="reports">Analytics Report</PageTitle>
        <p className="error">{error}</p>
      </>
    );
  }
  if (!data) return <p role="status">Preparing analytics report…</p>;

  const both = data.flags.both.reduce((sum, row) => sum + row.marks_gap, 0);
  const skipOnly = data.flags.skip_only.reduce((sum, row) => sum + row.marks_gap, 0);
  const wrongOnly = data.flags.wrong_only.reduce((sum, row) => sum + row.marks_gap, 0);
  const detailed = audience === "admin";
  const pages = (
    <>
      <section className="analytics-page" aria-label="Performance At A Glance">
        <PerformanceBlock data={data} />
        {data.standing?.shown && (
          <p>
            {detailed && data.standing.rank != null ? `competition rank ${data.standing.rank} · ` : ""}
            {data.standing.rank != null ? `internal rank ${data.standing.rank} of ${data.standing.cohort_size}` : data.standing.cohort_name}
            {data.standing.percentile != null ? ` · internal percentile ${data.standing.percentile}` : ""}. This is not a national percentile.
            {detailed && data.standing.batch_average != null ? ` Batch average ${data.standing.batch_average}.` : ""}
          </p>
        )}
      </section>
      <section className="analytics-page" aria-label="Learning Gaps">
        <h2>Learning Gaps | Topic Evidence</h2>
        <p>
          {data.flags.both.length + data.flags.skip_only.length + data.flags.wrong_only.length} distinct direct topic labels. Presence of an
          error is not a severity threshold.
        </p>
        <div className="category-summary">
          <div>
            <span>Skip Only</span>
            <strong>
              {data.flags.skip_only.length} topics | {skipOnly} marks
            </strong>
          </div>
          <div>
            <span>Both</span>
            <strong>
              {data.flags.both.length} topics | {both} marks
            </strong>
          </div>
          <div>
            <span>Wrong Only</span>
            <strong>
              {data.flags.wrong_only.length} topics | {wrongOnly} marks
            </strong>
          </div>
        </div>
        <FlagTable title="Common Topics | Combined Intervention" rows={data.flags.both} detailed={detailed} />
        <FlagTable title="Skip Only | Investigate Coverage And Confidence" rows={data.flags.skip_only} detailed={detailed} />
        <FlagTable title="Wrong Only | Targeted Error Correction" rows={data.flags.wrong_only} detailed={detailed} />
        <h3>Counselling Priorities By Gap Type</h3>
        <div className="analytics-cards" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
          <div className="priority-card skip">
            <small>Skip Only</small>
            <strong>{skipOnly} Marks</strong>
            <small>Check time and confidence.</small>
          </div>
          <div className="priority-card both">
            <small>Both</small>
            <strong>{both} Marks</strong>
            <small>Review concepts and practice.</small>
          </div>
          <div className="priority-card wrong">
            <small>Wrong Only</small>
            <strong>{wrongOnly} Marks</strong>
            <small>Review incorrect answers.</small>
          </div>
        </div>
        <h2>Static Improvement Scenarios</h2>
        <p>These conversions use this test&apos;s marking scheme. They do not predict the next score.</p>
        <table className="analytics-table">
          <thead>
            <tr>
              <th>Converted To Correct</th>
              <th>Gain</th>
              <th>Illustrative Score</th>
            </tr>
          </thead>
          <tbody>
            {data.scenarios.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                <td>{row.gain}</td>
                <td>{row.projected_score}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3>Follow-Up In The Student Profile</h3>
        <p>Record verified error reasons in the student profile. No interactive controls are included in the PDF.</p>
        {!!data.meta.limitations.length && (
          <div className="analytics-limitations">
            {data.meta.limitations.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </div>
        )}
        <p className="analytics-footer">
          GV OMR Analytics 2.0 | {data.student.name} | {detailed ? "Academic Diagnostic Report" : "Confidential"} · Settings v
          {data.meta.settings_version}
        </p>
      </section>
    </>
  );

  return (
    <div className="analytics-report">
      <div className="no-print">
        <PageTitle
          icon="reports"
          actions={
            <>
              <Link className="btn secondary" to="/analytics">
                Back To Analytics
              </Link>
              <button type="button" onClick={print}>
                Print Preview
              </button>
              <button type="button" onClick={() => void downloadPdf()} disabled={busy}>
                {busy ? "Generating PDF…" : "Download PDF"}
              </button>
            </>
          }
        >
          {audience === "student" ? "Personal Learning Report" : "Academic Diagnostic Report"}
        </PageTitle>
        <p className="muted">
          {audience === "student"
            ? "The downloaded student PDF is exactly two A4 pages. This screen is the on-screen preview."
            : "The downloaded administrative PDF stays within eight A4 pages."}
          {jobNote ? ` ${jobNote}` : ""}
        </p>
      </div>
      {pages}
    </div>
  );
}
