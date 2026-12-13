import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Exam, Layout, Student, Subject } from "../api";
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
  class_names: string[];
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
    class_names: exam.class_names || selectedList(exam.class_name || ""),
    section: exam.section || "",
    batch: exam.batch || "",
  };
}

function selectedList(value: string) {
  return value.split(",").map((part) => part.trim()).filter(Boolean);
}

function Checklist({
  options,
  selected,
  allLabel,
  emptyNote,
  disabled,
  onChange,
}: {
  options: string[];
  selected: string[];
  allLabel: string;
  emptyNote: string;
  disabled: boolean;
  onChange: (next: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const label = selected.length ? selected.join(", ") : allLabel;
  return (
    <div className="check-dropdown" ref={root}>
      <button type="button" className="check-dropdown-toggle" disabled={disabled} onClick={() => setOpen((v) => !v)}>
        <span>{label}</span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="check-dropdown-menu">
          {options.length === 0 && <p className="muted">{emptyNote}</p>}
          {options.map((option) => (
            <label key={option}>
              <input
                type="checkbox"
                checked={selected.includes(option)}
                onChange={() =>
                  onChange(
                    selected.includes(option)
                      ? selected.filter((item) => item !== option)
                      : [...selected, option]
                  )
                }
              />
              {option}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

function sectionsFor(students: Student[], batch: string, classNames: string[]) {
  const matching = students.filter((s) => {
    if (batch && s.session !== batch) return false;
    if (classNames.length && !classNames.includes(s.class_name)) return false;
    return Boolean(s.section);
  });
  return [...new Set(matching.map((s) => s.section))].sort();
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
}) {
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
  const classes = useMemo(
    () => [...new Set(students.filter((s) => !form.batch || s.session === form.batch).map((s) => s.class_name).filter(Boolean))].sort(),
    [students, form.batch]
  );
  const sections = useMemo(
    () => sectionsFor(students, form.batch, form.class_names),
    [students, form.batch, form.class_names]
  );
  return (
    <form className="card exam-form" onSubmit={onSubmit}>
      {locked && <p className="error">This exam has been evaluated. Only the answer key can still be changed.</p>}
      <div className="form-section">
        <h3>Exam Details</h3>
        <div className="row">
          <label>Exam Name<input disabled={locked} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
          <label className="exam-field-sm">Date<input disabled={locked} type="date" value={form.exam_date} onChange={(e) => setForm({ ...form, exam_date: e.target.value })} /></label>
          <label className="exam-field-md">Type Of Exam
            <select disabled={locked} value={form.exam_type} onChange={(e) => setForm({ ...form, exam_type: e.target.value })}>
              {["Unit Test", "Term", "Annual", "NEET Mock", "JEE Mock", "Custom"].map((t) => <option key={t}>{t}</option>)}
            </select>
          </label>
          <label className="exam-field-sm">Duration (Minutes)<input disabled={locked} type="number" value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: Number(e.target.value) })} /></label>
        </div>
      </div>
      <div className="exam-split-row">
      <div className="form-section">
        <h3>Assignment</h3>
        <div className="row">
          <label className="exam-field-sm">Test ID<input value={form.test_id || "0001"} disabled readOnly /></label>
          <label className="exam-field-sm">Test No<input disabled={locked} value={form.test_no} onChange={(e) => setForm({ ...form, test_no: e.target.value })} /></label>
          <label className="exam-field-md">Batch
            <select disabled={locked} value={form.batch} onChange={(e) => setForm({ ...form, batch: e.target.value, class_names: [], section: "" })}>
              <option value="">All Batches</option>
              {batches.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <label className="exam-field-md">Class
            <Checklist
              options={classes}
              selected={form.class_names}
              allLabel="All Classes"
              emptyNote="No classes in student data."
              disabled={locked}
              onChange={(class_names) => {
                const stillOffered = sectionsFor(students, form.batch, class_names);
                setForm({
                  ...form,
                  class_names,
                  section: selectedList(form.section).filter((item) => stillOffered.includes(item)).join(", "),
                });
              }}
            />
          </label>
          <label className="exam-field-md">Section
            <Checklist
              options={sections}
              selected={selectedList(form.section)}
              allLabel="All sections"
              emptyNote="No sections in student data."
              disabled={locked}
              onChange={(next) => setForm({ ...form, section: next.join(", ") })}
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
