import type { ConceptNode } from './syllabus';

export type ConceptSelection = { subjectId:number; chapterId:number; topicId:number; subtopicId:number };

export function selectionForConcept(nodes:ConceptNode[], id:number|null):ConceptSelection {
  const selected=nodes.find(node=>node.id===id);
  if(!selected)return {subjectId:0,chapterId:0,topicId:0,subtopicId:0};
  const chain=nodes.filter(node=>node.id===selected.id||selected.ancestors.includes(node.id));
  return {
    subjectId:selected.subject_id,
    chapterId:chain.find(node=>node.level==='chapter')?.id||0,
    topicId:chain.find(node=>node.level==='topic')?.id||0,
    subtopicId:selected.level==='subtopic'?selected.id:0,
  };
}

export function conceptOptions(nodes:ConceptNode[], level:ConceptNode['level'], subjectId:number, parentId:number, selectedId:number|null) {
  const selected=nodes.find(node=>node.id===selectedId);
  const visible=new Set(selected?[...selected.ancestors,selected.id]:[]);
  return nodes.filter(node=>node.level===level&&node.subject_id===subjectId&&(node.parent_id||0)===parentId&&
    (!node.effective_archived||visible.has(node.id)));
}

export function addLinkedConcept(ids:number[], id:number):number[] {
  return ids.includes(id)?ids:[...ids,id];
}
