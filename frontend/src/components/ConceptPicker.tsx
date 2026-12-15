import { useMemo, useState } from 'react';
import type { ConceptNode } from '../syllabus';
import { addLinkedConcept, conceptOptions, selectionForConcept } from '../conceptSelection';

type PickerProps={nodes:ConceptNode[];value:number[];onChange:(ids:number[])=>void;multiple?:boolean;disabled?:boolean;preferredSubjectId?:number;compact?:boolean};

function ConceptDropdowns({nodes,selectedId,onChange,disabled,preferredSubjectId=0}:{
  nodes:ConceptNode[];selectedId:number|null;onChange:(id:number|null)=>void;disabled:boolean;preferredSubjectId?:number;
}){
  const [subjectChoice,setSubjectChoice]=useState<number|null>(null);
  const subjects=useMemo(()=>{
    const selected=nodes.find(node=>node.id===selectedId);
    const available=new Map<number,string>();
    for(const node of nodes){
      if(!node.effective_archived||node.subject_id===selected?.subject_id)available.set(node.subject_id,node.subject_name);
    }
    return [...available].map(([id,name])=>({id,name}));
  },[nodes,selectedId]);
  const selection=selectionForConcept(nodes,selectedId);
  const subjectId=selection.subjectId||(subjectChoice===0?0:subjects.some(subject=>subject.id===subjectChoice)?subjectChoice!:
    subjects.some(subject=>subject.id===preferredSubjectId)?preferredSubjectId:subjects.length===1?subjects[0].id:0);
  const chapters=conceptOptions(nodes,'chapter',subjectId,0,selectedId);
  const topics=conceptOptions(nodes,'topic',subjectId,selection.chapterId,selectedId);
  const subtopics=conceptOptions(nodes,'subtopic',subjectId,selection.topicId,selectedId);
  const options=(list:ConceptNode[])=>list.map(node=><option key={node.id} value={node.id} disabled={node.effective_archived}>
    {node.level==='chapter'?[node.class_name?`Class ${node.class_name}`:'',node.branch,node.unit,node.name].filter(Boolean).join(' · '):node.name}{node.effective_archived?' (archived)':''}
  </option>);
  return <div className="concept-dropdowns">
    <label><span className="concept-field-label">Subject</span><select value={subjectId} disabled={disabled||!subjects.length} onChange={event=>{
      setSubjectChoice(Number(event.target.value));onChange(null);
    }}><option value={0}>Choose subject</option>{subjects.map(subject=><option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label>
    <label><span className="concept-field-label">Chapter</span><select value={selection.chapterId} disabled={disabled||!subjectId||!chapters.length} onChange={event=>onChange(Number(event.target.value)||null)}>
      <option value={0}>{subjectId&&!chapters.length?'No chapters added':'Choose chapter'}</option>{options(chapters)}
    </select></label>
    <label><span className="concept-field-label">Topic <small>(optional)</small></span><select value={selection.topicId} disabled={disabled||!selection.chapterId||!topics.length} onChange={event=>onChange(Number(event.target.value)||selection.chapterId||null)}>
      <option value={0}>{selection.chapterId&&!topics.length?'No topics added':'Whole chapter'}</option>{options(topics)}
    </select></label>
    <label><span className="concept-field-label">Subtopic <small>(optional)</small></span><select value={selection.subtopicId} disabled={disabled||!selection.topicId||!subtopics.length} onChange={event=>onChange(Number(event.target.value)||selection.topicId||null)}>
      <option value={0}>{selection.topicId&&!subtopics.length?'No sub-topics added':'Whole topic'}</option>{options(subtopics)}
    </select></label>
  </div>;
}

export default function ConceptPicker({nodes,value,onChange,multiple=false,disabled=false,preferredSubjectId=0,compact=false}:PickerProps){
  const [draftId,setDraftId]=useState<number|null>(null);
  const selectedId=multiple?draftId:value[0]||null;
  const draft=nodes.find(node=>node.id===draftId);
  return <div className={`concept-picker${compact?' concept-picker-compact':''}`}>
    {!compact&&<p className="muted concept-picker-hint">Choose a subject and chapter. Topic and subtopic are optional.</p>}
    <ConceptDropdowns nodes={nodes} selectedId={selectedId} disabled={disabled} preferredSubjectId={preferredSubjectId}
      onChange={id=>multiple?setDraftId(id):onChange(id?[id]:[])}/>
    {multiple&&<div className="row-actions concept-add-actions"><button type="button" className="secondary"
      disabled={disabled||!draft||draft.effective_archived||value.includes(draft.id)}
      onClick={()=>{if(draft)onChange(addLinkedConcept(value,draft.id));}}>Add linked concept</button>
      <small>{draftId&&value.includes(draftId)?'This concept is already added. Choose another concept.':'Add each concept involved in the question, including another subject if needed.'}</small>
    </div>}
    {!compact&&!nodes.some(node=>!node.effective_archived)&&<p className="muted">No active concepts. Add chapters and topics in the Syllabus library first.</p>}
    {!compact&&!!value.length&&<div className="concept-chips" role="group" aria-label={multiple?'Selected linked concepts':'Selected concept'}>{value.map(id=>{
      const node=nodes.find(item=>item.id===id);
      return <span key={id} className="concept-chip">{node?.path||`Concept #${id}`}{node?.effective_archived?' (archived)':''}
        <button type="button" disabled={disabled} aria-label={`Remove ${node?.name||id}`} onClick={()=>onChange(value.filter(item=>item!==id))}>×</button>
      </span>;
    })}</div>}
  </div>;
}
