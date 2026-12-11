import {useEffect,useMemo,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,type Exam} from '../api';
import {useAuth} from '../auth';
import {useConfirm} from './ConfirmProvider';
import ConceptPicker from './ConceptPicker';
import SyllabusImport from './SyllabusImport';
import {curriculumLabel,emptyMapping,type Curriculum,type ConceptNode,type MappingDoc,type MappingEntry} from '../syllabus';

export default function QuestionConceptMapping({exam}:{exam:Exam}){
  const {user}=useAuth(),confirm=useConfirm();const editable=(user?.permissions?.exams||[]).includes('edit');
  const [doc,setDoc]=useState<MappingDoc|null>(null),[curricula,setCurricula]=useState<Curriculum[]>([]),[cid,setCid]=useState(0),[nodes,setNodes]=useState<ConceptNode[]>([]),[exams,setExams]=useState<Exam[]>([]);
  const [selected,setSelected]=useState<Set<number>>(new Set()),[start,setStart]=useState(1),[end,setEnd]=useState(1),[entry,setEntry]=useState<MappingEntry>(emptyMapping(1)),[multiple,setMultiple]=useState(false),[source,setSource]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false),[search,setSearch]=useState('');
  const [history,setHistory]=useState<{revision:number;created_at:string;user_id:number}[]>([]);
  const [coverageFilter,setCoverageFilter]=useState('all'),[subjectFilter,setSubjectFilter]=useState(0);
  const [editorSession,setEditorSession]=useState(0);
  const reload=async()=>{const result=await api.get<MappingDoc>(`/api/exams/${exam.id}/question-mapping`);setDoc(result);if(result.curriculum_id)setCid(result.curriculum_id);};
  useEffect(()=>{let cancelled=false;Promise.all([api.get<MappingDoc>(`/api/exams/${exam.id}/question-mapping`),api.get<Curriculum[]>('/api/syllabus/curricula'),api.get<Exam[]>('/api/exams')]).then(([m,c,e])=>{if(cancelled)return;setDoc(m);setCurricula(c);setCid(m.curriculum_id||c.find(v=>!v.archived)?.id||0);setExams(e);setSelected(new Set());}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[exam.id]);
  useEffect(()=>{let cancelled=false;setNodes([]);setEntry(emptyMapping(1));if(cid)api.get<ConceptNode[]>(`/api/syllabus/curricula/${cid}/nodes`).then(n=>{if(!cancelled)setNodes(n);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[cid]);
  const mapped=useMemo(()=>new Map(doc?.questions.map(q=>[q.question_no,q])||[]),[doc]);
  const nodeById=useMemo(()=>new Map(nodes.map(n=>[n.id,n])),[nodes]);
  const preferredSubjectId=useMemo(()=>{
    const subjects=doc?.subjects.filter(subject=>[...selected].some(q=>q>=subject.start_q&&q<=subject.end_q))||[];
    return subjects.length===1?subjects[0].subject_id:!selected.size?subjectFilter:0;
  },[doc,selected,subjectFilter]);
  const questions=useMemo(()=>Array.from({length:doc?.total_questions||0},(_,i)=>i+1).filter(q=>{
    const row=mapped.get(q),subject=doc?.subjects.find(s=>s.subject_id===subjectFilter);
    return (!subject||q>=subject.start_q&&q<=subject.end_q)&&
      (coverageFilter==='all'||coverageFilter==='unmapped'&&!row?.concept_ids.length&&!doc?.grace_questions.includes(q)||coverageFilter==='linked'&&(row?.concept_ids.length||0)>1||coverageFilter==='grace'&&doc?.grace_questions.includes(q))&&
      (!search||`${q} ${row?.concept_ids.map(id=>nodeById.get(id)?.path||'').join(' ')||'unmapped'}`.toLowerCase().includes(search.toLowerCase()));
  }),[doc,mapped,nodeById,search,coverageFilter,subjectFilter]);
  function choose(ids:number[]){setEntry(current=>({...current,concept_ids:ids,primary_concept_id:ids.length===1?ids[0]:current.concept_ids.length>1&&current.primary_concept_id&&ids.includes(current.primary_concept_id)?current.primary_concept_id:null}));}
  function resetEditor(){setSelected(new Set());setEntry(emptyMapping(1));setMultiple(false);setEditorSession(value=>value+1);}
  async function save(clear=false){
    if(!doc||!cid||!selected.size)return;
    if(clear&&!await confirm({title:'Clear concept tags',confirmLabel:'Clear tags',message:`Clear mapping metadata for ${selected.size} selected question(s)? Scores and answers stay unchanged. Mapping history is retained.`}))return;
    setBusy(true);setError('');
    try{const data=await api.put<MappingDoc>(`/api/exams/${exam.id}/question-mapping`,{curriculum_id:cid,expected_revision:doc.revision,questions:[...selected].sort((a,b)=>a-b).map(q=>clear?emptyMapping(q):{...entry,question_no:q})});setDoc(data);setHistory([]);}
    catch(e){setError(e instanceof Error?e.message:'Could not save mapping');}finally{setBusy(false);}
  }
  async function copy(){if(!doc||!source)return;setBusy(true);setError('');try{const result=await api.post<MappingDoc>(`/api/exams/${exam.id}/question-mapping/copy`,{source_exam_id:source,expected_revision:doc.revision});setDoc(result);setCid(result.curriculum_id||0);setHistory([]);resetEditor();}catch(e){setError(e instanceof Error?e.message:'Could not copy mapping');}finally{setBusy(false);}}
  if(!doc)return <p>Loading syllabus mapping…</p>;
  return <>
    <div className="card"><h3>Syllabus and question concepts</h3><p>Tag each question once, or select multiple linked concepts for an analytical question. These tags do not alter the answer key, marking or saved results.</p><Link to="/syllabus">Open syllabus library</Link>
      <p><strong>{doc.mapped}/{doc.total_questions}</strong> questions tagged · <strong>{doc.linked}</strong> multi-concept questions · Revision {doc.revision}</p>
      <progress aria-label="Learning-question mapping coverage" value={doc.mapped_eligible} max={Math.max(1,doc.eligible_questions)}/><p>{doc.mapped_eligible}/{doc.eligible_questions} learning questions mapped; {doc.grace_questions.length} grace/cancelled questions excluded.</p>
      <div className="row-actions">{doc.subjects.map(s=><button key={s.subject_id} type="button" className="secondary" onClick={()=>{setSubjectFilter(s.subject_id);setCoverageFilter('unmapped');}}>{s.name}: {s.mapped}/{s.eligible} mapped</button>)}</div>
      <label>Syllabus version<select value={cid} disabled={!editable||busy||doc.mapped>0} onChange={e=>{setCid(Number(e.target.value));setError('');}}><option value={0}>Choose a syllabus</option>{curricula.filter(c=>!c.archived||c.id===doc.curriculum_id).map(c=><option key={c.id} value={c.id}>{curriculumLabel(c)}</option>)}</select></label>
      {doc.mapped>0&&<p className="muted">The syllabus version is fixed while concept tags exist. Clear the tags before selecting a different version.</p>}
      {!curricula.length&&<p className="muted">Create a syllabus in the library first. Existing exam results continue to work without concept tags.</p>}
      {cid>0&&!nodes.length&&<p className="profile-callout">Step 1: add chapters/topics in the syllabus library or import its spreadsheet. Step 2: select question numbers below. Step 3: apply direct or linked concepts and review coverage.</p>}
    </div>
    {error&&<p className="error" role="alert">{error} <button type="button" className="secondary" onClick={()=>{setError('');void reload();}}>Reload mapping</button></p>}
    {editable&&<div className="card row"><label>Copy mapped questions from<select value={source} onChange={e=>setSource(Number(e.target.value))}><option value={0}>Choose another exam</option>{exams.filter(e=>e.id!==exam.id).map(e=><option key={e.id} value={e.id}>{e.name} · {e.exam_date}</option>)}</select></label><button type="button" disabled={!source||busy} onClick={()=>void copy()}>Copy mapped questions</button><small>Matching question numbers are updated; other questions are kept. Review the result.</small></div>}
    <div className="syllabus-mapping-grid">
      <div className="card syllabus-table question-mapping-list"><h3>Questions</h3><label>Find question or concept<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        <div className="row"><label>Mapping status<select value={coverageFilter} onChange={e=>setCoverageFilter(e.target.value)}><option value="all">All questions</option><option value="unmapped">Untagged learning questions</option><option value="linked">Linked-concept questions</option><option value="grace">Grace / cancelled</option></select></label><label>Exam subject<select value={subjectFilter} onChange={e=>setSubjectFilter(Number(e.target.value))}><option value={0}>All subjects</option>{doc.subjects.map(s=><option key={s.subject_id} value={s.subject_id}>{s.name}</option>)}</select></label></div>
        {editable&&<><div className="row"><label>From question<input type="number" min={1} max={doc.total_questions} value={start} onChange={e=>setStart(Number(e.target.value))}/></label><label>To question<input type="number" min={1} max={doc.total_questions} value={end} onChange={e=>setEnd(Number(e.target.value))}/></label><button type="button" disabled={!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start||end>doc.total_questions} onClick={()=>setSelected(new Set(Array.from({length:end-start+1},(_,i)=>start+i)))}>Select range</button></div>
        <div className="row-actions"><button type="button" className="secondary" onClick={()=>setSelected(new Set(questions))}>Select visible</button><button type="button" className="secondary" onClick={()=>setSelected(new Set(questions.filter(q=>!mapped.get(q)?.concept_ids.length)))}>Select untagged</button><button type="button" className="secondary" onClick={()=>setSelected(new Set())}>Clear selection</button><a className="btn secondary" href="#mapping-editor">Go to tag editor ({selected.size})</a></div></>}
        <table><thead><tr>{editable&&<th>Select</th>}<th>Q</th><th>Concepts</th><th>Type / difficulty</th>{editable&&<th>Edit</th>}</tr></thead><tbody>{questions.map(q=>{const row=mapped.get(q);return <tr key={q}>{editable&&<td><input type="checkbox" aria-label={`Select question ${q}`} checked={selected.has(q)} onChange={e=>setSelected(current=>{const next=new Set(current);if(e.target.checked)next.add(q);else next.delete(q);return next;})}/></td>}<td>{q}</td><td>{row?.concept_ids.length?row.concept_ids.map(id=><div key={id}>{nodeById.get(id)?.path||`Concept #${id}`}{row.primary_concept_id===id?' · primary':''}{nodeById.get(id)?.effective_archived?' (archived)':''}</div>):<span className="muted">Untagged</span>}</td><td>{row&&<>{row.concept_ids.length>1?<span className="concept-badge">Linked</span>:null} {row.skill!=='unspecified'?row.skill:''} {row.difficulty!=='unspecified'?row.difficulty:''}{row.note&&<p>{row.note}</p>}</>}</td>{editable&&<td><button type="button" className="secondary" onClick={()=>{setEditorSession(value=>value+1);setSelected(new Set([q]));setEntry(row?{...row,concept_ids:[...row.concept_ids]}:emptyMapping(q));setMultiple((row?.concept_ids.length||0)>1);}}>Edit Q{q}</button></td>}</tr>;})}</tbody></table>
      </div>
      {editable&&<div className="card mapping-editor" id="mapping-editor"><h3>Tag selected questions</h3><p>{selected.size} selected. Changes apply only to these question numbers.</p>
        <label className="inline-check"><input type="checkbox" checked={multiple} onChange={e=>{setMultiple(e.target.checked);if(!e.target.checked)choose(entry.concept_ids.slice(0,1));}}/>Multi-concept / linked question</label>
        <ConceptPicker key={`${cid}:${entry.question_no}:${multiple}:${editorSession}`} nodes={nodes} value={entry.concept_ids} onChange={choose} multiple={multiple} disabled={busy||!cid} preferredSubjectId={preferredSubjectId}/>
        {multiple&&<label>Primary concept (optional)<select value={entry.primary_concept_id||0} onChange={e=>setEntry({...entry,primary_concept_id:Number(e.target.value)||null})}><option value={0}>Linked question — no single primary</option>{entry.concept_ids.map(id=><option key={id} value={id}>{nodeById.get(id)?.path||id}</option>)}</select></label>}
        {multiple&&<p className="muted">Choose separate concept branches, including other subjects if needed. Linked evidence is shared: a wrong answer does not prove which linked concept caused it.</p>}
        <label>Difficulty<select value={entry.difficulty} onChange={e=>setEntry({...entry,difficulty:e.target.value as MappingEntry['difficulty']})}>{['unspecified','easy','medium','hard'].map(v=><option key={v}>{v}</option>)}</select></label>
        <label>Question skill<select value={entry.skill} onChange={e=>setEntry({...entry,skill:e.target.value as MappingEntry['skill']})}>{['unspecified','recall','application','analytical'].map(v=><option key={v}>{v}</option>)}</select></label>
        <label>Mapping note<textarea maxLength={1000} value={entry.note} onChange={e=>setEntry({...entry,note:e.target.value})}/></label>
        <div className="row-actions"><button type="button" disabled={busy||!cid||!selected.size||!entry.concept_ids.length||multiple&&entry.concept_ids.length<2} onClick={()=>void save()}>Apply to selected questions</button><button type="button" className="secondary" disabled={busy||!cid||!selected.size} onClick={()=>void save(true)}>Clear selected tags</button></div>
      </div>}
    </div>
    {editable&&cid>0&&<SyllabusImport key={`${exam.id}-${cid}-${doc.revision}`} endpoint={`/api/exams/${exam.id}/question-mapping/import?curriculum_id=${cid}&expected_revision=${doc.revision}`} template={`/api/exams/${exam.id}/question-mapping/template.xlsx?curriculum_id=${cid}`} onImported={()=>{void reload();setHistory([]);resetEditor();}}/>}
    <details className="card"><summary>Mapping history</summary><button type="button" className="secondary" onClick={async()=>{try{setHistory(await api.get(`/api/exams/${exam.id}/question-mapping/history`));}catch(e){setError(e instanceof Error?e.message:'Could not load history');}}}>Load history</button>{history.map(h=><p key={h.revision}>Revision {h.revision} · {new Date(h.created_at).toLocaleString()} {editable&&h.revision!==doc.revision&&<button type="button" className="secondary" disabled={busy} onClick={async()=>{if(!await confirm({title:'Restore mapping',confirmLabel:'Restore mapping',message:`Restore mapping revision ${h.revision}? Scores and answers are unchanged. This creates a new mapping revision.`}))return;setBusy(true);try{const result=await api.post<MappingDoc>(`/api/exams/${exam.id}/question-mapping/restore/${h.revision}`,{expected_revision:doc.revision});setDoc(result);setCid(result.curriculum_id||0);setHistory([]);resetEditor();}catch(e){setError(e instanceof Error?e.message:'Could not restore mapping');}finally{setBusy(false);}}}>Restore revision {h.revision}</button>}</p>)}</details>
  </>;
}
