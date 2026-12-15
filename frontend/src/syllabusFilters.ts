import {isJeeSyllabus} from './jeeMainsPreset';
import {isNeetSyllabus} from './neetPreset';
import type {ConceptNode} from './syllabus';
export type ConceptBranch={node:ConceptNode;children:ConceptBranch[]};

const syllabusOrder = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
function compareContext(a?: string, b?: string) {
 const left=a?.trim()||'',right=b?.trim()||'';
 if (!left || !right) return Number(!left) - Number(!right);
 return syllabusOrder.compare(left,right);
}

export function syllabusSubjectComparator(syllabusName = '') {
 const neet=isNeetSyllabus(syllabusName),jee=isJeeSyllabus(syllabusName);
 const order=neet&&!jee ? ['physics','chemistry','botany','zoology'] : jee&&!neet ? ['physics','chemistry','mathematics'] : [];
 const rank=(name?: string)=>{
  const key=name?.trim().toLowerCase();
  const index=order.indexOf(key==='maths'||key==='math' ? 'mathematics' : key||'');
  return index<0 ? order.length : index;
 };
 return (a?: string,b?: string)=>rank(a)-rank(b)||compareContext(a,b);
}

export function conceptTree(nodes:ConceptNode[],visibleIds:number[],syllabusName?:string):ConceptBranch[]{
 const byId=new Map(nodes.map(n=>[n.id,n])),included=new Set<number>();
 for(const id of visibleIds){let n=byId.get(id);const seen=new Set<number>();while(n&&!seen.has(n.id)){seen.add(n.id);included.add(n.id);n=n.parent_id===null?undefined:byId.get(n.parent_id);}}
 const branches=new Map<number,ConceptBranch>(nodes.filter(n=>included.has(n.id)).map(n=>[n.id,{node:n,children:[]}]));const roots:ConceptBranch[]=[];
 for(const branch of branches.values()){const parent=branch.node.parent_id===null?undefined:branches.get(branch.node.parent_id);if(parent&&parent!==branch)parent.children.push(branch);else roots.push(branch);}
 // Sort chapter rows without disturbing tie order or nested topics.
 const compareSubjects=syllabusSubjectComparator(syllabusName);
 return roots.sort((a,b)=>compareSubjects(a.node.subject_name,b.node.subject_name)
  ||compareContext(a.node.class_name,b.node.class_name)
  ||compareContext(a.node.unit,b.node.unit));
}
export function withConceptContext(nodes:ConceptNode[]):ConceptNode[]{
 const byId=new Map(nodes.map(n=>[n.id,n]));
 return nodes.map(n=>{const chain=[n],seen=new Set([n.id]);let parent=n.parent_id;while(parent!==null&&!seen.has(parent)){seen.add(parent);const node=byId.get(parent);if(!node)break;chain.push(node);parent=node.parent_id;}return {...n,...Object.fromEntries(['class_name','unit','branch'].map(field=>[field,chain.map(node=>node[field as 'class_name'|'unit'|'branch']).find(Boolean)||'']))};});
}
