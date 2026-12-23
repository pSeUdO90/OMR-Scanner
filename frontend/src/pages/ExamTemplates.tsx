import {FormEvent,useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,type Exam,type Layout,type Student,type Subject} from '../api';
import {classAssignmentLabel} from '../academics';
import {useAuth} from '../auth';
import {localDateISO} from '../dates';
import {IIT_JEE_ADV_LABEL} from '../examMarking';
import {applyTemplate,templateConfig,type ExamTemplate} from '../examTemplates';
import ExamForm,{examToForm,type ExamFormState} from '../components/ExamForm';
import type {SubjectMapRow} from '../components/SubjectMapsEditor';
import PageTitle from '../components/PageTitle';
import {useConfirm} from '../components/ConfirmProvider';
import {Icon,iconPaths} from '../components/Icons';

const blank=():ExamFormState=>({name:'',exam_date:localDateISO(),exam_type:'NEET Mock',duration_minutes:180,marking_scheme:'standard',marking_sections:[],correct_marks:4,wrong_marks:-1,unattempted_marks:0,layout_id:0,test_id:'',test_id_override:null,test_no:'',class_names:[],section:'',batch:''});
export default function ExamTemplates(){
  const {user}=useAuth(),confirm=useConfirm(),editable=(user?.permissions?.exams||[]).includes('edit'),deletable=(user?.permissions?.exams||[]).includes('delete');
  const [rows,setRows]=useState<ExamTemplate[]>([]),[exams,setExams]=useState<Exam[]>([]),[layouts,setLayouts]=useState<Layout[]>([]),[subjects,setSubjects]=useState<Subject[]>([]),[students,setStudents]=useState<Student[]>([]);
  const [loading,setLoading]=useState(true),[referencesReady,setReferencesReady]=useState(false);
  const [form,setForm]=useState(blank),[maps,setMaps]=useState<SubjectMapRow[]>([]),[id,setId]=useState(0),[description,setDescription]=useState(''),[source,setSource]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false),[studentsLoaded,setStudentsLoaded]=useState(false);
  const reload=()=>api.get<ExamTemplate[]>('/api/exam-templates').then(setRows);
  useEffect(()=>{let active=true;
    void api.get<ExamTemplate[]>('/api/exam-templates').then(rows=>{if(active)setRows(rows);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    if(editable)Promise.all([api.get<Exam[]>('/api/exams'),api.get<Layout[]>('/api/layouts'),api.get<Subject[]>('/api/subjects')]).then(([e,l,s])=>{
      if(!active)return;setExams(e);setLayouts(l.filter(row=>row.is_builtin||row.is_finalized));setSubjects(s);setForm(current=>({...current,layout_id:l.find(row=>row.is_builtin||row.is_finalized)?.id||0}));setReferencesReady(true);
    }).catch(e=>{if(active)setError(e.message);});
    return()=>{active=false;};
  },[editable]);
  async function loadStudents(){
    if(studentsLoaded)return;
    try{setStudents(await api.get<Student[]>('/api/students'));setStudentsLoaded(true);}catch(e){setError(e instanceof Error?e.message:'Could not load students');}
  }
  async function save(event:FormEvent){event.preventDefault();if(busy)return;setBusy(true);setError('');try{
    const payload={name:form.name,description,config:templateConfig(form,maps)};
    if(id)await api.put(`/api/exam-templates/${id}`,payload);else await api.post('/api/exam-templates',payload);
    await reload();setId(0);setForm(current=>({...blank(),layout_id:current.layout_id}));setMaps([]);setDescription('');setSource(0);
  }catch(e){setError(e instanceof Error?e.message:'Could not save template');}finally{setBusy(false);}}
  return <><PageTitle icon="exams" subtitle="Reuse layouts, marking, subject question ranges and class/section assignments. Each new exam gets its own date and Test ID; answers and results are never copied.">Exam templates</PageTitle>
    {error&&<p className="error" role="alert">{error}</p>}
    {loading&&<p role="status">Loading saved templates…</p>}
    {editable&&!referencesReady&&<p role="status">Loading template editor choices…</p>}
    {editable&&<><div className="card"><h3>{id?'Edit template':'Create template'}</h3><label>Start from an existing exam (optional)<select value={source} onChange={e=>{
      const next=Number(e.target.value);setSource(next);setId(0);setDescription('');const exam=exams.find(row=>row.id===next);if(exam){setForm({...examToForm(exam),name:exam.name+' template'});setMaps(exam.subject_maps);}else{setForm({...blank(),layout_id:layouts[0]?.id||0});setMaps([]);}
    }}><option value={0}>Start with a blank template</option>{exams.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label><label>Description<textarea maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label></div>
      <fieldset disabled={busy||!referencesReady} className="template-form" onFocus={()=>void loadStudents()}><ExamForm form={form} setForm={setForm} maps={maps} setMaps={setMaps} layouts={layouts} subjects={subjects} students={students} submitLabel={id?'Save template changes':'Create template'} onSubmit={event=>void save(event)} err="" templateMode/></fieldset>
      {id>0&&<button type="button" className="secondary" onClick={()=>{setId(0);setForm(blank());setMaps([]);setDescription('');setSource(0);}}>Cancel edit</button>}
    </>}
    <div className="collection-heading"><h3>Saved templates <span className="collection-count">{rows.length} templates</span></h3></div><div className="record-grid">{rows.map(row=><article className={`record-card tone-${['coral','mint','blue','yellow'][row.id%4]}`} key={row.id}><span className="record-icon"><Icon path={iconPaths.exams} size={23}/></span><h3>{row.name}</h3><p className="record-kind">{row.config.exam_type} · {row.config.duration_minutes} minutes</p><p className="muted">{row.description||'Reusable exam configuration'}</p><div className="record-meta"><span>{classAssignmentLabel(row.config)} · {row.config.section||'All sections'}</span>
      <span>Marking: {row.config.marking_scheme==='iit_jee_adv'
        ? `${IIT_JEE_ADV_LABEL} · Marking ranges: ${row.config.marking_sections?.length??0}`
        : `${row.config.correct_marks} / ${row.config.wrong_marks} / ${row.config.unattempted_marks}`}</span>
    </div><div className="record-card-actions">{editable&&<><Link className="btn" to={`/exams/create?template=${row.id}`}>Create exam from template</Link><button className="secondary" type="button" onClick={()=>{setId(row.id);setForm({...applyTemplate(blank(),row),name:row.name});setMaps(row.config.subject_maps);setDescription(row.description);setSource(0);}}>Edit template</button></>}{deletable&&<button type="button" className="secondary" onClick={async()=>{if(!await confirm({title:'Delete exam template',message:'Delete this template? Exams already created from it are kept.'}))return;try{await api.del(`/api/exam-templates/${row.id}`);await reload();}catch(e){setError(e instanceof Error?e.message:'Could not delete template');}}}>Delete template</button>}</div></article>)}</div>{!loading&&!rows.length&&<p className="card empty-state">No exam templates yet.</p>}

  </>;
}
