import {FormEvent,useEffect,useMemo,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,authFileUrl,type Subject} from '../api';
import {useAuth} from '../auth';
import PageTitle from '../components/PageTitle';
import SyllabusImport from '../components/SyllabusImport';
import MappingReadiness from '../components/MappingReadiness';
import DeleteSyllabus from '../components/DeleteSyllabus';
import {curriculumLabel,type Curriculum,type ConceptNode} from '../syllabus';

export default function SyllabusLibrary(){
  const {user}=useAuth();const editable=(user?.permissions?.subjects||[]).includes('edit');
  const [curricula,setCurricula]=useState<Curriculum[]>([]),[subjects,setSubjects]=useState<Subject[]>([]),[cid,setCid]=useState(0),[nodes,setNodes]=useState<ConceptNode[]>([]);
  const [search,setSearch]=useState(''),[showArchived,setShowArchived]=useState(false),[subjectId,setSubjectId]=useState(0),[parentId,setParentId]=useState(0),[nodeName,setNodeName]=useState(''),[description,setDescription]=useState(''),[editing,setEditing]=useState<ConceptNode|null>(null);
  const [name,setName]=useState(''),[className,setClassName]=useState(''),[version,setVersion]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const selected=curricula.find(c=>c.id===cid);
  const currentCurriculum=useRef(cid);currentCurriculum.current=cid;
  const refresh=async()=>{const [c,s]=await Promise.all([api.get<Curriculum[]>('/api/syllabus/curricula'),api.get<Subject[]>('/api/subjects')]);setCurricula(c);setSubjects(s);if(!currentCurriculum.current)setCid(c.find(v=>!v.archived)?.id||c[0]?.id||0);};
  useEffect(()=>{refresh().catch(e=>setError(e.message));},[]);
  useEffect(()=>{let cancelled=false;setNodes([]);setEditing(null);setParentId(0);setNodeName('');setDescription('');if(cid)api.get<ConceptNode[]>(`/api/syllabus/curricula/${cid}/nodes`).then(v=>{if(!cancelled)setNodes(v);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[cid]);
  const reloadNodes=()=>{const requested=cid;return api.get<ConceptNode[]>(`/api/syllabus/curricula/${requested}/nodes`).then(nodes=>{if(currentCurriculum.current===requested)setNodes(nodes);});};
  const visible=useMemo(()=>nodes.filter(n=>(showArchived||!n.effective_archived)&&(!subjectId||n.subject_id===subjectId)&&n.path.toLowerCase().includes(search.toLowerCase())),[nodes,showArchived,subjectId,search]);
  async function createSyllabus(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{const c=await api.post<Curriculum>('/api/syllabus/curricula',{name,class_name:className,version});await refresh();setCid(c.id);setName('');setVersion('');}catch(e){setError(e instanceof Error?e.message:'Could not create syllabus');}finally{setBusy(false);}}
  async function saveNode(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{
    if(editing)await api.put(`/api/syllabus/nodes/${editing.id}`,{name:nodeName,description,archived:editing.archived});
    else await api.post(`/api/syllabus/curricula/${cid}/nodes`,{subject_id:subjectId,parent_id:parentId||null,name:nodeName,description});
    setEditing(null);setNodeName('');setDescription('');await reloadNodes();
  }catch(e){setError(e instanceof Error?e.message:'Could not save concept');}finally{setBusy(false);}}
  async function archiveNode(n:ConceptNode){setBusy(true);setError('');try{await api.put(`/api/syllabus/nodes/${n.id}`,{name:n.name,description:n.description,archived:!n.archived});await reloadNodes();}catch(e){setError(e instanceof Error?e.message:'Could not update concept');}finally{setBusy(false);}}
  return <>
    <PageTitle icon="subjects" subtitle="Build Subject → Chapter → Topic → Subtopic once, then reuse it across exams.">Syllabus library</PageTitle>
    <p><Link to="/subjects">Manage subjects</Link> · <Link to="/exams">Map questions in an exam</Link></p>
    {error&&<p className="error" role="alert">{error}</p>}
    <MappingReadiness/>
    <div className="card row"><label>Syllabus version<select value={cid} disabled={busy} onChange={e=>{setCid(Number(e.target.value));setError('');}}><option value={0}>Choose a syllabus</option>{curricula.map(c=><option key={c.id} value={c.id}>{curriculumLabel(c)}</option>)}</select></label>{selected&&<span>{nodes.filter(n=>!n.effective_archived).length} active concepts</span>}</div>
    {editable&&<details className="card" open={!curricula.length}><summary>Create a syllabus version</summary><form onSubmit={createSyllabus} className="syllabus-form"><label>Syllabus name<input required maxLength={160} value={name} placeholder="e.g. School science or NEET" onChange={e=>setName(e.target.value)}/></label><label>Class / programme<input maxLength={40} value={className} onChange={e=>setClassName(e.target.value)}/></label><label>Version / academic year<input required maxLength={80} value={version} placeholder="e.g. 2026–27" onChange={e=>setVersion(e.target.value)}/></label><button disabled={busy}>Create syllabus</button></form></details>}
    {!curricula.length&&<p className="muted">No syllabus has been added yet. Existing exams and scores are unchanged.</p>}
    {selected&&<>
      <div className="card"><h3>{curriculumLabel(selected)}</h3><DeleteSyllabus id={selected.id} name={curriculumLabel(selected)} onDeleted={()=>{currentCurriculum.current=0;setCid(0);setNodes([]);void refresh();}}/><p>Archive old versions to keep historical mappings available. A different class or syllabus edition should use a new version.</p>{editable&&<button type="button" className="secondary" disabled={busy} onClick={async()=>{setError('');try{await api.put(`/api/syllabus/curricula/${cid}`,{...selected,id:undefined,archived:!selected.archived});await refresh();await reloadNodes();}catch(e){setError(e instanceof Error?e.message:'Could not update syllabus');}}}>{selected.archived?'Unarchive syllabus':'Archive syllabus'}</button>}</div>
      <div className="card row"><label>Subject<select value={subjectId} onChange={e=>{setSubjectId(Number(e.target.value));setParentId(0);setEditing(null);setNodeName('');}}><option value={0}>All subjects</option>{subjects.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label><label>Search concepts<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Chapter, topic or subtopic"/></label><label className="inline-check"><input type="checkbox" checked={showArchived} onChange={e=>setShowArchived(e.target.checked)}/>Show archived</label><a className="btn secondary" href={authFileUrl(`/api/syllabus/curricula/${cid}/export.xlsx`)}>Export library</a></div>
      {editable&&!selected.archived&&<form className="card syllabus-form" onSubmit={saveNode}><h3>{editing?'Edit concept':'Add a chapter, topic or subtopic'}</h3>
        {!editing&&<label>Add under<select value={parentId} disabled={!subjectId} onChange={e=>setParentId(Number(e.target.value))}><option value={0}>Subject → New chapter</option>{nodes.filter(n=>n.subject_id===subjectId&&!n.effective_archived&&n.level!=='subtopic').map(n=><option key={n.id} value={n.id}>{n.path} → New {n.level==='chapter'?'topic':'subtopic'}</option>)}</select></label>}
        {editing&&<p>{editing.path} · {editing.level}</p>}
        <label>Concept name<input required maxLength={160} value={nodeName} onChange={e=>setNodeName(e.target.value)}/></label><label>Description<textarea maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label>
        {!subjectId&&!editing&&<p className="muted">Choose a subject above before adding a chapter.</p>}<div className="row-actions"><button disabled={busy||!subjectId&&!editing}>{editing?'Save concept':'Add concept'}</button>{editing&&<button type="button" className="secondary" onClick={()=>{setEditing(null);setNodeName('');setDescription('');}}>Cancel edit</button>}</div>
      </form>}
      <div className="card syllabus-table"><table><thead><tr><th>Concept path</th><th>Level</th><th>Status</th>{editable&&<th>Actions</th>}</tr></thead><tbody>{visible.map(n=><tr key={n.id}><td><strong>{n.path}</strong>{n.description&&<p className="muted">{n.description}</p>}</td><td>{n.level}</td><td>{n.effective_archived?'Archived':'Active'}</td>{editable&&<td><button type="button" className="secondary" disabled={selected.archived} onClick={()=>{setEditing(n);setNodeName(n.name);setDescription(n.description);}}>Edit</button>{!selected.archived&&<button type="button" className="secondary" onClick={()=>void archiveNode(n)}>{n.archived?'Unarchive':'Archive'}</button>}</td>}</tr>)}</tbody></table>{!visible.length&&<p className="muted">No matching concepts. Add a chapter or import the syllabus.</p>}</div>
      {editable&&<SyllabusImport key={cid} disabled={selected.archived} endpoint={`/api/syllabus/curricula/${cid}/import`} template="/api/syllabus/template.xlsx" onImported={()=>{void reloadNodes();}}/>}
    </>}
  </>;
}
