import SyllabusTree, {type ConceptEdit} from "../components/SyllabusTree";
import {syllabusSubjectComparator,withConceptContext} from "../syllabusFilters";
import RenameSyllabus from "../components/RenameSyllabus";
import {FormEvent,useEffect,useMemo,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,authFileUrl,type Subject} from '../api';
import {useAuth} from '../auth';
import PageTitle from '../components/PageTitle';
import SyllabusImport from '../components/SyllabusImport';

import DeleteSyllabus from '../components/DeleteSyllabus';
import {curriculumLabel,type Curriculum,type ConceptNode} from '../syllabus';

export default function SyllabusLibrary(){
  const {user}=useAuth();const editable=(user?.permissions?.subjects||[]).includes('edit');
  const [curricula,setCurricula]=useState<Curriculum[]>([]),[subjects,setSubjects]=useState<Subject[]>([]),[cid,setCid]=useState(0),[nodes,setNodes]=useState<ConceptNode[]>([]);
  const [search,setSearch]=useState(''),[showArchived,setShowArchived]=useState(false),[filterSubjectId,setFilterSubjectId]=useState(0);
  const [conceptSubjectId,setConceptSubjectId]=useState(0),[parentId,setParentId]=useState(0),[nodeName,setNodeName]=useState(''),[description,setDescription]=useState('');
  const [name,setName]=useState(''),[className,setClassName]=useState(''),[version,setVersion]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [filterClass,setFilterClass]=useState(''),[filterUnit,setFilterUnit]=useState(''),[filterBranch,setFilterBranch]=useState('');
  const selected=curricula.find(c=>c.id===cid);
  const syllabusName=selected?.name;
  const sortedSubjects=useMemo(()=>{
    const compare=syllabusSubjectComparator(syllabusName);
    return [...subjects].sort((a,b)=>compare(a.name,b.name));
  },[subjects,syllabusName]);
  const contextualNodes=useMemo(()=>withConceptContext(nodes),[nodes]);
  const filterNodes=useMemo(()=>contextualNodes.filter(n=>(showArchived||!n.effective_archived)&&(!filterSubjectId||n.subject_id===filterSubjectId)),[contextualNodes,showArchived,filterSubjectId]);
  const choices=(field:'class_name'|'branch'|'unit')=>[...new Set([
    {class_name:filterClass,branch:filterBranch,unit:filterUnit}[field],
    ...filterNodes.filter(n=>(field==='class_name'||!filterClass||n.class_name===filterClass)
      &&(field!=='unit'||!filterBranch||n.branch===filterBranch)).map(n=>n[field]),
  ].filter((v):v is string=>Boolean(v)))].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true}));
  const currentCurriculum=useRef(cid);currentCurriculum.current=cid;
  const refresh=async()=>{const [c,s]=await Promise.all([api.get<Curriculum[]>('/api/syllabus/curricula'),api.get<Subject[]>('/api/subjects')]);setCurricula(c);setSubjects(s);if(!currentCurriculum.current)setCid(c.find(v=>!v.archived)?.id||c[0]?.id||0);};
  useEffect(()=>{refresh().catch(e=>setError(e.message));},[]);
  useEffect(()=>{let cancelled=false;setNodes([]);setParentId(0);setNodeName('');setDescription('');setFilterClass('');setFilterUnit('');setFilterBranch('');if(cid)api.get<ConceptNode[]>(`/api/syllabus/curricula/${cid}/nodes`).then(v=>{if(!cancelled)setNodes(v);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[cid]);
  const reloadNodes=()=>{const requested=cid;return api.get<ConceptNode[]>(`/api/syllabus/curricula/${requested}/nodes`).then(nodes=>{if(currentCurriculum.current===requested)setNodes(nodes);});};
  const visible=useMemo(()=>filterNodes.filter(n=>(!filterClass||n.class_name===filterClass)&&(!filterUnit||n.unit===filterUnit)&&(!filterBranch||n.branch===filterBranch)&&n.path.toLowerCase().includes(search.toLowerCase())),[filterNodes,filterClass,filterUnit,filterBranch,search]);
  async function createSyllabus(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{const c=await api.post<Curriculum>('/api/syllabus/curricula',{name,class_name:className,version});await refresh();setCid(c.id);setName('');setVersion('');}catch(e){setError(e instanceof Error?e.message:'Could not create syllabus');}finally{setBusy(false);}}
  async function saveNode(e:FormEvent){e.preventDefault();if(busy||!conceptSubjectId)return;setBusy(true);setError('');try{
    await api.post(`/api/syllabus/curricula/${cid}/nodes`,{subject_id:conceptSubjectId,parent_id:parentId||null,name:nodeName,description});
    setNodeName('');setDescription('');await reloadNodes();
  }catch(e){setError(e instanceof Error?e.message:'Could not add concept');}finally{setBusy(false);}}
  async function editNode(n:ConceptNode,changes:ConceptEdit){
    setBusy(true);setError('');
    try{
      await api.put(`/api/syllabus/nodes/${n.id}`,{...changes,archived:n.archived});
      await reloadNodes().catch(()=>setError('Saved, but the syllabus list could not be refreshed. Reload the page to see the changes.'));
    }finally{setBusy(false);}
  }
  async function archiveNode(n:ConceptNode){setBusy(true);setError('');try{await api.put(`/api/syllabus/nodes/${n.id}`,{name:n.name,description:n.description,archived:!n.archived});await reloadNodes();}catch(e){setError(e instanceof Error?e.message:'Could not update concept');}finally{setBusy(false);}}
  return <div className="syllabus-library-workspace">
    <PageTitle icon="subjects" subtitle="Build Subject → Chapter → Topic → Subtopic once, then reuse it across exams.">Syllabus library</PageTitle>
    {error&&<p className="error" role="alert">{error}</p>}
    <section className="card syllabus-library-toolbar" aria-label="Syllabus selection and actions"><div className="syllabus-library-context"><label>Syllabus<select value={cid} disabled={busy} onChange={e=>{setCid(Number(e.target.value));setError('');}}><option value={0}>Choose a syllabus</option>{curricula.map(c=><option key={c.id} value={c.id}>{curriculumLabel(c)}</option>)}</select></label>{selected&&<span className="syllabus-count">{nodes.filter(n=>!n.effective_archived).length.toLocaleString()} concepts</span>}{selected?.archived&&<span className="syllabus-archived">Archived</span>}</div><div className="syllabus-toolbar-actions">{selected&&editable&&<RenameSyllabus key={selected.id} syllabus={selected} onRenamed={refresh}/>}<Link className="btn secondary" to="/syllabus-mapping">Syllabus mapping</Link>{selected&&<details className="syllabus-manage-menu"><summary>Manage syllabus</summary><div className="syllabus-manage-content">{editable&&<button type="button" className="secondary" disabled={busy} onClick={async()=>{setError('');try{await api.put(`/api/syllabus/curricula/${cid}`,{...selected,id:undefined,archived:!selected.archived});await refresh();await reloadNodes();}catch(e){setError(e instanceof Error?e.message:'Could not update syllabus');}}}>{selected.archived?'Unarchive syllabus':'Archive syllabus'}</button>}<DeleteSyllabus id={selected.id} name={curriculumLabel(selected)} onDeleted={()=>{currentCurriculum.current=0;setCid(0);setNodes([]);void refresh();}}/></div></details>}</div></section>
    <div className="syllabus-library-tools">
    <SyllabusImport key={`library-${cid}`} disabled={!editable||!selected||selected.archived} endpoint={`/api/syllabus/curricula/${cid}/import`} template="/api/syllabus/template.xlsx" onImported={()=>{void reloadNodes();}} help="Use the Combined worksheet with Subject, Class, Branch, Unit (or NMC Unit), Chapter, Topic and Sub-Topic. Choose or create a syllabus below first."/>
    {editable&&<details className="card" open={!curricula.length}><summary>Create a syllabus version</summary><form onSubmit={createSyllabus} className="syllabus-form"><label>Syllabus name<input required maxLength={160} value={name} placeholder="e.g. School science or NEET" onChange={e=>setName(e.target.value)}/></label><label>Class / programme<input maxLength={40} value={className} onChange={e=>setClassName(e.target.value)}/></label><label>Version / academic year<input required maxLength={80} value={version} placeholder="e.g. 2026–27" onChange={e=>setVersion(e.target.value)}/></label><button disabled={busy}>Create syllabus</button></form></details>}
    </div>
    {!curricula.length&&<p className="muted">No syllabus has been added yet. Existing exams and scores are unchanged.</p>}
    {selected&&<>
      {editable&&!selected.archived&&<details className="card syllabus-concept-editor"><summary>Add chapter, topic or subtopic</summary><form className="syllabus-form" onSubmit={saveNode}>
        <div className="syllabus-concept-fields">
          <label>Subject<select required disabled={busy} value={conceptSubjectId||''} onChange={e=>{setConceptSubjectId(Number(e.target.value));setParentId(0);}}><option value="">Choose a subject</option>{sortedSubjects.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
          <label>Add under<select value={parentId} disabled={busy||!conceptSubjectId} onChange={e=>setParentId(Number(e.target.value))}><option value={0}>Subject → New chapter</option>{nodes.filter(n=>n.subject_id===conceptSubjectId&&!n.effective_archived&&n.level!=='subtopic').map(n=><option key={n.id} value={n.id}>{n.path} → New {n.level==='chapter'?'topic':'subtopic'}</option>)}</select></label>
          <label>Concept name<input required maxLength={160} value={nodeName} onChange={e=>setNodeName(e.target.value)}/></label>
        </div>
        <label>Description<textarea rows={2} maxLength={2000} value={description} onChange={e=>setDescription(e.target.value)}/></label>
        <div className="row-actions"><button disabled={busy||!conceptSubjectId}>Add concept</button></div>
      </form></details>}
      <section className="card syllabus-filter-panel" aria-labelledby="syllabus-filters-heading">
        <div className="syllabus-filter-heading">
          <h2 id="syllabus-filters-heading">Filters</h2>
          <span>{visible.length.toLocaleString()} concepts shown</span>
        </div>
        <div className="syllabus-filter-bar">
          <div className="syllabus-filter-fields">
            <label>Subject
              <select value={filterSubjectId} onChange={e=>{setFilterSubjectId(Number(e.target.value));setFilterClass('');setFilterBranch('');setFilterUnit('');}}>
                <option value={0}>All subjects</option>
                {sortedSubjects.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </label>
            <label>Class
              <select value={filterClass} onChange={e=>{setFilterClass(e.target.value);setFilterBranch('');setFilterUnit('');}}>
                <option value="">All classes</option>
                {choices('class_name').map(v=><option key={v}>{v}</option>)}
              </select>
            </label>
            <label>Branch
              <select value={filterBranch} onChange={e=>{setFilterBranch(e.target.value);setFilterUnit('');}}>
                <option value="">All branches</option>
                {choices('branch').map(v=><option key={v}>{v}</option>)}
              </select>
            </label>
            <label>Unit
              <select value={filterUnit} onChange={e=>setFilterUnit(e.target.value)}>
                <option value="">All units</option>
                {choices('unit').map(v=><option key={v}>{v}</option>)}
              </select>
            </label>
          </div>
          <div className="syllabus-filter-actions">
            <label className="syllabus-filter-search">Search concepts
              <input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Chapter, topic or subtopic"/>
            </label>
            <label className="inline-check">
              <input type="checkbox" checked={showArchived} onChange={e=>setShowArchived(e.target.checked)}/>Show archived
            </label>
            <a className="btn secondary" href={authFileUrl(`/api/syllabus/curricula/${cid}/export.xlsx`)}>Export library</a>
            <button type="button" className="secondary syllabus-filter-clear" onClick={()=>{setFilterClass('');setFilterBranch('');setFilterUnit('');setSearch('');setFilterSubjectId(0);setShowArchived(false);}}>Clear filters</button>
          </div>
        </div>
      </section>
      <SyllabusTree key={cid} nodes={contextualNodes} visible={visible} syllabusName={syllabusName} editable={editable} archived={selected.archived} busy={busy} search={search} onEdit={editNode} onArchive={n=>void archiveNode(n)}/>
    </>}
  </div>;
}
