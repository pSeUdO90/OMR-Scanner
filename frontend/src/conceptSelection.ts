import type { ConceptNode, MappingEntry } from './syllabus';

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

export function withConcepts(entry: MappingEntry, ids: number[]): MappingEntry {
  const primary = ids.length === 1 ? ids[0] :
    entry.concept_ids.length > 1 && entry.primary_concept_id !== null && ids.includes(entry.primary_concept_id) ?
      entry.primary_concept_id : null;
  return {...entry, concept_ids: ids, primary_concept_id: primary};
}

export function mappingEquals(a: MappingEntry, b: MappingEntry) {
  return a.question_no === b.question_no && a.primary_concept_id === b.primary_concept_id &&
    a.difficulty === b.difficulty && a.skill === b.skill && a.note === b.note &&
    a.concept_ids.length === b.concept_ids.length && a.concept_ids.every((id, i) => id === b.concept_ids[i]);
}
