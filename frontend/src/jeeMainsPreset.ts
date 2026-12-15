import type {Layout,Subject} from './api';
export const STANDARD_JEE_MAINS='Standard JEE Mains';
export const isJeeSyllabus=(name:string)=>/\b(?:iit[\s-]*)?jee\b/i.test(name);
export function jeeMainsPreset(layouts:Layout[],subjects:Subject[],thirdSubject='Mathematics'){
 const layout=layouts.find(l=>l.name.trim().toLowerCase()==='iit jee 60q omr t2 v2'&&l.total_questions===60&&(l.is_finalized||l.is_builtin));
 if(!layout)throw new Error('Standard JEE Mains needs the finalized IIT JEE 60Q OMR T2 V2 layout.');
 const subject_maps=['Physics','Chemistry',thirdSubject].map((name,index)=>{
  const subject=subjects.find(s=>s.name.trim().toLowerCase()===name.toLowerCase());
  if(!subject)throw new Error(`Add ${name} in Subject Master to use Standard JEE Mains.`);
  return {subject_id:subject.id,subject:subject.name,start_q:index*20+1,end_q:(index+1)*20};
 });
 return {layout_id:layout.id,duration_minutes:180,marking_scheme:'standard' as const,marking_sections:[],correct_marks:4,wrong_marks:-1,unattempted_marks:0,subject_maps};
}
