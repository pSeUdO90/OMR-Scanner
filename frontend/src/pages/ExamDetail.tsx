import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, Exam, Layout, Student, Subject } from "../api";
import { classAssignmentLabel } from "../academics";
import { describeMarkingSection, IIT_JEE_ADV_LABEL, markingPayload } from "../examMarking";
import { DeleteButton, EditButton } from "../components/ActionButtons";
import { useConfirm } from "../components/ConfirmProvider";
import OnlineTaggingPush from "../components/OnlineTaggingPush";
import ExamForm, { ExamFormState, examToForm } from "../components/ExamForm";
import ExamRosterPanel from "../components/ExamRosterPanel";
import EvaluationPanel from "../components/EvaluationPanel";
import QuestionConceptMapping from "../components/QuestionConceptMapping";
import PageTitle from "../components/PageTitle";
import {useAuth} from "../auth";
import {ExamResultsPanel} from "./Results";

type Sheet = {
  id: number;
  filename: string;
  status: string;
  detected_roll: string;
  student_name: string;
  raw_score: number;
  max_score: number;
  right_count: number;
  wrong_count: number;
  left_count: number;
  error_message: string;
};

export default function ExamDetail() {
  const { id } = useParams();
  const {user}=useAuth();
  const can=(resource:string,action="view")=>(user?.permissions?.[resource]||[]).includes(action);
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "overview";
  const [exam, setExam] = useState<Exam | null>(null);
  const [sheets, setSheets] = useState<Sheet[]>([]);
  const [keyString, setKeyString] = useState("");
  const [layouts, setLayouts] = useState<Layout[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [form, setForm] = useState<ExamFormState | null>(null);
  const [maps, setMaps] = useState<{ subject_id?: number; subject?: string; start_q: number; end_q: number }[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const confirm = useConfirm();

  const load = async () => {
    const [e, layoutRows, subjectRows, studentRows] = await Promise.all([
      api.get<Exam>(`/api/exams/${id}`),
      can("exams","edit")?api.get<Layout[]>("/api/layouts"):Promise.resolve([]),
      can("exams","edit")?api.get<Subject[]>("/api/subjects"):Promise.resolve([]),
      can("exams","edit")?api.get<Student[]>("/api/students"):Promise.resolve([]),
    ]);
    setExam(e);
    setLayouts(layoutRows.filter((item: Layout) => item.is_finalized || item.is_builtin || item.id === e.layout_id));
    setSubjects(subjectRows);
    setStudents(studentRows);
    setForm(examToForm(e));
    setMaps(e.subject_maps.map((m: Exam["subject_maps"][number]) => ({
      subject_id: m.subject_id,
      subject: m.subject_name,
      start_q: m.start_q,
      end_q: m.end_q,
    })));
    const letters = Object.entries(e.answer_key || {})
      .sort((a, b) => Number(a[0]) - Number(b[0]))
      .map(([, v]) => v)
      .join("");
    setKeyString(letters);
    setSheets(can("evaluation")?await api.get<Sheet[]>(`/api/exams/${id}/sheets`):[]);
  };
  useEffect(() => { load().catch(e=>setErr(e instanceof Error?e.message:"Could not load exam")); }, [id]);

  const setTab = (next: string) => {
    const copy = new URLSearchParams(params);
    copy.set("tab", next);
    setParams(copy);
  };

  if (!exam || !form) return <p role="status">{err||"Loading…"}</p>;
  const locked = exam.status === "evaluated" || exam.status === "published";
  const iitJee = exam.marking_scheme === "iit_jee_adv";

  const onEdit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const updated = await api.put<Exam>(`/api/exams/${id}`, {
        ...form, ...markingPayload(form), subject_maps: maps, answer_key: exam.answer_key,
      });
      if (updated.id !== exam.id) {
        throw new Error("Save did not update this exam");
      }
      setMsg("Exam updated.");
      load();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not update exam");
    }
  };

  return (
    <>
      <PageTitle icon="exams">{exam.name}</PageTitle>
      <p className="muted">
        {exam.exam_type} · {exam.exam_date}
        {` · ${classAssignmentLabel(exam)}`}
        {exam.section ? ` · Sections ${exam.section}` : ""}
        {exam.batch ? ` · Batch ${exam.batch}` : ""}
        {exam.test_id ? ` · Test ID ${exam.test_id}` : ""}
        {exam.test_no ? ` · Test No ${exam.test_no}` : ""}
        {" · "}{exam.duration_minutes} min · marking {iitJee
          ? IIT_JEE_ADV_LABEL
          : `+${exam.correct_marks}/${exam.wrong_marks}/${exam.unattempted_marks}`} · layout {exam.layout_name}
      </p>
      <div className="tabs">
        {can("exams")&&<button type="button" className={tab === "overview" ? "active" : ""} onClick={() => setTab("overview")}>Overview</button>}
        {can("exams","edit")&&<EditButton className={tab === "edit" ? "active" : ""} onClick={() => setTab("edit")}>Edit</EditButton>}
        {can("evaluation")&&<button type="button" className={tab === "evaluation" ? "active" : ""} onClick={() => setTab("evaluation")}>Evaluation</button>}
        {can("exams")&&<button type="button" className={tab === "roster" ? "active" : ""} onClick={() => setTab("roster")}>Exam roster</button>}
        {can("exams")&&<button type="button" className={tab === "concepts" ? "active" : ""} onClick={() => setTab("concepts")}>Syllabus mapping</button>}
        {can("reports")&&<button type="button" className={tab === "results" ? "active" : ""} onClick={()=>setTab("results")}>Results</button>}
        {can("exams","delete")&&<DeleteButton
          onClick={async () => {
                    const ok = await confirm({ title: "Delete exam", message: `Delete exam “${exam.name}”? This cannot be undone.` });
                    if (!ok) return;
            try {
              await api.del(`/api/exams/${id}`);
              navigate("/exams");
            } catch (error) {
              setErr(error instanceof Error ? error.message : "Could not delete exam");
            }
          }}
        >
          Delete
        </DeleteButton>}
      </div>

      <div className="exam-tab-content" role="region" aria-label="Selected exam section">
      {tab === "results" && <ExamResultsPanel examId={String(exam.id)} embedded/>}
      {tab === "overview" && iitJee && (
        <div className="card">
          <h3>{IIT_JEE_ADV_LABEL} marking sections</h3>
          <p className="muted">Blank answers score 0.
            {exam.marking_sections?.some(({ kind }) => kind === "numeric") && " Enter numeric responses manually in Scan Review."}
          </p>
          <ul>{(exam.marking_sections ?? []).map((section) => (
            <li key={section.start_q}>{describeMarkingSection(section)}</li>
          ))}</ul>
        </div>
      )}
      {tab === "overview" && (
        <div className="card">
          <h3>Subject question ranges</h3>
          <button type="button" className="secondary" onClick={()=>setTab('concepts')}>Map syllabus and linked concepts</button>
          {exam.subject_maps.map((m) => (
            <p key={m.id}>{m.subject_name}: Q{m.start_q}–Q{m.end_q} ({m.end_q - m.start_q + 1} questions)</p>
          ))}
        </div>
      )}

      {tab === "edit" && (
        <>
          <h3>Edit this exam</h3>
          <p className="muted">Changes are saved on this exam. A new exam is not created.</p>
          {msg && <p>{msg}</p>}
          <ExamForm
            form={form}
            setForm={setForm}
            maps={maps}
            setMaps={setMaps}
            layouts={layouts}
            subjects={subjects}
            students={students}
            submitLabel="Save changes"
            onSubmit={onEdit}
            err={err}
            locked={locked}
          />
        </>
      )}
      {tab === "concepts" && <><OnlineTaggingPush/><QuestionConceptMapping key={exam.id} exam={exam}/></>}
      {tab === "roster" && <ExamRosterPanel key={exam.id} examId={exam.id} published={exam.status === "published"} onReview={() => setTab("evaluation")} />}

      {tab === "evaluation" && (
        <EvaluationPanel
          key={exam.id}
          exam={exam}
          sheets={sheets}
          keyString={keyString}
          setKeyString={setKeyString}
          onReload={load}
        />
      )}
      </div>
    </>
  );
}
