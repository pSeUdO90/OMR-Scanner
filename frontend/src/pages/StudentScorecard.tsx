import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import AccuracyBars from "../components/AccuracyBars";
import PageTitle from "../components/PageTitle";
import { sortBySubjectName, sortSubjectNames } from "../subjectOrder";
import "./studentScorecard.css";

type Evidence = {
  right: number;
  wrong: number;
  blank: number;
  invalid: number;
  partial?: number;
  total: number;
  valid_accuracy: number | null;
};

type ScoreBreakdown = Evidence & { grace: number; score: number; max_score: number };
type SubjectBreakdown = ScoreBreakdown & { subject_id: number | null; subject_name: string };
type Concept = { id: number; path: string; subject_name?: string; chapter_topic?: string };
type Outcome = "right" | "wrong" | "blank" | "invalid" | "partial" | "grace";
type Question = {
  question_no: number;
  subject_name: string;
  marked: string | null;
  correct: string | null;
  outcome: Outcome;
  marks: number;
  concepts: Concept[];
  evidence_type: "direct" | "linked" | null;
};
type TopicOutcome = Concept & { questions: number[]; count: number };
type StrengthTopic = TopicOutcome & { accuracy: number };
type DifficultyFlag = {
  question_no: number;
  difficulty: "easy" | "hard";
  flag: "easy_wrong" | "hard_left";
  subject_name?: string;
  concepts?: string[];
};
type CarryoverTopic = Concept & { questions: number[]; prior_exams: string[]; prior_count: number };
type PeerTopicCompare = {
  peers: number;
  peer_right: number;
  peer_wrong: number;
  peer_left: number;
  students_right: number;
  students_wrong: number;
  students_left: number;
};
type SkipWrongTopic = Concept & {
  skip_questions: number[];
  wrong_questions: number[];
  skip_count: number;
  wrong_count: number;
  peers: PeerTopicCompare;
};
type SkipWrongComparison = {
  common: SkipWrongTopic[];
  skip_only: SkipWrongTopic[];
  wrong_only: SkipWrongTopic[];
};
export type Scorecard = {
  exam: { id: number; name: string; exam_date: string; exam_type: string };
  student: { name: string; roll_no: string; class_name: string; section: string; session: string };
  sheet_id: number;
  overall: ScoreBreakdown;
  percentage: number | null;
  subjects: SubjectBreakdown[];
  questions: Question[];
  mapped_questions: number;
  topics: (Concept & { direct: Evidence; linked: Evidence })[];
  topics_left: TopicOutcome[];
  topics_wrong: TopicOutcome[];
  topics_strength?: StrengthTopic[];
  difficulty_flags?: DifficultyFlag[];
  topics_carryover?: CarryoverTopic[];
  skip_wrong_comparison?: SkipWrongComparison;
  revision_priorities: (Concept & {
    wrong_questions: number[];
    blank_questions: number[];
    partial_questions?: number[];
    direct_questions: number;
  })[];
};

export type PrintSection = "accuracy" | "breakdown" | "left" | "wrong" | "insights" | "topics" | "questions";

export const PRINT_SECTION_LABELS: Record<PrintSection, string> = {
  accuracy: "Subject-Wise Accuracy",
  breakdown: "Subject Breakdown",
  left: "Chapter–Topics Left",
  wrong: "Chapter–Topics Marked Wrong",
  insights: "Learning Insights",
  topics: "Topic Evidence",
  questions: "Question Review",
};

const DEFAULT_PRINT_SECTIONS: Record<PrintSection, boolean> = {
  accuracy: true,
  breakdown: true,
  left: true,
  wrong: true,
  insights: true,
  topics: true,
  questions: false,
};

const outcomes: Record<Outcome, string> = {
  right: "Right",
  wrong: "Wrong",
  blank: "Blank",
  invalid: "Invalid",
  partial: "Partial Credit",
  grace: "Grace Awarded",
};

const percentage = (value: number | null) => (value === null ? "—" : `${value}%`);
const displayMarked = (value: string | null) => (value === "MULTI" ? "Multiple Marks" : value || "Blank");
const conceptLabel = (concept: Concept) => concept.chapter_topic || concept.path;
const conceptSubject = (concept: Concept) =>
  concept.subject_name || concept.path.split(/\s*[→>]\s*/)[0] || "Unassigned";

/** Browser Save-as-PDF suggests document.title; strip characters Windows rejects. */
export function scorecardPdfTitle(student: Scorecard["student"]) {
  const roll = (student.roll_no || "").trim();
  const name = (student.name || "").trim();
  const raw = [roll, name].filter(Boolean).join(" ") || "Student Scorecard";
  return raw.replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();
}

function peerSummary(peers: PeerTopicCompare) {
  if (!peers.peers) return "No peer answers on these questions yet.";
  return (
    `${peers.peers} other student${peers.peers === 1 ? "" : "s"} · ` +
    `responses R ${peers.peer_right} / W ${peers.peer_wrong} / L ${peers.peer_left} · ` +
    `students mostly right ${peers.students_right}, wrong ${peers.students_wrong}, left ${peers.students_left}`
  );
}

function SkipWrongTopicList({ rows, mode }: { rows: SkipWrongTopic[]; mode: "common" | "skip" | "wrong" }) {
  if (!rows.length) return <p className="muted">None.</p>;
  return (
    <ul className="skip-wrong-list">
      {rows.map((row) => (
        <li key={`${mode}-${row.id}`}>
          <strong>{conceptLabel(row)}</strong> · {conceptSubject(row)}
          <br />
          {mode !== "wrong" && !!row.skip_questions.length && (
            <span>Skipped Q{row.skip_questions.join(", Q")}</span>
          )}
          {mode === "common" && !!row.skip_questions.length && !!row.wrong_questions.length && " · "}
          {mode !== "skip" && !!row.wrong_questions.length && (
            <span>Wrong Q{row.wrong_questions.join(", Q")}</span>
          )}
          <br />
          <small className="muted">Peers: {peerSummary(row.peers)}</small>
        </li>
      ))}
    </ul>
  );
}

function parseSections(flags?: string | null): Set<PrintSection> {
  if (!flags) return new Set((Object.keys(DEFAULT_PRINT_SECTIONS) as PrintSection[]).filter((key) => DEFAULT_PRINT_SECTIONS[key]));
  return new Set(
    flags
      .split(",")
      .map((part) => part.trim())
      .filter((part): part is PrintSection => part in PRINT_SECTION_LABELS),
  );
}

function SubjectRow({ name, result, advanced }: { name: string; result: ScoreBreakdown; advanced: boolean }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>{result.right}</td>
      <td>{result.wrong}</td>
      <td>{result.blank}</td>
      <td>{result.invalid}</td>
      {advanced && <td>{result.partial ?? 0}</td>}
      <td>{result.grace}</td>
      <td>
        {result.score} / {result.max_score}
      </td>
      <td>{percentage(result.valid_accuracy)}</td>
    </tr>
  );
}

function TopicCell({ evidence }: { evidence: Evidence }) {
  if (!evidence.total) return <td>—</td>;
  return (
    <td>
      <strong>
        {evidence.total} {evidence.total === 1 ? "question" : "questions"}
      </strong>
      <br />
      {evidence.right} right · {evidence.wrong} wrong · {evidence.blank} blank · {evidence.invalid} invalid
      {evidence.partial !== undefined && <> · {evidence.partial} partial</>}
      {evidence.valid_accuracy !== null && (
        <>
          <br />
          {percentage(evidence.valid_accuracy)} valid-answer accuracy
        </>
      )}
    </td>
  );
}

function QuestionTable({ questions }: { questions: Question[] }) {
  return (
    <section className="subject-question-table">
      <div className="table-scroll">
        <table className="scorecard-questions">
          <thead>
            <tr>
              <th scope="col">Q</th>
              <th scope="col">Subject</th>
              <th scope="col">Your Mark</th>
              <th scope="col">Key</th>
              <th scope="col">Result</th>
              <th scope="col">Marks</th>
              <th scope="col">Concepts</th>
            </tr>
          </thead>
          <tbody>
            {questions.map((question) => (
              <tr key={question.question_no}>
                <th scope="row">{question.question_no}</th>
                <td>{question.subject_name}</td>
                <td>{displayMarked(question.marked)}</td>
                <td>{question.correct || "—"}</td>
                <td>{outcomes[question.outcome]}</td>
                <td>{question.marks}</td>
                <td>
                  {question.concepts.map((concept) => (
                    <div key={concept.id}>{conceptLabel(concept)}</div>
                  ))}
                  {question.evidence_type === "linked" && <small>Shared Evidence</small>}
                  {!question.concepts.length && "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Questions({ questions, expandAll = false }: { questions: Question[]; expandAll?: boolean }) {
  const groups = useMemo(() => {
    const map = new Map<string, Question[]>();
    for (const q of questions) {
      const name = q.subject_name || "Unassigned";
      map.set(name, [...(map.get(name) || []), q]);
    }
    return sortSubjectNames(map.keys()).map((name) => [name, map.get(name)!] as const);
  }, [questions]);

  return (
    <details className="scorecard-panel" open>
      <summary>
        <h3>Question Review By Subject</h3>
        <span>
          {questions.length} questions · {groups.length} {groups.length === 1 ? "subject" : "subjects"}
        </span>
      </summary>
      <div className="scorecard-panel-body">
        {groups.map(([name, rows], i) => (
          <details className="subject-question-review" key={name} open={expandAll || i === 0}>
            <summary>
              <strong>{name}</strong> · {rows.length} questions
            </summary>
            <QuestionTable questions={rows} />
          </details>
        ))}
      </div>
    </details>
  );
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
          <option key={name} value={name}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}

function TopicOutcomeList({
  title,
  rows,
  empty,
  expandAll = false,
}: {
  title: string;
  rows: TopicOutcome[];
  empty: string;
  expandAll?: boolean;
}) {
  const [subjectFilter, setSubjectFilter] = useState("");
  const subjects = useMemo(() => sortSubjectNames(rows.map(conceptSubject)), [rows]);
  const activeFilter = expandAll ? "" : subjectFilter;
  const filtered = rows.filter((row) => !activeFilter || conceptSubject(row) === activeFilter);
  return (
    <details className="scorecard-panel" open={expandAll || rows.length > 0}>
      <summary>
        <h3>{title}</h3>
        <span>
          {rows.length} {rows.length === 1 ? "topic" : "topics"}
        </span>
      </summary>
      <div className="scorecard-panel-body">
        {rows.length ? (
          <>
            <div className="analysis-toolbar">
              <p className="muted">Highest count first. Grace questions are excluded.</p>
              {!expandAll && <SubjectFilter value={subjectFilter} onChange={setSubjectFilter} subjects={subjects} />}
            </div>
            {filtered.length ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Subject</th>
                      <th scope="col">Chapter–Topic</th>
                      <th scope="col">Questions</th>
                      <th scope="col">Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((row) => (
                      <tr key={row.id}>
                        <td>{conceptSubject(row)}</td>
                        <td>{conceptLabel(row)}</td>
                        <td>{row.questions.map((q) => `Q${q}`).join(", ")}</td>
                        <td>{row.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">No matching topics for this filter.</p>
            )}
          </>
        ) : (
          <p>{empty}</p>
        )}
      </div>
    </details>
  );
}

export function ScorecardDocument({
  data,
  sections,
  expandAll = false,
}: {
  data: Scorecard;
  sections?: Set<PrintSection> | string | null;
  /** Force every included panel open (print/PDF), ignoring on-screen collapse. */
  expandAll?: boolean;
}) {
  const include =
    sections == null
      ? null
      : sections instanceof Set
        ? sections
        : parseSections(typeof sections === "string" ? sections : null);
  const printing = expandAll || include != null;
  const { exam, student, overall, questions } = data;
  const subjects = useMemo(
    () => sortBySubjectName(data.subjects, (row) => row.subject_name),
    [data.subjects],
  );
  const topics = data.topics ?? [];
  const topics_left = data.topics_left ?? [];
  const topics_wrong = data.topics_wrong ?? [];
  const topics_strength = data.topics_strength ?? [];
  const difficulty_flags = data.difficulty_flags ?? [];
  const topics_carryover = data.topics_carryover ?? [];
  const skipWrong = data.skip_wrong_comparison ?? { common: [], skip_only: [], wrong_only: [] };
  const advanced = overall.partial !== undefined;
  const easyWrong = difficulty_flags.filter((row) => row.flag === "easy_wrong");
  const hardLeft = difficulty_flags.filter((row) => row.flag === "hard_left");
  const hasSkipWrong =
    !!skipWrong.common.length || !!skipWrong.skip_only.length || !!skipWrong.wrong_only.length
    || !!topics_left.length || !!topics_wrong.length;
  const hasInsights = !!(topics_strength.length || topics_carryover.length || difficulty_flags.length || hasSkipWrong);
  const [topicSubjectFilter, setTopicSubjectFilter] = useState("");
  const classSection = [student.class_name && `Class ${student.class_name}`, student.section && `Section ${student.section}`]
    .filter(Boolean)
    .join(" · ");
  const topicSubjects = useMemo(() => sortSubjectNames(topics.map(conceptSubject)), [topics]);
  const activeTopicFilter = printing ? "" : topicSubjectFilter;
  const filteredTopics = topics.filter((topic) => !activeTopicFilter || conceptSubject(topic) === activeTopicFilter);
  const show = (key: PrintSection) => !include || include.has(key);

  return (
    <article className="card student-scorecard-document" aria-label="Student scorecard">
      <header className="scorecard-identity">
        <div className="scorecard-identity-main">
          <p className="scorecard-kicker">Student Scorecard · Published Result</p>
          <h2>{student.name}</h2>
          <p>{[`Roll ${student.roll_no}`, classSection, student.session].filter(Boolean).join(" · ")}</p>
          <h3>{exam.name}</h3>
          <p>{[exam.exam_date, exam.exam_type].filter(Boolean).join(" · ")}</p>
        </div>
        {show("accuracy") && (
          <AccuracyBars
            compact
            rows={subjects.map((subject) => ({ name: subject.subject_name, accuracy: subject.valid_accuracy }))}
          />
        )}
        <div className="scorecard-total">
          <span>Official Score</span>
          <strong>
            {overall.score} / {overall.max_score}
          </strong>
          {data.percentage !== null && <span>{percentage(data.percentage)}</span>}
        </div>
      </header>

      {show("breakdown") && (
        <details className="scorecard-panel" open>
          <summary>
            <h3 id="scorecard-breakdown">Subject Breakdown</h3>
            <span>
              Overall {overall.right}/{overall.wrong}/{overall.blank}
              {subjects.length ? ` · ${subjects.length} subjects` : ""}
            </span>
          </summary>
          <div className="scorecard-panel-body">
            <p>
              Grace is included in marks but counted separately from correct answers. Accuracy is{" "}
              {advanced ? "right ÷ (right + wrong + partial)" : "right ÷ (right + wrong)"}; blanks, invalid marks and grace
              are excluded.
            </p>
            <div className="table-scroll">
              <table aria-labelledby="scorecard-breakdown">
                <thead>
                  <tr>
                    <th scope="col">Subject</th>
                    <th scope="col">Right</th>
                    <th scope="col">Wrong</th>
                    <th scope="col">Blank</th>
                    <th scope="col">Invalid</th>
                    {advanced && <th scope="col">Partial</th>}
                    <th scope="col">Grace</th>
                    <th scope="col">Score</th>
                    <th scope="col">Accuracy</th>
                  </tr>
                </thead>
                <tbody>
                  <SubjectRow name="Overall" result={overall} advanced={advanced} />
                  {subjects.map((subject) => (
                    <SubjectRow
                      key={subject.subject_id ?? "unassigned"}
                      name={subject.subject_name}
                      result={subject}
                      advanced={advanced}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </details>
      )}

      {show("left") && (
        <TopicOutcomeList
          title="Chapter–Topics Left By The Student"
          rows={topics_left}
          empty="No skipped answers on directly mapped topics in this exam."
          expandAll={printing}
        />
      )}
      {show("wrong") && (
        <TopicOutcomeList
          title="Chapter–Topics Marked Wrong By The Student"
          rows={topics_wrong}
          empty="No wrong answers on directly mapped topics in this exam."
          expandAll={printing}
        />
      )}

      {show("insights") && hasInsights && (
        <details className="scorecard-panel" open>
          <summary>
            <h3>Learning Insights</h3>
            <span>Strengths · Skip vs Wrong · Difficulty · Carryover</span>
          </summary>
          <div className="scorecard-panel-body learning-insights">
            <p className="muted">
              Skips often mean not taught or rushed; wrongs point to misconception. Easy wrongs may be careless; hard blanks
              often mean the idea was never secured.
            </p>
            {!!topics_strength.length && (
              <section>
                <h4>Strengths To Keep</h4>
                <ul>
                  {topics_strength.map((row) => (
                    <li key={`strength-${row.id}`}>
                      <strong>{conceptLabel(row)}</strong> · {conceptSubject(row)} · {row.accuracy}% · Q
                      {row.questions.join(", Q")}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {hasSkipWrong && (
              <section>
                <h4>High-Skip Vs High-Wrong</h4>
                <p className="muted">
                  {topics_left.length} skip-heavy · {topics_wrong.length} wrong-heavy · {skipWrong.common.length}{" "}
                  shared. Skips point to coverage gaps; wrongs to reteach. Peer counts use other evaluated students on
                  this student’s flagged questions.
                </p>
                <h5>Common Topics (Skip And Wrong)</h5>
                <SkipWrongTopicList rows={skipWrong.common} mode="common" />
                <h5>Skip Only</h5>
                <SkipWrongTopicList rows={skipWrong.skip_only} mode="skip" />
                <h5>Wrong Only</h5>
                <SkipWrongTopicList rows={skipWrong.wrong_only} mode="wrong" />
              </section>
            )}
            {!!difficulty_flags.length && (
              <section>
                <h4>Question Difficulty Band</h4>
                {!!easyWrong.length && (
                  <p>
                    Easy items marked wrong (check carelessness):{" "}
                    {easyWrong.map((row) => `Q${row.question_no}`).join(", ")}
                  </p>
                )}
                {!!hardLeft.length && (
                  <p>
                    Hard items left blank (teach or revise first):{" "}
                    {hardLeft.map((row) => `Q${row.question_no}`).join(", ")}
                  </p>
                )}
              </section>
            )}
            {!!topics_carryover.length && (
              <section>
                <h4>Cross-Test Carryover</h4>
                <ul>
                  {topics_carryover.map((row) => (
                    <li key={`carry-${row.id}`}>
                      <strong>{conceptLabel(row)}</strong> wrong again here after earlier misses in{" "}
                      {row.prior_exams.join(", ")} ({row.prior_count} prior wrong
                      {row.prior_count === 1 ? "" : "s"}).
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        </details>
      )}

      {show("topics") && topics.length > 0 && (
        <details className="scorecard-panel" {...(printing ? { open: true } : {})}>
          <summary>
            <h3 id="scorecard-topics">Topic Evidence</h3>
            <span>
              {topics.length} {topics.length === 1 ? "concept" : "concepts"}
            </span>
          </summary>
          <div className="scorecard-panel-body">
            <div className="analysis-toolbar">
              <p>
                Direct questions are tagged to one concept. Shared evidence is a question tagged to more than one concept;
                those counts are shown for context and should not be added across topics or used alone for revision.
              </p>
              {!printing && (
                <SubjectFilter value={topicSubjectFilter} onChange={setTopicSubjectFilter} subjects={topicSubjects} />
              )}
            </div>
            <div className="table-scroll">
              <table aria-labelledby="scorecard-topics">
                <thead>
                  <tr>
                    <th scope="col">Subject</th>
                    <th scope="col">Chapter–Topic</th>
                    <th scope="col">Direct Evidence</th>
                    <th scope="col">Shared Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTopics.map((topic) => (
                    <tr key={topic.id}>
                      <td>{conceptSubject(topic)}</td>
                      <th scope="row">{conceptLabel(topic)}</th>
                      <TopicCell evidence={topic.direct} />
                      <TopicCell evidence={topic.linked} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!filteredTopics.length && <p className="muted">No matching topics for this filter.</p>}
          </div>
        </details>
      )}

      {show("questions") && <Questions questions={questions} expandAll={printing} />}
    </article>
  );
}

function PrintIncludeModal({
  onClose,
  onPrint,
  suggestedFileName,
}: {
  onClose: () => void;
  onPrint: (sections: Record<PrintSection, boolean>) => void;
  suggestedFileName?: string;
}) {
  const [sections, setSections] = useState(DEFAULT_PRINT_SECTIONS);
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="print-include-title">
      <div className="modal" style={{ maxWidth: 440 }}>
        <h3 id="print-include-title">Print / Save PDF</h3>
        <p className="muted">Choose which scorecard sections to include. Collapsed panels are still exported when selected.</p>
        {suggestedFileName && (
          <p className="muted">
            Suggested file name: <strong>{suggestedFileName}.pdf</strong>
          </p>
        )}
        <fieldset>
          <legend>Include In PDF</legend>
          {(Object.keys(PRINT_SECTION_LABELS) as PrintSection[]).map((key) => (
            <label key={key} className="inline-check">
              <input
                type="checkbox"
                checked={sections[key]}
                onChange={(event) => setSections({ ...sections, [key]: event.target.checked })}
              />
              {PRINT_SECTION_LABELS[key]}
            </label>
          ))}
        </fieldset>
        <div className="row-actions">
          <button type="button" className="secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            disabled={!Object.values(sections).some(Boolean)}
            onClick={() => onPrint(sections)}
          >
            Print / Save PDF
          </button>
        </div>
      </div>
    </div>
  );
}

type Result = { data: Scorecard } | { error: string };

export default function StudentScorecard() {
  const { id, sheetId } = useParams();
  return <ScorecardPage key={`${id}/${sheetId}`} id={id} sheetId={sheetId} />;
}

function ScorecardPage({ id, sheetId }: { id?: string; sheetId?: string }) {
  const validExam = id && /^[1-9]\d*$/.test(id);
  const valid = validExam && sheetId && /^[1-9]\d*$/.test(sheetId);
  const [result, setResult] = useState<Result | null>(null);
  const [printOpen, setPrintOpen] = useState(false);
  const [printSections, setPrintSections] = useState<Set<PrintSection> | null>(null);

  useEffect(() => {
    if (!valid) return;
    let active = true;
    api.get<Scorecard>(`/api/exams/${id}/scorecards/${sheetId}`).then(
      (data) => {
        if (active) setResult({ data });
      },
      (error) => {
        if (active) setResult({ error: error instanceof Error ? error.message : "Could not load scorecard" });
      },
    );
    return () => {
      active = false;
    };
  }, [id, sheetId, valid]);

  const data = result && "data" in result ? result.data : null;
  const error = !valid ? "Invalid exam or sheet ID" : result && "error" in result ? result.error : null;
  const pdfTitle = data ? scorecardPdfTitle(data.student) : "";

  // Keep the PDF suggested name on the tab the whole time this scorecard is open.
  useEffect(() => {
    if (!pdfTitle) return;
    const previousTitle = document.title;
    document.title = pdfTitle;
    return () => {
      document.title = previousTitle;
    };
  }, [pdfTitle]);

  function handlePrint(sections: Record<PrintSection, boolean>) {
    const selected = new Set((Object.keys(sections) as PrintSection[]).filter((key) => sections[key]));
    if (pdfTitle) document.title = pdfTitle;
    setPrintSections(selected);
    setPrintOpen(false);
    const restore = () => {
      setPrintSections(null);
      if (pdfTitle) document.title = pdfTitle;
      window.removeEventListener("afterprint", restore);
    };
    window.addEventListener("afterprint", restore);
    // Expand selected panels, then give Chromium time to pick up document.title for Save as PDF.
    requestAnimationFrame(() => {
      document.querySelectorAll<HTMLDetailsElement>(".student-scorecard-document details").forEach((el) => {
        el.open = true;
      });
      window.setTimeout(() => window.print(), 150);
    });
  }

  return (
    <div className="student-scorecard-page">
      <div className="no-print">
        <PageTitle
          icon="results"
          actions={
            <>
              {validExam && (
                <Link className="btn secondary" to={`/exams/${id}/results`}>
                  Back To Results
                </Link>
              )}
              {valid && data && (
                <Link className="btn secondary" to={`/analytics/print/${id}/${sheetId}?audience=student`}>
                  Learning Report
                </Link>
              )}
              <button type="button" disabled={!data} onClick={() => setPrintOpen(true)}>
                Print / Save PDF
              </button>
            </>
          }
        >
          Student Scorecard
        </PageTitle>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!error && !data && <p role="status">Loading scorecard…</p>}
      </div>
      {data && <ScorecardDocument data={data} sections={printSections ?? undefined} />}
      {printOpen && (
        <PrintIncludeModal
          onClose={() => setPrintOpen(false)}
          onPrint={handlePrint}
          suggestedFileName={pdfTitle || undefined}
        />
      )}
    </div>
  );
}
