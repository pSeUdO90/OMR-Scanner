import {FormEvent,useEffect,useState} from 'react';
import {api} from '../api';
import {useAuth} from '../auth';
import {useConfirm} from '../components/ConfirmProvider';
import PageTitle from '../components/PageTitle';
import type {RegisteredClass} from '../academics';
import {Icon,iconPaths} from '../components/Icons';

export default function Classes(){
  const {user}=useAuth(),confirm=useConfirm();
  const editable=(user?.permissions?.students||[]).includes('edit'),deletable=(user?.permissions?.students||[]).includes('delete');
  const [rows,setRows]=useState<RegisteredClass[]>([]),[name,setName]=useState(''),[classId,setClassId]=useState(0),[section,setSection]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const load=()=>api.get<RegisteredClass[]>('/api/classes').then(setRows);
  useEffect(()=>{load().catch(e=>setError(e.message));},[]);
  async function submit(event:FormEvent,kind:'class'|'section'){
    event.preventDefault();setBusy(true);setError('');
    try{if(kind==='class'){const created=await api.post<RegisteredClass>('/api/classes',{name});setName('');setClassId(created.id);}
      else{await api.post(`/api/classes/${classId}/sections`,{name:section});setSection('');}await load();}
    catch(e){setError(e instanceof Error?e.message:'Could not save');}finally{setBusy(false);}
  }
  async function remove(path:string,label:string){
    if(!await confirm({title:'Delete '+label,message:'Delete this unused '+label+'? Classes and sections used in student, exam or template records are protected.'}))return;
    setBusy(true);setError('');try{await api.del(path);await load();}catch(e){setError(e instanceof Error?e.message:'Could not delete');}finally{setBusy(false);}
  }
  return <><PageTitle icon="students" subtitle="Create the classes and their sections here before assigning students or exams. Existing records have been registered automatically.">Classes &amp; Sections</PageTitle>
    {error&&<p className="error" role="alert">{error}</p>}
    {editable&&<div className="syllabus-mapping-grid"><form className="card" onSubmit={e=>void submit(e,'class')}><h3>Create class</h3><label>Class name<input value={name} maxLength={40} required placeholder="e.g. 11, 12 or DROPPER-NEET" onChange={e=>setName(e.target.value)}/></label><button disabled={busy}>Create class</button></form>
      <form className="card" onSubmit={e=>void submit(e,'section')}><h3>Create section</h3><label>Class<select value={classId} required onChange={e=>setClassId(Number(e.target.value))}><option value={0}>Choose class</option>{rows.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label><label>Section name<input value={section} maxLength={20} required placeholder="e.g. A" onChange={e=>setSection(e.target.value)}/></label><button disabled={busy||!classId}>Create section</button></form></div>}
    <div className="collection-heading"><h3>Registered classes <span className="collection-count">{rows.length} classes</span></h3></div><div className="record-grid">{rows.map(row=><article className={`record-card class-record tone-${['coral','mint','blue','yellow'][row.id%4]}`} key={row.id}><span className="record-icon"><Icon path={iconPaths.classes} size={23}/></span><h3>Class {row.name}</h3><p className="record-kind">{row.sections.length} registered {row.sections.length===1?'section':'sections'}</p><div className="class-section-chips">{row.sections.map(item=><span className="concept-chip" key={item.id}>{item.name}{deletable&&<button type="button" aria-label={`Delete section ${item.name} from class ${row.name}`} disabled={busy} onClick={()=>void remove(`/api/classes/${row.id}/sections/${item.id}`,'section')}>×</button>}</span>)}{!row.sections.length&&<span className="muted">No sections yet</span>}</div>{deletable&&<div className="record-card-actions"><button type="button" className="secondary" disabled={busy} onClick={()=>void remove(`/api/classes/${row.id}`,'class')}>Delete unused class</button></div>}</article>)}</div>{!rows.length&&<p className="card empty-state">Create your first class above.</p>}

  </>;
}
