import type {ExamFormState} from './components/ExamForm';
export type TemplateConfig=Pick<ExamFormState,'exam_type'|'duration_minutes'|'correct_marks'|'wrong_marks'|'unattempted_marks'|'layout_id'|'class_name'|'section'|'batch'>&{subject_maps:{subject_id:number;start_q:number;end_q:number}[]};
export type ExamTemplate={id:number;name:string;description:string;config:TemplateConfig};
export function applyTemplate(form:ExamFormState,template:ExamTemplate):ExamFormState{
  const {exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_name,section,batch}=template.config;
  const settings={exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_name,section,batch};
  return {...form,...settings};
}
export function templateConfig(form:ExamFormState,maps:{subject_id?:number;start_q:number;end_q:number}[]):TemplateConfig{
  const {exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_name,section,batch}=form;
  return {exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_name,section,batch,
    subject_maps:maps.map(row=>({subject_id:row.subject_id||0,start_q:row.start_q,end_q:row.end_q}))};
}
