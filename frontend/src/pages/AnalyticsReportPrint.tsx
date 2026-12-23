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
  strengths: { chapter_topic: string; subject_name: string; path?: string; accuracy: number | null; coverage?: number | null; band: string; questions: number[]; right?: number; eligible?: number }[];
  flags: {
    both: FlagRow[];
    skip_only: FlagRow[];
    wrong_only: FlagRow[];
  };
  priorities: { label: string; subject_name: string; category: string; marks_gap: number; questions: number[]; action: string }[];
  scenarios: { label: string; projected_score: number; gain: number; converted_skips?: number; converted_wrongs?: number }[];
  standing: { cohort_name: string; cohort_size: number; rank: number | null; percentile: number | null; batch_average: number | null; shown: boolean } | null;
  chapters?: { subject_name: string; chapter: string; skip_count: number; wrong_count: number; marks_gap: number }[];
  questions?: { question_no: number; subject_name: string; outcome: string }[];
  actions?: { id: number; label: string; status: string; due_date?: string | null; shared?: boolean }[];
  target_label?: string;
  target_approved?: boolean;
};

type FlagRow = {
  chapter_topic: string;
  subject_name: string;
  skip_questions: number[];
  wrong_questions: number[];
  marks_gap: number;
  peers?: {
    peers?: number;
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
  const parts = label.split(/›|>|·|\//).map((part) => part.trim()).filter(Boolean);
  const leaf = parts[parts.length - 1] || label;
  const tail = leaf.includes(":") ? leaf.split(":").pop()?.trim() || leaf : leaf;
  return tail;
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
      {title ? <h3>{title}</h3> : null}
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
              const showPeers = detailed && peers && !peers.suppressed && (peers.response_denominator || 0) > 0;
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
                  {detailed ? (
                    <td>
                      {showPeers
                        ? `${peers?.peer_right}/${peers?.response_denominator} (${Math.round(peers?.correct_share || 0)}%)`
                        : "—"}
                    </td>
                  ) : null}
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
        {score.right + score.wrong + score.skipped + score.invalid} Questions | {score.right} Correct, {score.wrong} Wrong,{" "}
        {score.skipped} Skipped
        {score.invalid ? `, ${score.invalid} Invalid` : ""}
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
      <h2>Strengths To Keep</h2>
      {(() => {
        const kept = data.strengths
          .filter((row) => (row.accuracy ?? 0) >= 99 && (row.coverage ?? 100) >= 99 && row.band !== "partial")
          .sort((a, b) => (b.eligible || b.questions.length) - (a.eligible || a.questions.length));
        const shown = kept.slice(0, 6);
        if (!shown.length) return <p>None at 100% coverage on this test.</p>;
        return (
          <>
            <ul className="strength-list">
              {shown.map((row) => {
                const questions = row.questions?.length ? `Q${row.questions.join(", Q")}` : "No question IDs";
                return (
                  <li key={`${row.subject_name}-${row.chapter_topic}`}>
                    <strong>{topicName(row.chapter_topic)}</strong> · {row.subject_name} · {row.right ?? row.questions.length}/{row.eligible ?? row.questions.length} correct · {questions}
                  </li>
                );
              })}
            </ul>
            {kept.length > shown.length && <p className="muted">+{kept.length - shown.length} more remain on the full scorecard.</p>}
          </>
        );
      })()}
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

function QuestionMap({ data }: { data: Snapshot }) {
  const questions = data.questions || [];
  const order = data.subjects.map((row) => row.subject_name);
  const groups = new Map<string, typeof questions>();
  for (const row of [...questions].sort((a, b) => a.question_no - b.question_no)) {
    const key = row.subject_name || "Unassigned";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(row);
  }
  const subjects = [...order.filter((name) => groups.has(name)), ...[...groups.keys()].filter((name) => !order.includes(name))];
  const color = (outcome: string) => {
    if (outcome === "right") return "#16856B";
    if (outcome === "wrong") return "#C84949";
    if (outcome === "blank" || outcome === "partial") return "#D99A27";
    return "#6D8491";
  };
  return (
    <div className="question-map">
      <div className="question-map-legend">
        <span>
          <i style={{ background: "#16856B" }} /> Correct
        </span>
        <span>
          <i style={{ background: "#C84949" }} /> Wrong
        </span>
        <span>
          <i style={{ background: "#D99A27" }} /> Skipped
        </span>
      </div>
      {subjects.length ? (
        subjects.map((subject) => {
          const rows = groups.get(subject) || [];
          const right = rows.filter((row) => row.outcome === "right").length;
          const wrong = rows.filter((row) => row.outcome === "wrong").length;
          const skipped = rows.filter((row) => row.outcome === "blank" || row.outcome === "partial").length;
          return (
            <div key={subject} className="question-map-subject">
              <strong>
                {subject} {right} Right / {wrong} Wrong / {skipped} Skip
              </strong>
              <div className="question-map-grid">
                {rows.map((row) => (
                  <span key={row.question_no} style={{ background: color(row.outcome) }} title={`Q${row.question_no}`}>
                    {row.question_no}
                  </span>
                ))}
              </div>
            </div>
          );
        })
      ) : (
        <p>Question map unavailable — no question outcomes on this snapshot.</p>
      )}
    </div>
  );
}

function peerPriorityRows(data: Snapshot, limit = 4): FlagRow[] {
  const rows = [...data.flags.both, ...data.flags.skip_only, ...data.flags.wrong_only].filter(
    (row) => row.peers && !row.peers.suppressed && row.peers.correct_share != null,
  );
  return rows.sort((a, b) => (a.peers!.correct_share! - b.peers!.correct_share!) || b.marks_gap - a.marks_gap).slice(0, limit);
}

function actionRows(data: Snapshot): { focus: string; action: string }[] {
  const shared = (data.actions || []).filter((row) => row.shared !== false);
  if (shared.length) {
    return shared.slice(0, 4).map((row, index) => ({ focus: String(index + 1).padStart(2, "0"), action: row.label }));
  }
  const rows: { focus: string; action: string }[] = [];
  if (data.strengths.length) {
    const subjects = [...new Set(data.strengths.map((row) => row.subject_name))].slice(0, 2);
    rows.push({
      focus: "01 Maintain strengths",
      action: `Continue spaced revision in ${subjects.join(" and ")}; validate partial strengths with new questions.`,
    });
  }
  const bySkip = [...data.subjects].sort((a, b) => b.skipped - a.skipped || b.marks_gap - a.marks_gap);
  if (bySkip[0]?.skipped) {
    rows.push({
      focus: `0${rows.length + 1} ${bySkip[0].subject_name} skips`,
      action: `Review skipped ${bySkip[0].subject_name} items. Investigate time, confidence and preparation.`,
    });
  }
  const byWrong = [...data.subjects].sort((a, b) => b.wrong - a.wrong || b.marks_gap - a.marks_gap);
  if (byWrong[0]?.wrong) {
    rows.push({
      focus: `0${rows.length + 1} ${byWrong[0].subject_name} errors`,
      action: `Review ${byWrong[0].wrong} wrong answers with the teacher, including high-gap chapters.`,
    });
  }
  const low = peerPriorityRows(data, 3);
  if (low.length) {
    rows.push({
      focus: `0${rows.length + 1} Shared difficulties`,
      action: `Refer ${low.map((row) => topicName(row.chapter_topic)).join(", ")} for teacher review of wording, key and difficulty.`,
    });
  }
  while (rows.length < 4) {
    rows.push({ focus: `0${rows.length + 1} Follow-up`, action: "Record verified reasons and reassessment in the student profile." });
  }
  return rows.slice(0, 4);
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

  const bothMarks = data.flags.both.reduce((sum, row) => sum + row.marks_gap, 0);
  const skipOnlyMarks = data.flags.skip_only.reduce((sum, row) => sum + row.marks_gap, 0);
  const wrongOnlyMarks = data.flags.wrong_only.reduce((sum, row) => sum + row.marks_gap, 0);
  const detailed = audience === "admin";
  const chapters = data.chapters || [];
  const skipTarget = Math.max(0, Math.floor((data.score.skipped * 2) / 3));
  const wrongTarget = Math.max(0, Math.floor((data.score.wrong * 2) / 3));
  const pages =
    audience === "student" ? (
      <>
        <section className="analytics-page" aria-label="Performance At A Glance">
          <PerformanceBlock data={data} />
          {data.standing?.shown && (
            <p>
              {data.standing.rank != null ? `internal rank ${data.standing.rank} of ${data.standing.cohort_size}` : data.standing.cohort_name}
              {data.standing.percentile != null ? ` · internal percentile ${data.standing.percentile}` : ""}. This is not a national percentile.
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
                {data.flags.skip_only.length} topics | {skipOnlyMarks} marks
              </strong>
            </div>
            <div>
              <span>Both</span>
              <strong>
                {data.flags.both.length} topics | {bothMarks} marks
              </strong>
            </div>
            <div>
              <span>Wrong Only</span>
              <strong>
                {data.flags.wrong_only.length} topics | {wrongOnlyMarks} marks
              </strong>
            </div>
          </div>
          <FlagTable title="Common Topics | Combined Intervention" rows={data.flags.both} detailed={false} />
          <FlagTable title="Skip Only | Review Coverage And Confidence" rows={data.flags.skip_only} detailed={false} />
          <FlagTable title="Wrong Only | Targeted Error Correction" rows={data.flags.wrong_only} detailed={false} />
          <p>Ask about preparation, time, confidence and deliberate avoidance. These notes are not a diagnosis.</p>
          <h3>Counselling Priorities By Gap Type</h3>
          <div className="analytics-cards" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
            <div className="priority-card skip">
              <small>Skip Only</small>
              <strong>{skipOnlyMarks} Marks</strong>
              <small>Check time and confidence.</small>
            </div>
            <div className="priority-card both">
              <small>Both</small>
              <strong>{bothMarks} Marks</strong>
              <small>Review concepts and practice.</small>
            </div>
            <div className="priority-card wrong">
              <small>Wrong Only</small>
              <strong>{wrongOnlyMarks} Marks</strong>
              <small>Review incorrect answers.</small>
            </div>
          </div>
          <h3>Four Immediate Actions</h3>
          <table className="analytics-table">
            <thead>
              <tr>
                <th>Focus</th>
                <th>Recommended Action</th>
              </tr>
            </thead>
            <tbody>
              {actionRows(data).map((row) => (
                <tr key={row.focus}>
                  <td>{row.focus}</td>
                  <td>{row.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h2>Suggested Next Comparable Test Targets</h2>
          <table className="analytics-table">
            <thead>
              <tr>
                <th>Measure</th>
                <th>Current</th>
                <th>Suggested Target</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Skipped</td>
                <td>{data.score.skipped}</td>
                <td>{skipTarget} or fewer</td>
              </tr>
              <tr>
                <td>Wrong</td>
                <td>{data.score.wrong}</td>
                <td>{wrongTarget} or fewer</td>
              </tr>
            </tbody>
          </table>
          <h2>Score Improvement Scenarios | From {data.score.official_score} / {data.score.max_score}</h2>
          <p>Mathematical scenarios only. The downloaded PDF is Student Report Template V1.0, exactly two A4 pages.</p>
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
          {!!data.meta.omitted_topic_count && (
            <p>
              {data.meta.omitted_topic_count} lower-priority topic row(s) are not on this two-page report. The student profile keeps the full
              list.
            </p>
          )}
          <p className="analytics-footer">
            {data.meta.exam_name} | Roll {data.student.roll_no} | Student Report Template V1.0
          </p>
        </section>
      </>
    ) : (
      <>
        <section className="analytics-page" aria-label="Performance At A Glance">
          <PerformanceBlock data={data} />
          {data.standing?.shown && (
            <p>
              {data.standing.rank != null ? `competition rank ${data.standing.rank} · ` : ""}
              {data.standing.rank != null ? `internal rank ${data.standing.rank} of ${data.standing.cohort_size}` : data.standing.cohort_name}
              {data.standing.percentile != null ? ` · internal percentile ${data.standing.percentile}` : ""}. This is not a national percentile.
              {data.standing.batch_average != null ? ` Batch average ${data.standing.batch_average}.` : ""}
            </p>
          )}
        </section>
        <section className="analytics-page" aria-label="Learning Gaps">
          <h2>Learning Gaps | Topic Evidence</h2>
          <FlagTable title="Common Topics | Combined Intervention" rows={data.flags.both} detailed={detailed} />
          <FlagTable title="Skip Only | Investigate Coverage And Confidence" rows={data.flags.skip_only} detailed={detailed} />
          <FlagTable title="Wrong Only | Targeted Error Correction" rows={data.flags.wrong_only} detailed={detailed} />
          <h2>Chapter-Level Marks Opportunity</h2>
          <table className="analytics-table">
            <thead>
              <tr>
                <th>Chapter</th>
                <th>Skip</th>
                <th>Wrong</th>
                <th>Marks Gap</th>
              </tr>
            </thead>
            <tbody>
              {chapters.length ? (
                chapters.map((cell) => (
                  <tr key={`${cell.subject_name}-${cell.chapter}`}>
                    <td>{cell.subject_name} · {cell.chapter}</td>
                    <td>{cell.skip_count}</td>
                    <td>{cell.wrong_count}</td>
                    <td>{cell.marks_gap}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={4}>Chapter rollup is unavailable because no tagged gap was found.</td>
                </tr>
              )}
            </tbody>
          </table>
          <h2>Static Improvement Scenarios</h2>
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
          <p className="analytics-footer">
            GV OMR Analytics 2.0 | {data.student.name} | Academic Diagnostic Report · Settings v{data.meta.settings_version}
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
