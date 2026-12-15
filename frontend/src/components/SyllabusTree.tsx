import {type KeyboardEvent,useEffect,useMemo,useState} from 'react';
import type {ConceptNode} from '../syllabus';
import {conceptTree,type ConceptBranch} from '../syllabusFilters';

const chapterFields = [
 {key:'class_name',label:'Class',length:40},
 {key:'unit',label:'Unit',length:80},
 {key:'branch',label:'Branch',length:160},
] as const;
export type ConceptEdit = {name:string;description:string} & Partial<Pick<ConceptNode,(typeof chapterFields)[number]['key']>>;
const initialDraft = (n:ConceptNode) => ({name:n.name,description:n.description,class_name:n.class_name??'',unit:n.unit??'',branch:n.branch??''});

export default function SyllabusTree({nodes,visible,syllabusName,editable,archived,busy,search,onEdit,onArchive}:{nodes:ConceptNode[];visible:ConceptNode[];syllabusName?:string;editable:boolean;archived:boolean;busy:boolean;search:string;onEdit:(node:ConceptNode,changes:ConceptEdit)=>Promise<void>;onArchive:(node:ConceptNode)=>void}){
 const [edit,setEdit]=useState<{id:number;draft:ReturnType<typeof initialDraft>}|null>(null);
 const [saving,setSaving]=useState(false),[error,setError]=useState('');
 const cancel=()=>{setEdit(null);setError('');};
 const update=(field:keyof ReturnType<typeof initialDraft>,value:string)=>setEdit(current=>current&&({...current,draft:{...current.draft,[field]:value}}));
 useEffect(()=>{
  if(edit&&!saving&&(archived||!editable||!visible.some(n=>n.id===edit.id||n.ancestors.includes(edit.id))))cancel();
 },[edit,saving,archived,editable,visible]);

 async function save(n:ConceptNode){
  if(saving||busy||edit?.id!==n.id)return;
  const {draft}=edit;
  const original=initialDraft(n);
  const name=draft.name.trim();
  if(!name){setError('Enter a concept name.');return;}
  const changes:ConceptEdit={name,description:draft.description};
  if(n.level==='chapter')for(const {key} of chapterFields)if(draft[key].trim()!==original[key])changes[key]=draft[key].trim();
  if(name===n.name&&changes.description===n.description&&chapterFields.every(({key})=>changes[key]===undefined)){cancel();return;}
  setSaving(true);setError('');try{await onEdit(n,changes);cancel();}catch(e){setError(e instanceof Error?e.message:'Could not save concept.');}finally{setSaving(false);}
 }
 function editKeys(e:KeyboardEvent,n:ConceptNode,enterSaves=true){
  e.stopPropagation();
  if(e.key==='Enter'&&enterSaves){e.preventDefault();void save(n);}
  if(e.key==='Escape'){e.preventDefault();if(!saving&&!busy)cancel();}
 }

 const roots=useMemo(()=>conceptTree(nodes,visible.map(n=>n.id),syllabusName),[nodes,visible,syllabusName]);
 function node(branch:ConceptBranch){const n=branch.node;
  const hasChildren=branch.children.length>0;
  const canExpand=hasChildren||(n.level==='chapter'&&Boolean(n.description));
  const draft=edit?.id===n.id?edit.draft:null;
  const name=draft?<span className="syllabus-inline-edit"><input autoFocus className="syllabus-inline-name" aria-label={`Name for ${n.name}`} maxLength={160} value={draft.name} disabled={saving||busy} onChange={e=>update('name',e.target.value)} onClick={e=>e.stopPropagation()} onKeyDown={e=>editKeys(e,n)}/>{error&&<span className="error syllabus-inline-error" role="alert">{error}</span>}</span>:<span className="syllabus-tree-name" title={n.name}>{n.name}</span>;
  return <div className={`syllabus-tree-node tree-${n.level} ${editable?'has-actions':''}`} key={n.id}>
  {canExpand?<details open={search.trim()&&hasChildren?true:undefined}><summary>{name}{hasChildren&&<small>{branch.children.length} {n.level==='chapter'?'topics':'subtopics'}</small>}{n.effective_archived&&<em>Archived</em>}</summary>{n.description&&<p className="muted tree-description">{n.description}</p>}{hasChildren&&<div className="syllabus-tree-children">{branch.children.map(node)}</div>}</details>:<div className="syllabus-tree-leaf">{name}{n.effective_archived&&<em>Archived</em>}{n.description&&<p className="muted tree-description">{n.description}</p>}</div>}
  {draft&&<label className="syllabus-inline-description">Description<textarea rows={2} maxLength={2000} value={draft.description} disabled={saving||busy} onChange={e=>update('description',e.target.value)} onKeyDown={e=>editKeys(e,n,false)}/></label>}
  {editable&&<div className="syllabus-tree-actions">{draft?<><button type="button" disabled={saving||busy||!draft.name.trim()} aria-label={`Save ${n.name}`} onClick={()=>void save(n)}>{saving?'Saving…':'Save'}</button><button type="button" className="ghost" disabled={saving||busy} aria-label={`Cancel editing ${n.name}`} onClick={cancel}>Cancel</button></>:<><button type="button" className="ghost" disabled={archived||busy||saving||edit!==null} aria-label={`Edit ${n.name}`} onClick={()=>{setEdit({id:n.id,draft:initialDraft(n)});setError('');}}>Edit</button>{!archived&&<button type="button" className="ghost" disabled={busy||saving||edit!==null} aria-label={`${n.archived?'Unarchive':'Archive'} ${n.name}`} onClick={()=>onArchive(n)}>{n.archived?'Unarchive':'Archive'}</button>}</>}</div>}
 </div>;}
 return <section className="card syllabus-tree-table">
  <table>
   <thead><tr><th>Subject / Class / Unit / Branch</th><th>Chapter</th></tr></thead>
   <tbody>{roots.map(root=>{
    const {id,subject_name,class_name,unit,branch}=root.node;
    const classUnit=[class_name,unit].filter(Boolean).join(' · ')||'—';
    return <tr key={id}>
     <td><div className={`syllabus-chapter-context${edit?.id===id?' is-editing':''}`}>
      <div className="syllabus-context-heading">
       <strong className="syllabus-context-subject" title={subject_name}>{subject_name}</strong>
       {edit?.id!==id&&<strong className="syllabus-context-class-unit" title={classUnit}>{classUnit}</strong>}
      </div>
      {edit?.id===id&&root.node.level==='chapter'
        ? <div className="syllabus-inline-context">
          {chapterFields.map(({key,label,length})=><label key={key}>{label}<input maxLength={length} value={edit.draft[key]} disabled={saving||busy} onChange={e=>update(key,e.target.value)} onKeyDown={e=>editKeys(e,root.node)}/></label>)}
        </div>
        : branch&&<span title={branch}>{branch}</span>}
     </div></td>
     <td>{node(root)}</td>
    </tr>;
   })}</tbody>
  </table>
  {!roots.length&&<p className="muted">No matching concepts. Adjust filters or import a syllabus.</p>}
 </section>;
}
