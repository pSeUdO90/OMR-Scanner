import {isJeeSyllabus,jeeMainsPreset,STANDARD_JEE_MAINS} from "../jeeMainsPreset";
import {isNeetSyllabus,neetPreset,STANDARD_NEET} from "../neetPreset";
import { FormEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import { api, Exam, Layout, Student, Subject } from "../api";
import {assignmentOptions, retainedSections, sectionChoices, selectedClasses, type RegisteredClass} from '../academics';
import {
  IIT_JEE_ADV_LABEL,
  isIitJeeLayout,
  newMarkingSection,
  readMarkingSettings,
  validateIitJeeMarking,
  type MarkingScheme,
  type MarkingSection,
} from "../examMarking";
import {curriculumLabel,type Curriculum} from '../syllabus';
import ExamMarkingEditor from "./ExamMarkingEditor";
import ExamTeacherSelect from "./ExamTeacherSelect";
import SubjectMapsEditor, { SubjectMapRow } from "./SubjectMapsEditor";

export type ExamFormState = {
  teacher_ids?: number[];
  syllabus_id?: number | null;
  name: string;
  exam_date: string;
  exam_type: string;
  duration_minutes: number;
  marking_scheme: MarkingScheme;
  marking_sections: MarkingSection[];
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
    teacher_ids: exam.teacher_ids || [],
    syllabus_id: exam.syllabus_id ?? null,
    name: exam.name,
    exam_date: exam.exam_date,
    exam_type: exam.exam_type,
    duration_minutes: exam.duration_minutes,
    ...readMarkingSettings(exam),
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
  const visibleOptions = assignmentOptions(options, value);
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
                <span>{option}</span>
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
  const [curricula,setCurricula]=useState<Curriculum[]>([]),[syllabusError,setSyllabusError]=useState('');
  useEffect(()=>{let cancelled=false;api.get<Curriculum[]>('/api/syllabus/curricula').then(rows=>{if(!cancelled)setCurricula(rows);}).catch(e=>{if(!cancelled)setSyllabusError(e.message);});return()=>{cancelled=true;};},[]);
  const selectedSyllabus=curricula.find(row=>row.id===form.syllabus_id);
  const [presetError,setPresetError]=useState('');
  const [scoringPreset,setScoringPreset]=useState<'standard'|'standard_neet'|'standard_jee_mains'|null>(null);
  const neetMarks=form.correct_marks===4&&form.wrong_marks===-1&&form.unattempted_marks===0;
  const inferredPreset=selectedSyllabus&&isNeetSyllabus(selectedSyllabus.name)?'standard_neet':selectedSyllabus&&isJeeSyllabus(selectedSyllabus.name)?'standard_jee_mains':'standard';
  const scoringChoice=form.marking_scheme==='iit_jee_adv'?'iit_jee_adv':neetMarks?(scoringPreset??inferredPreset):'standard';
  function selectSyllabus(id:number|null){
    setPresetError('');const syllabus=curricula.find(row=>row.id===id);
    if(syllabus&&isNeetSyllabus(syllabus.name)){try{const {subject_maps,...settings}=neetPreset(layouts,subjects);setScoringPreset('standard_neet');setForm({...form,syllabus_id:id,...settings});setMaps(subject_maps);return;}catch(error){setPresetError(error instanceof Error?error.message:'Could not apply Standard NEET');}}
    if(syllabus&&isJeeSyllabus(syllabus.name)){try{const {subject_maps,...settings}=jeeMainsPreset(layouts,subjects);setScoringPreset('standard_jee_mains');setForm({...form,syllabus_id:id,...settings});setMaps(subject_maps);return;}catch(error){setPresetError(error instanceof Error?error.message:'Could not apply Standard JEE Mains');}}
    setForm({...form,syllabus_id:id});
  }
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
  const iitJee = form.marking_scheme === "iit_jee_adv";
  const markingError = iitJee ? validateIitJeeMarking(selectedLayout, form.marking_sections) : null;
  const initialMarkingSections = (layout?: Layout) => layout && isIitJeeLayout(layout) && layout.total_questions > 0
    ? [newMarkingSection("single", 1, layout.total_questions)]
    : [];
  const batches = useMemo(
    () => [...new Set(students.map((s) => s.session).filter(Boolean))].sort(),
    [students]
  );
  const classes=registered.map(row=>row.name);
  const sections=sectionChoices(registered,form.class_names);
  const editTestId = form.test_id_override !== null;
  return (
    <form className="card exam-form" onSubmit={(event) => {
      if (locked || markingError || !form.syllabus_id || syllabusError) event.preventDefault();
      else onSubmit(event);
    }}>
      {locked && <p className="error">This exam has been evaluated. Core exam settings are locked, but syllabus mapping and teacher tagging stay available from Evaluation and Syllabus mapping.</p>}
      {registryError&&<p className="error">{registryError}</p>}
      <div className="form-section">
        <h3>Exam Details</h3>
        <div className={`exam-details-row ${templateMode?'template-details-row':''}`}>
          <label className="exam-field-md"><span>Syllabus <span aria-hidden="true">*</span></span>
            <select required disabled={locked||Boolean(syllabusError)} value={form.syllabus_id??''} onChange={e=>selectSyllabus(Number(e.target.value)||null)}>
              <option value="">Choose syllabus</option>
              {curricula.filter(row=>!row.archived||row.id===form.syllabus_id).map(row=><option key={row.id} value={row.id} disabled={row.archived}>{curriculumLabel(row)}</option>)}
            </select>
          </label>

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
      {syllabusError&&<p className="error" role="alert">Could not load syllabuses: {syllabusError}</p>}
      {!syllabusError&&!curricula.some(row=>!row.archived)&&!selectedSyllabus&&<p className="muted">Create or import a syllabus in <a href="/syllabus">Master → Syllabus library</a> before creating an exam.</p>}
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
        <div className="exam-scoring-inline">
        <label>Scoring
          <select aria-label="Scoring method" disabled={locked} value={scoringChoice} onChange={(e) => {
            if(e.target.value==='standard_neet'||e.target.value==='standard_jee_mains'){setScoringPreset(e.target.value);setForm({...form,marking_scheme:'standard',marking_sections:[],correct_marks:4,wrong_marks:-1,unattempted_marks:0});return;}
            setScoringPreset(e.target.value==='standard'?'standard':null);
            const marking_scheme = e.target.value as MarkingScheme;
            const marking_sections = marking_scheme === "iit_jee_adv" && !form.marking_sections.length
              ? initialMarkingSections(selectedLayout)
              : form.marking_sections;
            setForm({ ...form, marking_scheme, marking_sections });
          }}>
            <option value="standard">Standard</option>
            <option value="standard_neet">{STANDARD_NEET}</option>
            <option value="standard_jee_mains">{STANDARD_JEE_MAINS}</option>
            <option value="iit_jee_adv">{IIT_JEE_ADV_LABEL}</option>
          </select>
        </label>
        {iitJee ? <p className="muted">Use an ABCD layout and configure the question ranges below.</p> : <div className="row exam-marking-row">
          <label>Correct<input disabled={locked} type="number" step="0.5" value={form.correct_marks} onChange={(e) => setForm({ ...form, correct_marks: Number(e.target.value) })} /></label>
          <label>Wrong<input disabled={locked} type="number" step="0.5" value={form.wrong_marks} onChange={(e) => setForm({ ...form, wrong_marks: Number(e.target.value) })} /></label>
          <label>Left<input aria-label="Left / Unattempted" disabled={locked} type="number" step="0.5" value={form.unattempted_marks} onChange={(e) => setForm({ ...form, unattempted_marks: Number(e.target.value) })} /></label>
        </div>}
        </div>
      </div>
      </div>
      {!templateMode&&<details className="exam-extra-details"><summary>Additional details</summary><label className="exam-field-sm">Test No<input disabled={locked} value={form.test_no} onChange={(e) => setForm({ ...form, test_no: e.target.value })} /></label></details>}
      <div className="form-section">
        <h3>OMR Layout</h3>
        <div className="layout-picks">
          {layouts.map((l) => (
            <button
              key={l.id}
              type="button"
              disabled={locked || (iitJee && !isIitJeeLayout(l))}
              aria-pressed={form.layout_id === l.id}
              className={`exam-layout-choice ${form.layout_id === l.id ? "selected" : "ghost"}`}
              onClick={() => {
                const marking_sections = iitJee && !form.marking_sections.length
                  ? initialMarkingSections(l)
                  : form.marking_sections;
                setForm({ ...form, layout_id: l.id, marking_sections });
                applyLayout(l);
              }}
            >
              {form.layout_id === l.id && <span className="selected-layout-badge">✓ Selected</span>}{l.name} ({l.total_questions} Q{iitJee && !isIitJeeLayout(l) ? "; not ABCD" : ""})
            </button>
          ))}
        </div>
        {layouts.length === 0 && <p className="muted">Finalize An OMR Sheet In A4 OMR Studio, Then Return Here To Assign It.</p>}
        {selectedLayout && <p className="exam-selected-layout" role="status"><strong>Selected OMR layout: {selectedLayout.name} · {selectedLayout.total_questions} questions</strong></p>}
        {selectedLayout && <p className="muted exam-layout-note">{selectedLayout.description}</p>}
        <SubjectMapsEditor maps={maps} setMaps={setMaps} subjects={subjects} locked={locked} teacherCell={templateMode?undefined:(subjectId)=><ExamTeacherSelect compact value={form.teacher_ids||[]} subjects={[subjectId]} disabled={locked} onChange={teacher_ids=>setForm({...form,teacher_ids})}/>} />
      </div>
      {iitJee && <ExamMarkingEditor sections={form.marking_sections} layout={selectedLayout} locked={locked}
        error={markingError} onChange={(marking_sections) => setForm({ ...form, marking_sections })} />}
      {!locked && <p className="exam-form-actions"><button type="submit" disabled={Boolean(markingError)||!form.syllabus_id||Boolean(syllabusError)}>{submitLabel}</button></p>}
      {presetError&&<p className="error" role="alert">{presetError}</p>}
      {err && <p className="error">{err}</p>}
    </form>
  );
}
