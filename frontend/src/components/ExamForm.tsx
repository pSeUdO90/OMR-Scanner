import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, Exam, Layout, Student, Subject } from "../api";
import {sectionChoices,type RegisteredClass} from '../academics';
import SubjectMapsEditor, { SubjectMapRow } from "./SubjectMapsEditor";

export type ExamFormState = {
  name: string;
  exam_date: string;
  exam_type: string;
  duration_minutes: number;
  correct_marks: number;
  wrong_marks: number;
  unattempted_marks: number;
  layout_id: number;
  test_id: string;
  test_no: string;
  class_name: string;
  section: string;
  batch: string;
};

export function examToForm(exam: Exam): ExamFormState {
  return {
    name: exam.name,
    exam_date: exam.exam_date,
    exam_type: exam.exam_type,
    duration_minutes: exam.duration_minutes,
    correct_marks: exam.correct_marks,
    wrong_marks: exam.wrong_marks,
    unattempted_marks: exam.unattempted_marks,
    layout_id: exam.layout_id,
    test_id: exam.test_id || "",
    test_no: exam.test_no || "",
    class_name: exam.class_name || "",
    section: exam.section || "",
    batch: exam.batch || "",
  };
}

function selectedList(value: string) {
  return value.split(",").map((part) => part.trim()).filter(Boolean);
}

function SectionChecklist({
  options,
  value,
  disabled,
  onChange,
}: {
  options: string[];
  value: string;
  disabled: boolean;
  onChange: (next: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const selected = selectedList(value);
  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const label = selected.length ? selected.join(", ") : "All sections";
  return (
    <div className="check-dropdown" ref={root}>
      <button type="button" className="check-dropdown-toggle" disabled={disabled} onClick={() => setOpen((v) => !v)}>
        <span>{label}</span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="check-dropdown-menu">
          {options.length === 0 && <p className="muted">Create sections in Classes &amp; Sections first.</p>}
          {options.map((option) => (
            <label key={option}>
              <input
                type="checkbox"
                checked={selected.includes(option)}
                onChange={() => {
                  const next = selected.includes(option)
                    ? selected.filter((item) => item !== option)
                    : [...selected, option];
                  onChange(next.join(", "));
                }}
              />
              {option}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ExamForm({
  form,
  setForm,
  maps,
  setMaps,
  layouts,
  subjects,
  students = [],
  submitLabel,
  onSubmit,
  err,
  locked = false,
  templateMode = false,
}: {
  form: ExamFormState;
  setForm: (next: ExamFormState) => void;
  maps: SubjectMapRow[];
  setMaps: (next: SubjectMapRow[]) => void;
  layouts: Layout[];
  subjects: Subject[];
  students?: Student[];
  submitLabel: string;
  onSubmit: (e: FormEvent) => void;
  err: string;
  locked?: boolean;
  templateMode?: boolean;
}) {
  const [registered,setRegistered]=useState<RegisteredClass[]>([]),[registryError,setRegistryError]=useState('');
  useEffect(()=>{api.get<RegisteredClass[]>('/api/classes').then(setRegistered).catch(e=>setRegistryError(e.message));},[]);
  const applyLayout = (layout: Layout) => {
    const byName = Object.fromEntries(subjects.map((s) => [s.name, s.id]));
    setMaps(
      (layout.preview?.default_maps || []).map((m) => ({
        subject_id: byName[m.subject] || subjects[0]?.id || 0,
        subject: m.subject,
        start_q: m.start_q,
        end_q: m.end_q,
      }))
    );
  };
  const selectedLayout = layouts.find((l) => l.id === form.layout_id);
  const batches = useMemo(
    () => [...new Set(students.map((s) => s.session).filter(Boolean))].sort(),
    [students]
  );
  const classes=registered.map(row=>row.name);
  const sections=sectionChoices(registered,form.class_name);
  return (
    <form className="card exam-form" onSubmit={onSubmit}>
      {locked && <p className="error">This exam has been evaluated. Only the answer key can still be changed.</p>}
      {registryError&&<p className="error">{registryError}</p>}
      <div className="form-section">
        <h3>Exam Details</h3>
        <div className="row">
          <label>{templateMode?'Template name':'Exam Name'}<input disabled={locked} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
          {!templateMode&&<label className="exam-field-sm">Date<input disabled={locked} type="date" value={form.exam_date} onChange={(e) => setForm({ ...form, exam_date: e.target.value })} /></label>}
          <label className="exam-field-md">Type Of Exam
            <select disabled={locked} value={form.exam_type} onChange={(e) => setForm({ ...form, exam_type: e.target.value })}>
              {[...new Set([form.exam_type,"Unit Test", "Term", "Annual", "NEET Mock", "JEE Mock", "Custom"])].filter(Boolean).map((t) => <option key={t}>{t}</option>)}
            </select>
          </label>
          <label className="exam-field-sm">Duration (Minutes)<input disabled={locked} type="number" value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: Number(e.target.value) })} /></label>
        </div>
      </div>
      <div className="exam-split-row">
      <div className="form-section">
        <h3>Assignment</h3>
        <div className="row">
          {!templateMode&&<><label className="exam-field-sm">Test ID<input value={form.test_id || "0001"} disabled readOnly /></label>
          <label className="exam-field-sm">Test No<input disabled={locked} value={form.test_no} onChange={(e) => setForm({ ...form, test_no: e.target.value })} /></label></>}
          <label className="exam-field-md">Batch
            <select disabled={locked} value={form.batch} onChange={(e) => setForm({ ...form, batch: e.target.value, class_name: "", section: "" })}>
              <option value="">All Batches</option>
              {batches.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label className="exam-field-sm">Class
            <select disabled={locked} value={form.class_name} onChange={(e) => setForm({ ...form, class_name: e.target.value, section: "" })}>
              <option value="">All Classes</option>
              {classes.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label className="exam-field-md">Section
            <SectionChecklist
              options={sections}
              value={form.section}
              disabled={locked}
              onChange={(section) => setForm({ ...form, section })}
            />
          </label>
        </div>
      </div>
      <div className="form-section exam-marking-section">
        <h3>Marking Scheme</h3>
        <div className="row exam-marking-row">
          <label>Correct<input disabled={locked} type="number" step="0.5" value={form.correct_marks} onChange={(e) => setForm({ ...form, correct_marks: Number(e.target.value) })} /></label>
          <label>Wrong<input disabled={locked} type="number" step="0.5" value={form.wrong_marks} onChange={(e) => setForm({ ...form, wrong_marks: Number(e.target.value) })} /></label>
          <label>Left / Unattempted<input disabled={locked} type="number" step="0.5" value={form.unattempted_marks} onChange={(e) => setForm({ ...form, unattempted_marks: Number(e.target.value) })} /></label>
        </div>
      </div>
      </div>
      <div className="form-section">
        <h3>OMR Layout</h3>
        <div className="layout-picks">
          {layouts.map((l) => (
            <button
              key={l.id}
              type="button"
              disabled={locked}
              className={form.layout_id === l.id ? "" : "ghost"}
              onClick={() => {
                setForm({ ...form, layout_id: l.id });
                applyLayout(l);
              }}
            >
              {l.name} ({l.total_questions} Q)
            </button>
          ))}
        </div>
        {layouts.length === 0 && <p className="muted">Finalize An OMR Sheet In A4 OMR Studio, Then Return Here To Assign It.</p>}
        {selectedLayout && <p className="muted exam-layout-note">{selectedLayout.description}</p>}
        <SubjectMapsEditor maps={maps} setMaps={setMaps} subjects={subjects} locked={locked} />
      </div>
      {!locked && <p className="exam-form-actions"><button type="submit">{submitLabel}</button></p>}
      {err && <p className="error">{err}</p>}
    </form>
  );
}
