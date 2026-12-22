import { FormEvent, useEffect, useRef, useState } from "react";
import { Link,useNavigate,useSearchParams } from "react-router-dom";
import {applyTemplate,type ExamTemplate} from '../examTemplates';
import { api, Exam, Layout, Student, Subject } from "../api";
import { DeleteButton, EditLink } from "../components/ActionButtons";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "../components/BulkSelect";
import { useConfirm } from "../components/ConfirmProvider";
import ExamForm, { ExamFormState } from "../components/ExamForm";
import PageTitle from "../components/PageTitle";
import StatusBadge from "../components/StatusBadge";
import ExamCard from "../components/ExamCard";
import RecordViewToggle, {type RecordView} from "../components/RecordView";
import { localDateISO } from "../dates";
import { selectedClasses } from "../academics";
import { markingPayload } from "../examMarking";

export default function Exams({createOnly=false}:{createOnly?:boolean}) {
  const [view,setView]=useState<RecordView>('cards');
  const [templateOpen,setTemplateOpen]=useState(false);
  const navigate=useNavigate(),[params]=useSearchParams();
  const requestedTemplate=Number(params.get('template'))||0;
  const [templates,setTemplates]=useState<ExamTemplate[]>([]),[templateId,setTemplateId]=useState(0);
  const [exams, setExams] = useState<Exam[]>([]);
  const [layouts, setLayouts] = useState<Layout[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [maps, setMaps] = useState<{ subject_id?: number; subject?: string; start_q: number; end_q: number }[]>([]);
  const [err, setErr] = useState("");
  const [pageBusy,setPageBusy]=useState(false),[hasMore,setHasMore]=useState(false),[total,setTotal]=useState(0);
  const pageGeneration=useRef(0);
  async function loadExamPage(reset=false){const generation=++pageGeneration.current;setPageBusy(true);setErr('');try{const result=await api.get<{items:Exam[];total:number;has_more:boolean}>(`/api/workspace-preview/exams?limit=12&offset=${reset?0:exams.length}`);if(generation!==pageGeneration.current)return;setExams(current=>reset?result.items:[...current,...result.items.filter(row=>!current.some(item=>item.id===row.id))]);setTotal(result.total);setHasMore(result.has_more);}catch(error){if(generation===pageGeneration.current)setErr(error instanceof Error?error.message:'Could not load exams');}finally{if(generation===pageGeneration.current)setPageBusy(false);}}
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const confirm = useConfirm();
  const [form, setForm] = useState<ExamFormState>({
    name: "",
    exam_date: localDateISO(),
    exam_type: "Unit Test",
    duration_minutes: 180,
    marking_scheme: "standard",
    marking_sections: [],
    correct_marks: 4,
    wrong_marks: -1,
    unattempted_marks: 0,
    layout_id: 0,
    test_id: "",
    test_id_override: null,
    test_no: "",
    class_names: [],
    section: "",
    batch: "",
  });

  useEffect(() => {
    if(!createOnly){void loadExamPage(true);return ()=>{pageGeneration.current++;};}
    Promise.all([
      api.get<Exam[]>("/api/exams"),
      api.get<Layout[]>("/api/layouts"),
      api.get<Subject[]>("/api/subjects"),
      api.get<Student[]>("/api/students"),
      api.get<{ test_id: string }>("/api/exams/next-test-id"),
      api.get<ExamTemplate[]>('/api/exam-templates'),
    ]).then(([examRows, layoutRows, subjectRows, studentRows, nextId,templateRows]) => {
      const usable = layoutRows.filter((item) => item.is_finalized || item.is_builtin);
      setExams(examRows);
      setLayouts(usable);
      setSubjects(subjectRows);
      setStudents(studentRows);
      setTemplates(templateRows);
      const layout = usable[0];
      setForm((f) => ({ ...f, test_id: nextId.test_id, layout_id: f.layout_id || layout?.id || 0 }));
      if (layout) {
        const byName = Object.fromEntries(subjectRows.map((s) => [s.name, s.id]));
        setMaps(
          (layout.preview?.default_maps || []).map((m) => ({
            subject_id: byName[m.subject] || subjectRows[0]?.id || 0,
            subject: m.subject,
            start_q: m.start_q,
            end_q: m.end_q,
          }))
        );
      }
      const chosen=templateRows.find(row=>row.id===requestedTemplate);
      if(chosen){setTemplateId(chosen.id);setForm(current=>applyTemplate({...current,test_id:nextId.test_id},chosen));setMaps(chosen.config.subject_maps);}
    }).catch(e=>setErr(e instanceof Error?e.message:'Could not load exams'));
  }, [requestedTemplate,createOnly]);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const created=await api.post<Exam>("/api/exams", { ...form, ...markingPayload(form), subject_maps: maps, answer_key: {} });
      if(createOnly){navigate(`/exams/${created.id}`);return;}
      const nextId = await api.get<{ test_id: string }>("/api/exams/next-test-id");
      setForm((f) => ({ ...f, name: "", test_id: nextId.test_id, test_id_override: null }));
      await loadExamPage(true);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not create exam");
    }
  };

  return (
    <>
      <PageTitle icon="exams" actions={createOnly?<div className="exam-template-menu"><button type="button" className="secondary" aria-expanded={templateOpen} aria-controls="exam-template-picker" onClick={()=>setTemplateOpen(!templateOpen)}>Use template</button>{templateOpen&&<div id="exam-template-picker" className="exam-template-popover"><label>Exam template<select value={templateId} onChange={e=>{const next=Number(e.target.value);setTemplateId(next);const chosen=templates.find(row=>row.id===next);if(chosen){setForm(current=>applyTemplate(current,chosen));setMaps(chosen.config.subject_maps);setTemplateOpen(false);}}}><option value={0}>Set up manually</option>{templates.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label><Link to="/exams/templates">Manage templates</Link></div>}</div>:undefined} subtitle="Choose registered classes and sections. Reuse a template to save setup time. Test IDs are automatic unless you choose to edit them.">
        {createOnly?'Create exam':'Exams'}
      </PageTitle>
      {!createOnly&&<p className="row-actions"><Link className="btn" to="/exams/create">Create exam</Link><Link className="btn secondary" to="/exams/templates">Exam templates</Link></p>}
      {createOnly&&<>
      <ExamForm
        form={form}
        setForm={setForm}
        maps={maps}
        setMaps={setMaps}
        layouts={layouts}
        subjects={subjects}
        students={students}
        submitLabel="Create exam"
        onSubmit={onSubmit}
        err={err}
      />
      </>}
      {!createOnly&&<div className="card">
        <div className="collection-heading"><h3>All exams <span className="collection-count">{pageBusy&&!exams.length?'Loading…':`${total} assessments`}</span></h3><RecordViewToggle view={view} onChange={setView}/></div>
        <BulkBar
          count={selected.size}
          onDelete={async () => {
            const ok = await confirm({
              title: "Delete exams",
              message: `Delete ${selected.size} exam(s)? This cannot be undone.`,
            });
            if (!ok) return;
            try {
              for (const id of selected) await api.del(`/api/exams/${id}`);
              setSelected(new Set());
              await loadExamPage(true);
            } catch (error) {
              setErr(error instanceof Error ? error.message : "Could not delete exam");
            }
          }}
        />
{view==='cards'?<><label className="collection-select-all"><input type="checkbox" checked={exams.length>0&&exams.every(exam=>selected.has(exam.id))} onChange={event=>setSelected(setAll(exams.map(exam=>exam.id),event.target.checked))}/>{hasMore?'Select loaded exams':'Select all exams'}</label><div className="record-grid">{exams.map(exam=><ExamCard key={exam.id} exam={exam} selected={selected.has(exam.id)} onSelect={on=>setSelected(toggleId(selected,exam.id,on))} actions={<>
                  <EditLink to={`/exams/${exam.id}?tab=edit`}>Edit</EditLink>
                  <Link className="btn secondary" to={`/exams/${exam.id}?tab=evaluation`}>Evaluate</Link>
                  <DeleteButton
                    onClick={async () => {
                      const ok = await confirm({ title: "Delete exam", message: `Delete exam “${exam.name}”? This cannot be undone.` });
                      if (!ok) return;
                      try {
                        await api.del(`/api/exams/${exam.id}`);
                        await loadExamPage(true);
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not delete exam");
                      }
                    }}
                  >
                    Delete
                  </DeleteButton>
</>}/>)}</div></>:<div className="table-scroll">        <table>
          <thead>
            <tr>
              <SelectAllCell
                checked={exams.length > 0 && exams.every((e) => selected.has(e.id))}
                indeterminate={exams.some((e) => selected.has(e.id))}
                onChange={(on) => setSelected(setAll(exams.map((e) => e.id), on))}
              />
              <th>Exam Name</th><th>Date</th><th>Class</th><th>Section</th><th>Batch</th><th>Type</th><th>Test ID</th><th>Layout</th><th>Status</th><th></th>
            </tr>
          </thead>
          <tbody>
            {exams.map((exam) => (
              <tr key={exam.id}>
                <SelectCell checked={selected.has(exam.id)} onChange={(on) => setSelected(toggleId(selected, exam.id, on))} label={`Select ${exam.name}`} />
                <td><Link to={`/exams/${exam.id}`}>{exam.name}</Link></td>
                <td>{exam.exam_date}</td>
                <td>{selectedClasses(exam).join(", ") || "All classes"}</td>
                <td>{exam.section || "—"}</td>
                <td>{exam.batch || "—"}</td>
                <td>{exam.exam_type}</td>
                <td>{exam.test_id || "—"}</td>
                <td>{exam.layout_name}</td>
                <td><StatusBadge status={exam.status}/></td>
                <td className="row-actions">
                  <EditLink to={`/exams/${exam.id}?tab=edit`}>Edit</EditLink>
                  <Link className="btn secondary" to={`/exams/${exam.id}?tab=evaluation`}>Evaluate</Link>
                  <DeleteButton
                    onClick={async () => {
                      const ok = await confirm({ title: "Delete exam", message: `Delete exam “${exam.name}”? This cannot be undone.` });
                      if (!ok) return;
                      try {
                        await api.del(`/api/exams/${exam.id}`);
                        await loadExamPage(true);
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not delete exam");
                      }
                    }}
                  >
                    Delete
                  </DeleteButton>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>}
      {err&&<p className="error" role="alert">{err} <button className="secondary" onClick={()=>void loadExamPage(exams.length===0)}>Retry</button></p>}
      {pageBusy&&<p role="status">Loading assessments…</p>}
      {hasMore&&<button className="secondary" disabled={pageBusy} onClick={()=>void loadExamPage()}>{pageBusy?'Loading…':'Load more exams'}</button>}
      {hasMore&&<p className="muted">Showing {exams.length} of {pageBusy&&!exams.length?'Loading…':`${total} assessments`}. Selection applies to loaded exams.</p>}
      {!pageBusy&&!err&&exams.length===0&&<p className="muted">No exams yet. Create an exam to get started.</p>}
      </div>}
    </>
  );
}
