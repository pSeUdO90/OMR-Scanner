import { FormEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import { api, Exam, Layout, Student, Subject } from "../api";
import {retainedSections, sectionChoices, selectedClasses, type RegisteredClass} from '../academics';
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
  test_id_override: string | null;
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
    test_id_override: null,
    test_no: exam.test_no || "",
    class_names: selectedClasses(exam),
    section: exam.section || "",
    batch: exam.batch || "",
  };
}

function selectedList(value: string) {
  return value.split(",").map((part) => part.trim()).filter(Boolean);
}

function AssignmentChecklist({
  group,
  options,
  value,
  disabled,
  onChange,
}: {
  group: "Classes" | "Sections";
  options: string[];
  value: string[];
  disabled: boolean;
  onChange: (next: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const label = value.length ? value.join(", ") : `All ${group.toLowerCase()}`;
  const visibleOptions = [...new Set([...options, ...value])];
  return (
    <div className="exam-field-md exam-assignment-field">
      <label htmlFor={id}>{group}</label>
      <div className="check-dropdown" ref={root} onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }} onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          toggle.current?.focus();
          event.stopPropagation();
        }
      }}>
        <button id={id} ref={toggle} type="button" className="check-dropdown-toggle" disabled={disabled}
          aria-label={`${group}: ${label}`} aria-expanded={open && !disabled}
          onClick={() => setOpen((v) => !v)}>
          <span title={label}>{label}</span>
          <span aria-hidden="true">▾</span>
        </button>
        {open && !disabled && (
          <div className="check-dropdown-menu" role="group" aria-label={group}>
            {visibleOptions.length === 0 && <p className="muted">No {group.toLowerCase()} available.</p>}
            {visibleOptions.map((option) => (
              <label key={option}>
                <input
                  type="checkbox"
                  checked={value.includes(option)}
                  onChange={() => {
                    const next = value.includes(option)
                      ? value.filter((item) => item !== option)
                      : [...value, option];
                    onChange(next);
                  }}
                />
                {option}
              </label>
            ))}
          </div>
        )}
      </div>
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
  const sections=sectionChoices(registered,form.class_names);
  const editTestId = form.test_id_override !== null;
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
        <div className="row exam-assignment-row">
          {!templateMode && <>
            <div className="exam-field-sm exam-assignment-field">
              <label>Test ID
                <input value={form.test_id_override ?? form.test_id} disabled={locked || !editTestId}
                  inputMode="numeric" pattern="[0-9]{1,40}" maxLength={40} required={editTestId}
                  title="Enter digits only, including any leading zeroes." placeholder="—"
                  onChange={(event) => setForm({ ...form, test_id_override: event.target.value })} />
              </label>
              <label className="exam-test-id-toggle">
                <input type="checkbox" checked={editTestId} disabled={locked}
                  onChange={(event) => setForm({ ...form, test_id_override: event.target.checked ? form.test_id : null })} />
                Edit Test ID
              </label>
            </div>
            <label className="exam-field-sm">Test No<input disabled={locked} value={form.test_no} onChange={(e) => setForm({ ...form, test_no: e.target.value })} /></label>
          </>}
          <label className="exam-field-md">Batch
            <select disabled={locked} value={form.batch} onChange={(e) => setForm({ ...form, batch: e.target.value })}>
              <option value="">All Batches</option>
              {batches.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
          <AssignmentChecklist group="Classes" options={classes} value={form.class_names}
            disabled={locked || Boolean(registryError)} onChange={(class_names) =>
              setForm({ ...form, class_names, section: retainedSections(form.section, sectionChoices(registered, class_names)) })}
          />
          <AssignmentChecklist group="Sections" options={sections} value={selectedList(form.section)}
            disabled={locked || Boolean(registryError)} onChange={(value) => setForm({ ...form, section: value.join(", ") })}
          />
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
