import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import PageTitle from "../components/PageTitle";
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
type Concept = { id: number; path: string };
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
type Scorecard = {
  exam: { id: number; name: string; exam_date: string; exam_type: string };
  student: { name: string; roll_no: string; class_name: string; section: string; session: string };
  sheet_id: number;
  overall: ScoreBreakdown;
  percentage: number | null;
  subjects: SubjectBreakdown[];
  questions: Question[];
  mapped_questions: number;
  topics: (Concept & { direct: Evidence; linked: Evidence })[];
  revision_priorities: (Concept & { wrong_questions: number[]; blank_questions: number[]; partial_questions?: number[]; direct_questions: number })[];
};

const outcomes: Record<Outcome, string> = {
  right: "Right",
  wrong: "Wrong",
  blank: "Blank",
  invalid: "Invalid",
  partial: "Partial credit",
  grace: "Grace awarded",
};

const percentage = (value: number | null) => value === null ? "—" : `${value}%`;
const displayMarked = (value: string | null) => value === "MULTI" ? "Multiple marks" : value || "Blank";

function SubjectRow({ name, result, advanced }: { name: string; result: ScoreBreakdown; advanced: boolean }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>{result.right}</td><td>{result.wrong}</td><td>{result.blank}</td><td>{result.invalid}</td>
      {advanced && <td>{result.partial ?? 0}</td>}
      <td>{result.grace}</td><td>{result.score} / {result.max_score}</td>
      <td>{percentage(result.valid_accuracy)}</td>
    </tr>
  );
}

function TopicCell({ evidence }: { evidence: Evidence }) {
  if (!evidence.total) return <td>—</td>;
  return (
    <td>
      <strong>{evidence.total} {evidence.total === 1 ? "question" : "questions"}</strong>
      <br />{evidence.right} right · {evidence.wrong} wrong · {evidence.blank} blank · {evidence.invalid} invalid
      {evidence.partial !== undefined && <> · {evidence.partial} partial</>}
      {evidence.valid_accuracy !== null && <><br />{percentage(evidence.valid_accuracy)} valid-answer accuracy</>}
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
              <th scope="col">Q</th><th scope="col">Subject</th><th scope="col">Your mark</th>
              <th scope="col">Key</th><th scope="col">Result</th><th scope="col">Marks</th><th scope="col">Concepts</th>
            </tr>
          </thead>
          <tbody>
            {questions.map(question => (
              <tr key={question.question_no}>
                <th scope="row">{question.question_no}</th>
                <td>{question.subject_name}</td><td>{displayMarked(question.marked)}</td>
                <td>{question.correct || "—"}</td><td>{outcomes[question.outcome]}</td>
                <td>{question.marks}</td>
                <td>
                  {question.concepts.map(concept => <div key={concept.id}>{concept.path}</div>)}
                  {question.evidence_type === "linked" && <small>Shared evidence</small>}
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

function Questions({questions}:{questions:Question[]}){
  const groups=new Map<string,Question[]>();
  for(const q of questions){const name=q.subject_name||'Unassigned';groups.set(name,[...(groups.get(name)||[]),q]);}
  return <section><h3>Question review by subject</h3>{[...groups].map(([name,rows],i)=><details className="subject-question-review" key={name} open={i===0}><summary>{name} · {rows.length} questions</summary><QuestionTable questions={rows}/></details>)}</section>;
}

function ScorecardDocument({ data }: { data: Scorecard }) {
  const { exam, student, overall, subjects, topics, revision_priorities, questions } = data;
  const advanced = overall.partial !== undefined;
  const classSection = [student.class_name && `Class ${student.class_name}`, student.section && `Section ${student.section}`].filter(Boolean).join(" · ");
  return (
    <article className="card student-scorecard-document" aria-label="Student scorecard">
      <header className="scorecard-identity">
        <div>
          <p className="scorecard-kicker">Student scorecard · Published result</p>
          <h2>{student.name}</h2>
          <p>{[`Roll ${student.roll_no}`, classSection, student.session].filter(Boolean).join(" · ")}</p>
          <h3>{exam.name}</h3>
          <p>{[exam.exam_date, exam.exam_type].filter(Boolean).join(" · ")}</p>
        </div>
        <div className="scorecard-total">
          <span>Official score</span>
          <strong>{overall.score} / {overall.max_score}</strong>
          {data.percentage !== null && <span>{percentage(data.percentage)}</span>}
        </div>
      </header>

      <section aria-labelledby="scorecard-breakdown">
        <h3 id="scorecard-breakdown">Subject breakdown</h3>
        <p>Grace is included in marks but counted separately from correct answers. Accuracy is {advanced ? "right ÷ (right + wrong + partial)" : "right ÷ (right + wrong)"}; blanks, invalid marks and grace are excluded.</p>
        <div className="table-scroll">
          <table aria-labelledby="scorecard-breakdown">
            <thead>
              <tr>
                <th scope="col">Subject</th><th scope="col">Right</th><th scope="col">Wrong</th><th scope="col">Blank</th>
                <th scope="col">Invalid</th>{advanced && <th scope="col">Partial</th>}<th scope="col">Grace</th><th scope="col">Score</th><th scope="col">Accuracy</th>
              </tr>
            </thead>
            <tbody>
              <SubjectRow name="Overall" result={overall} advanced={advanced} />
              {subjects.map(subject => <SubjectRow key={subject.subject_id ?? "unassigned"} name={subject.subject_name} result={subject} advanced={advanced} />)}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="scorecard-priorities">
        <h3 id="scorecard-priorities">Revision priorities</h3>
        {topics.length ? (
          <>
            <p>Based on {data.mapped_questions} mapped {data.mapped_questions === 1 ? "question" : "questions"} out of {overall.total - overall.grace} non-grace questions in this exam. These are review suggestions from one test, not measures of mastery.</p>
            {revision_priorities.length ? (
              <ol className="scorecard-priorities">
                {revision_priorities.map(priority => (
                  <li key={priority.id}>
                    <strong>{priority.path}</strong> · {priority.direct_questions} directly mapped {priority.direct_questions === 1 ? "question" : "questions"}
                    {priority.wrong_questions.length > 0 && <div>Review your answers: {priority.wrong_questions.map(q => `Q${q}`).join(", ")}.</div>}
                    {priority.blank_questions.length > 0 && <div>Try the questions you left blank: {priority.blank_questions.map(q => `Q${q}`).join(", ")}.</div>}
                    {!!priority.partial_questions?.length && <div>Review the options missed for full credit: {priority.partial_questions.map(q => `Q${q}`).join(", ")}.</div>}
                  </li>
                ))}
              </ol>
            ) : <p>No {advanced ? "wrong, blank or partially correct" : "wrong or blank"} answers on directly mapped questions in active concepts. Use the question review to check shared or invalid marks.</p>}
          </>
        ) : <p>No concept mappings are available for this exam’s non-grace questions. Use the question review to plan revision.</p>}
      </section>

      {topics.length > 0 && (
        <section aria-labelledby="scorecard-topics">
          <h3 id="scorecard-topics">Topic evidence</h3>
          <p>Direct questions are tagged to one concept. Shared questions appear under each tagged concept, so shared counts should not be added across topics.</p>
          <div className="table-scroll">
            <table aria-labelledby="scorecard-topics">
              <thead><tr><th scope="col">Concept</th><th scope="col">Direct evidence</th><th scope="col">Shared evidence</th></tr></thead>
              <tbody>
                {topics.map(topic => (
                  <tr key={topic.id}><th scope="row">{topic.path}</th><TopicCell evidence={topic.direct} /><TopicCell evidence={topic.linked} /></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <Questions questions={questions} />
    </article>
  );
}

type Result = { data: Scorecard } | { error: string };

export default function StudentScorecard() {
  const { id, sheetId } = useParams();
  // Remount on either parameter change so a previous scorecard is never printable during navigation.
  return <ScorecardPage key={`${id}/${sheetId}`} id={id} sheetId={sheetId} />;
}

function ScorecardPage({ id, sheetId }: { id?: string; sheetId?: string }) {
  const validExam = id && /^[1-9]\d*$/.test(id);
  const valid = validExam && sheetId && /^[1-9]\d*$/.test(sheetId);
  const [result, setResult] = useState<Result | null>(null);

  useEffect(() => {
    if (!valid) return;
    let active = true;
    api.get<Scorecard>(`/api/exams/${id}/scorecards/${sheetId}`).then(
      data => { if (active) setResult({ data }); },
      error => { if (active) setResult({ error: error instanceof Error ? error.message : "Could not load scorecard" }); },
    );
    return () => { active = false; };
  }, [id, sheetId, valid]);

  const data = result && "data" in result ? result.data : null;
  const error = !valid ? "Invalid exam or sheet ID" : result && "error" in result ? result.error : null;
  return (
    <div className="student-scorecard-page">
      <div className="no-print">
        <PageTitle icon="results" actions={(
          <>
            {validExam && <Link className="btn secondary" to={`/exams/${id}/results`}>Back to results</Link>}
            <button type="button" disabled={!data} onClick={() => window.print()}>Print / Save PDF</button>
          </>
        )}>
          Student scorecard
        </PageTitle>
        {error && <p className="error" role="alert">{error}</p>}
        {!error && !data && <p role="status">Loading scorecard…</p>}
      </div>
      {data && <ScorecardDocument data={data} />}
    </div>
  );
}
