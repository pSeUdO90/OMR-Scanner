import type {Exam} from './api';
import type {ExamFormState} from './components/ExamForm';
import {selectedClasses} from './academics';
import {markingPayload,readMarkingSettings} from './examMarking';
export type TemplateConfig=Pick<ExamFormState,'syllabus_id'|'exam_type'|'duration_minutes'|'correct_marks'|'wrong_marks'|'unattempted_marks'|'layout_id'|'section'|'batch'>
  & Pick<Exam,'marking_scheme'|'marking_sections'> & {
  class_name?:string;class_names?:string[];subject_maps:{subject_id:number;start_q:number;end_q:number}[];
};
export type ExamTemplate={id:number;name:string;description:string;config:TemplateConfig};
export function applyTemplate(form:ExamFormState,template:ExamTemplate):ExamFormState{
  const {exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,section,batch}=template.config;
  const settings={exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_names:selectedClasses(template.config),section,batch,
    ...readMarkingSettings(template.config)};
  return {...form,...settings,syllabus_id:template.config.syllabus_id??null};
}
export function templateConfig(form:ExamFormState,maps:{subject_id?:number;start_q:number;end_q:number}[]):TemplateConfig{
  const {exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_names,section,batch}=form;
  return {...(form.syllabus_id?{syllabus_id:form.syllabus_id}:{}),exam_type,duration_minutes,correct_marks,wrong_marks,unattempted_marks,layout_id,class_names,section,batch,
    ...(form.marking_scheme==='iit_jee_adv' ? markingPayload(form) : {}),
    subject_maps:maps.map(row=>({subject_id:row.subject_id||0,start_q:row.start_q,end_q:row.end_q}))};
}
