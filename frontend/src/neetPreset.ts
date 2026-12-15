import type {Layout,Subject} from './api';
export const STANDARD_NEET='Standard NEET';
export const isNeetSyllabus=(name:string)=>/\bneet\b/i.test(name);
export function neetPreset(layouts:Layout[],subjects:Subject[]){
 const layout=layouts.find(l=>l.name.trim().toLowerCase()==='neet 180q omr t2 v2'&&l.total_questions===180&&(l.is_finalized||l.is_builtin));
 if(!layout)throw new Error('Standard NEET needs the finalized NEET 180Q OMR T2 V2 layout.');
 const subject_maps=['Physics','Chemistry','Botany','Zoology'].map((name,index)=>{
  const subject=subjects.find(s=>s.name.trim().toLowerCase()===name.toLowerCase());
  if(!subject)throw new Error(`Add ${name} in Subject Master to use Standard NEET.`);
  return {subject_id:subject.id,subject:subject.name,start_q:index*45+1,end_q:(index+1)*45};
 });
 return {layout_id:layout.id,duration_minutes:180,marking_scheme:'standard' as const,marking_sections:[],correct_marks:4,wrong_marks:-1,unattempted_marks:0,subject_maps};
}
