import {useEffect,useMemo,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,type Exam} from '../api';
import {useAuth} from '../auth';
import {mappingEquals,withConcepts} from '../conceptSelection';
import {useConfirm} from './ConfirmProvider';
import ConceptPicker from './ConceptPicker';
import QuestionMappingGrid, {MappingMetadata,type MappingDraft} from './QuestionMappingGrid';
import SyllabusImport from './SyllabusImport';
import OnlineTagReview from './OnlineTagReview';
import ExamTaggingStatus from './ExamTaggingStatus';
import {TaskProgress} from './TaskProgress';
import {curriculumLabel,emptyMapping,type Curriculum,type ConceptNode,type MappingDoc,type MappingEntry} from '../syllabus';

const maxQuestionsPerSave=300;

export default function QuestionConceptMapping({exam}:{exam:Exam}){
  const {user}=useAuth(),confirm=useConfirm();const editable=(user?.permissions?.exams||[]).includes('edit');
  const [doc,setDoc]=useState<MappingDoc|null>(null),[curricula,setCurricula]=useState<Curriculum[]>([]),[cid,setCid]=useState(0),[nodes,setNodes]=useState<ConceptNode[]>([]),[exams,setExams]=useState<Exam[]>([]);
  const [selected,setSelected]=useState<Set<number>>(new Set()),[start,setStart]=useState(1),[end,setEnd]=useState(1),[entry,setEntry]=useState<MappingEntry>(emptyMapping(1)),[multiple,setMultiple]=useState(false),[source,setSource]=useState(0),[error,setError]=useState(''),[search,setSearch]=useState('');
  const [history,setHistory]=useState<{revision:number;created_at:string;user_id:number;source?:string}[]>([]);
  const [coverageFilter,setCoverageFilter]=useState('all'),[subjectFilter,setSubjectFilter]=useState(0);
  const [editorSession,setEditorSession]=useState(0);
  const [drafts,setDrafts]=useState(new Map<number,MappingDraft>()),[gridSession,setGridSession]=useState(0);
  const [batchOpen,setBatchOpen]=useState(false),[notice,setNotice]=useState('');
  const [loadedCid,setLoadedCid]=useState(0);
  const [chapterId,setChapterId]=useState(0);
  const [task,setTask]=useState('');
  const [loadingChapters,setLoadingChapters]=useState(false);
  const busy=Boolean(task);
  const idle=!(busy||drafts.size);
  const reload=async()=>{
    setTask('Reloading mapping…');setError('');setNotice('');
    try {
      const result=await api.get<MappingDoc>(`/api/exams/${exam.id}/question-mapping`);
      setDoc(result);if(result.curriculum_id)setCid(result.curriculum_id);
      setDrafts(new Map());setGridSession(value=>value+1);resetEditor();setHistory([]);
    }catch(e){setError(e instanceof Error?e.message:'Could not reload mapping');}
    finally{setTask('');}
  };
  useEffect(()=>{let cancelled=false;Promise.all([api.get<MappingDoc>(`/api/exams/${exam.id}/question-mapping`),api.get<Curriculum[]>('/api/syllabus/curricula'),api.get<Exam[]>('/api/exams')]).then(([m,c,e])=>{if(cancelled)return;setDoc(m);setCurricula(c);setCid(m.curriculum_id||c.find(v=>!v.archived)?.id||0);setExams(e);setSelected(new Set());}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[exam.id]);
  useEffect(()=>{
    let cancelled=false;
    setNodes([]);setLoadedCid(0);setEntry(emptyMapping(1));setChapterId(0);setLoadingChapters(Boolean(cid));
    if(cid)api.get<ConceptNode[]>(`/api/syllabus/curricula/${cid}/nodes`)
      .then(n=>{if(!cancelled){setNodes(n);setLoadedCid(cid);}})
      .catch(e=>{if(!cancelled)setError(e.message);})
      .finally(()=>{if(!cancelled)setLoadingChapters(false);});
    return()=>{cancelled=true;};
  },[cid,gridSession]);
  const mapped=useMemo(()=>new Map(doc?.questions.map(q=>[q.question_no,q])||[]),[doc]);
  const nodeById=useMemo(()=>new Map(nodes.map(n=>[n.id,n])),[nodes]);
  const chapters=useMemo(()=>nodes.filter(node=>node.level==='chapter'&&!node.effective_archived),[nodes]);
  const chapter=chapters.find(node=>node.id===chapterId);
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
  function choose(ids:number[]){setEntry(current=>withConcepts(current,ids));}
  function resetEditor(){setSelected(new Set());setEntry(emptyMapping(1));setMultiple(false);setEditorSession(value=>value+1);}
  function editRow(next:MappingEntry,incomplete=false){
    setNotice('');
    setDrafts(current=>{
      const updated=new Map(current),saved=mapped.get(next.question_no)??emptyMapping(next.question_no);
      if(mappingEquals(next,saved))updated.delete(next.question_no);
      else if(current.has(next.question_no)||current.size<maxQuestionsPerSave)updated.set(next.question_no,{entry:next,incomplete});
      return updated;
    });
  }
  function undoRow(question:number){setDrafts(current=>{const updated=new Map(current);updated.delete(question);return updated;});}
  function selectQuestion(question:number,checked:boolean){
    setSelected(current=>{const next=new Set(current);if(checked)next.add(question);else next.delete(question);return next;});
  }
  async function saveEntries(entries:MappingEntry[]){
    if(!doc||!cid||!entries.length||entries.length>maxQuestionsPerSave||busy)return;
    setTask('Saving question mapping…');setError('');setNotice('');
    try {
      const data=await api.put<MappingDoc>(`/api/exams/${exam.id}/question-mapping`,{
        curriculum_id:cid,expected_revision:doc.revision,questions:[...entries].sort((a,b)=>a.question_no-b.question_no),
      });
      setDoc(data);setHistory([]);setDrafts(new Map());
      setNotice(entries.length===1?`Saved question ${entries[0].question_no}.`:`Saved ${entries.length} questions.`);
    }
    catch(e){setError(e instanceof Error?e.message:'Could not save mapping');}finally{setTask('');}
  }
  async function saveBatch(clear=false){
    if(!idle||!cid||!selected.size||selected.size>maxQuestionsPerSave)return;
    if(clear&&!await confirm({title:'Clear concept tags',confirmLabel:'Clear tags',message:`Clear mapping metadata for ${selected.size} selected question(s)? Scores and answers stay unchanged. Mapping history is retained.`}))return;
    await saveEntries([...selected].map(question_no=>clear?emptyMapping(question_no):{...entry,question_no}));
  }
  async function assignChapter() {
    if(!doc||!editable||!idle||!chapter||loadedCid!==cid||!doc.total_questions)return;
    const approved=await confirm({
      title:'Assign one chapter to all questions?',
      confirmLabel:'Assign to all questions',
      message:`Assign all ${doc.total_questions} questions to “${chapter.path}”? This replaces existing concept tags for the entire exam, including questions hidden by filters.`,
    });
    if(!approved)return;
    setTask('Assigning chapter to all questions…');setError('');setNotice('');
    try {
      const result=await api.post<MappingDoc>(`/api/exams/${exam.id}/question-mapping/whole-chapter`,{
        curriculum_id:cid,expected_revision:doc.revision,chapter_id:chapter.id,
      });
      setDoc(result);setHistory([]);resetEditor();setGridSession(value=>value+1);
      setNotice(`Assigned all ${result.total_questions} questions to “${chapter.name}”.`);
    }catch(e){setError(e instanceof Error?e.message:'Could not assign the chapter');}
    finally{setTask('');}
  }
  async function copy(){if(!doc||!source||!idle)return;setTask('Copying question mapping…');setError('');setNotice('');try{const result=await api.post<MappingDoc>(`/api/exams/${exam.id}/question-mapping/copy`,{source_exam_id:source,expected_revision:doc.revision});setDoc(result);setCid(result.curriculum_id||0);setHistory([]);resetEditor();setGridSession(value=>value+1);}catch(e){setError(e instanceof Error?e.message:'Could not copy mapping');}finally{setTask('');}}
  async function loadHistory(){
    if(busy)return;
    setTask('Loading mapping history…');setError('');
    try{setHistory(await api.get(`/api/exams/${exam.id}/question-mapping/history`));}
    catch(e){setError(e instanceof Error?e.message:'Could not load history');}
    finally{setTask('');}
  }
  async function restore(revision:number){
    if(!doc||!idle||!await confirm({
      title:'Restore mapping',confirmLabel:'Restore mapping',
      message:`Restore mapping revision ${revision}? This creates a new mapping revision and preserves scores and answers.`,
    }))return;
    setTask('Restoring mapping revision…');setError('');setNotice('');
    try{
      const result=await api.post<MappingDoc>(`/api/exams/${exam.id}/question-mapping/restore/${revision}`,{expected_revision:doc.revision});
      setDoc(result);setCid(result.curriculum_id||0);setHistory([]);resetEditor();setGridSession(value=>value+1);
    }catch(e){setError(e instanceof Error?e.message:'Could not restore mapping');}
    finally{setTask('');}
  }
  if(!doc)return error?<p className="error" role="alert">{error}</p>:<TaskProgress label="Loading syllabus mapping…"/>;
  const incomplete=[...drafts.values()].some(draft=>draft.incomplete);
  return <>
    {user?.role==='admin'&&<OnlineTagReview doc={doc} nodes={nodes} idle={idle} reload={reload}/>}
    <div className="card question-mapping-card">
      <div className="question-mapping-title">
        <div>
          <h3>Tag exam questions</h3>
          <p className="muted">{doc.mapped}/{doc.total_questions} tagged · {doc.mapped_eligible}/{doc.eligible_questions} learning questions mapped{doc.linked>0&&` · ${doc.linked} multi-concept`}</p>
          <p className="muted">Tagging stays available after evaluation and publishing. Open More on a question to enable multi-concept tagging.</p>
        </div>
        <Link to="/syllabus">Syllabus library</Link>
      </div>
      <ExamTaggingStatus examId={exam.id} />
      <div className="question-mapping-filters">
        <label>Syllabus version<select value={cid} disabled={!editable||!idle||doc.mapped>0} onChange={e=>{setCid(Number(e.target.value));setError('');}}>
          <option value={0}>Choose a syllabus</option>{curricula.filter(c=>!c.archived||c.id===doc.curriculum_id).map(c=><option key={c.id} value={c.id}>{curriculumLabel(c)}</option>)}
        </select></label>
        <label>Find question or concept<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        <label>Mapping status<select value={coverageFilter} onChange={e=>setCoverageFilter(e.target.value)}><option value="all">All questions</option><option value="unmapped">Untagged learning questions</option><option value="linked">Multi-concept questions</option><option value="grace">Grace / cancelled</option></select></label>
        <label>Exam subject<select value={subjectFilter} onChange={e=>setSubjectFilter(Number(e.target.value))}><option value={0}>All subjects</option>{doc.subjects.map(s=><option key={s.subject_id} value={s.subject_id}>{s.name}</option>)}</select></label>
      </div>
      {!curricula.length&&<p className="muted">Add a syllabus in the library before tagging questions.</p>}
      {cid>0&&loadedCid===cid&&!nodes.some(node=>!node.effective_archived)&&<p className="muted">No active chapters or topics are available in this syllabus.</p>}
      {task?<TaskProgress label={task}/>:loadingChapters&&<TaskProgress label="Loading syllabus chapters…"/>}
      {error&&<div className="row-actions" role="alert"><span className="error">{error}</span><button type="button" className="secondary" disabled={busy} onClick={async()=>{
        if(drafts.size&&!await confirm({title:'Reload exam mapping',message:'Reloading discards your unsaved question edits.',confirmLabel:'Discard edits and reload'}))return;
        await reload();
      }}>Reload mapping</button></div>}
      {editable&&<div className="question-mapping-save">
        <span className="muted" role="status">{drafts.size?`${drafts.size} unsaved ${drafts.size===1?'question':'questions'}`:notice||'Changes do not affect the answer key or scores.'}
          {drafts.size>=maxQuestionsPerSave&&' · Save these edits before editing more questions.'}
          {incomplete&&' · Finish choosing a chapter or undo that edit.'}</span>
        <div className="row-actions">
          {!!drafts.size&&<button type="button" className="secondary" disabled={busy} onClick={()=>{setDrafts(new Map());setGridSession(value=>value+1);setError('');}}>Discard edits</button>}
          <button type="button" disabled={busy||!cid||!drafts.size||incomplete} onClick={()=>void saveEntries([...drafts.values()].map(draft=>draft.entry))}>
            {busy?'Saving…':'Save changes'}
          </button>
        </div>
      </div>}
      {editable&&<details className="question-mapping-batch">
        <summary>Assign all questions to one chapter</summary>
        <fieldset disabled={!idle||!cid||loadedCid!==cid||!doc.total_questions}>
          <label>Chapter<select value={chapterId} onChange={e=>setChapterId(Number(e.target.value))}>
            <option value={0}>{chapters.length?'Choose a chapter':'No active chapters'}</option>
            {chapters.map(node=><option key={node.id} value={node.id}>{node.path}</option>)}
          </select></label>
          <p className="muted">Replaces the concept tags for all {doc.total_questions} questions. Existing difficulty, skill and notes are preserved.</p>
          <button type="button" disabled={!chapter} onClick={()=>void assignChapter()}>Assign to all questions</button>
        </fieldset>
      </details>}
      {editable&&<details className="question-mapping-batch" onToggle={e=>setBatchOpen(e.currentTarget.open)}>
        <summary>Batch tagging{selected.size?` (${selected.size} selected)`:''}</summary>
        <fieldset disabled={!idle||!cid||loadedCid!==cid}>
          <div className="row"><label>From question<input type="number" min={1} max={doc.total_questions} value={start} onChange={e=>setStart(Number(e.target.value))}/></label><label>To question<input type="number" min={1} max={doc.total_questions} value={end} onChange={e=>setEnd(Number(e.target.value))}/></label><button type="button" disabled={!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start||end>doc.total_questions} onClick={()=>setSelected(new Set(Array.from({length:end-start+1},(_,i)=>start+i)))}>Select range</button></div>
          <div className="row-actions"><button type="button" className="secondary" onClick={()=>setSelected(new Set(questions))}>Select filtered</button><button type="button" className="secondary" onClick={()=>setSelected(new Set(questions.filter(q=>!mapped.get(q)?.concept_ids.length)))}>Select untagged</button><button type="button" className="secondary" onClick={()=>setSelected(new Set())}>Clear selection</button></div>
          <ConceptPicker key={`${cid}:${multiple}:${editorSession}`} nodes={nodes} value={entry.concept_ids} onChange={choose} multiple={multiple} disabled={!idle||!cid} preferredSubjectId={preferredSubjectId}/>
          <details><summary>Batch options</summary>
            <label className="inline-check"><input type="checkbox" checked={multiple} onChange={e=>{setMultiple(e.target.checked);if(!e.target.checked)choose(entry.concept_ids.slice(0,1));}}/>Enable multi-concept tagging</label>
            {multiple&&<label>Primary concept (optional)<select value={entry.primary_concept_id||0} onChange={e=>setEntry({...entry,primary_concept_id:Number(e.target.value)||null})}><option value={0}>No single primary concept</option>{entry.concept_ids.map(id=><option key={id} value={id}>{nodeById.get(id)?.path||id}</option>)}</select></label>}
            <MappingMetadata entry={entry} onChange={setEntry}/>
          </details>
          {selected.size>maxQuestionsPerSave&&<p className="muted">Select up to {maxQuestionsPerSave} questions per batch.</p>}
          <div className="row-actions"><button type="button" disabled={!selected.size||selected.size>maxQuestionsPerSave||!entry.concept_ids.length||multiple&&entry.concept_ids.length<2} onClick={()=>void saveBatch()}>Apply to selected questions</button><button type="button" className="secondary" disabled={!selected.size||selected.size>maxQuestionsPerSave} onClick={()=>void saveBatch(true)}>Clear selected tags</button></div>
        </fieldset>
      </details>}
      <QuestionMappingGrid key={JSON.stringify([cid,search,coverageFilter,subjectFilter,gridSession])} questions={questions} nodes={nodes}
        nodeById={nodeById} entryFor={q=>drafts.get(q)?.entry??mapped.get(q)??emptyMapping(q)}
        subjectFor={q=>doc.subjects.find(subject=>q>=subject.start_q&&q<=subject.end_q)?.subject_id??0}
        drafts={drafts} editable={editable} disabled={busy||!cid||loadedCid!==cid} limitReached={drafts.size>=maxQuestionsPerSave}
        selection={batchOpen&&idle?selected:undefined} onSelect={selectQuestion} onChange={editRow} onUndo={undoRow}/>
    </div>
    {editable&&<details className="card"><summary>Copy or import mapping</summary>
      {drafts.size>0?<p className="muted">Save or discard your question edits before copying or importing.</p>:<>
        <div className="row"><label>Copy mapped questions from<select value={source} onChange={e=>setSource(Number(e.target.value))}><option value={0}>Choose another exam</option>{exams.filter(e=>e.id!==exam.id).map(e=><option key={e.id} value={e.id}>{e.name} · {e.exam_date}</option>)}</select></label><button type="button" disabled={!source||!idle} onClick={()=>void copy()}>Copy mapped questions</button></div>
        {cid>0&&<SyllabusImport key={`${exam.id}-${cid}-${doc.revision}`} endpoint={`/api/exams/${exam.id}/question-mapping/import?curriculum_id=${cid}&expected_revision=${doc.revision}`} template={`/api/exams/${exam.id}/question-mapping/template.xlsx?curriculum_id=${cid}`} disabled={busy} onImported={()=>void reload()}/>}
      </>}
    </details>}
    <details className="card"><summary>Mapping history · Revision {doc.revision}</summary>
      <button type="button" className="secondary" disabled={busy} onClick={()=>void loadHistory()}>Load history</button>
      {history.map(h=><p key={h.revision}>
        Revision {h.revision} · {new Date(h.created_at).toLocaleString()}
        {h.source==='online_auto'&&' · Online tag import'}
        {h.source==='online_review'&&' · Online tag review'}
        {h.source==='whole_chapter'&&' · Assigned one chapter to all questions'}
        {' '}{editable&&h.revision!==doc.revision&&<button type="button" className="secondary" disabled={!idle}
          onClick={()=>void restore(h.revision)}>Restore revision {h.revision}</button>}
      </p>)}
    </details>
  </>;
}
