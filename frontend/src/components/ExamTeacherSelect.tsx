import {useEffect,useState} from 'react';
import {api} from '../api';
type Teacher={id:number;name:string;subject_id:number;subject_name:string};
export default function ExamTeacherSelect({value,onChange,subjects,disabled=false,compact=false}:{value:number[];onChange:(ids:number[])=>void;subjects:number[];disabled?:boolean;compact?:boolean}){
 const [teachers,setTeachers]=useState<Teacher[]>([]),[error,setError]=useState('');
 useEffect(()=>{api.get<Teacher[]>('/api/exams/assignment/teacher-options').then(setTeachers).catch(e=>setError(e.message));},[]);
 const eligible=teachers.filter(t=>subjects.includes(t.subject_id));const chosen=eligible.filter(t=>value.includes(t.id));
 return <div className={`exam-teacher-select ${compact?'teacher-inline':''}`}>{!compact&&<h3>Allot exam to teachers</h3>}<details><summary>{chosen.length?chosen.map(t=>t.name).join(', '):'Select teachers'}</summary><div className="teacher-checklist" role="group" aria-label="Allotted teachers">{eligible.map(t=><label key={t.id}><input type="checkbox" checked={value.includes(t.id)} disabled={disabled||!subjects.includes(t.subject_id)} onChange={e=>onChange(e.target.checked?[...value,t.id]:value.filter(id=>id!==t.id))}/><span>{t.name} <small>{t.subject_name}</small></span></label>)}{!eligible.length&&!error&&<p>No active teacher for this subject.</p>}</div></details>{!compact&&<small>Only selected teachers can access this exam online, for their subject. Push online data after changing allotments.</small>}{error&&<p className="error">{error}</p>}</div>;
}
