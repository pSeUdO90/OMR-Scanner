import {useState,type FormEvent} from 'react';
import {api} from '../api';
import type {Curriculum} from '../syllabus';
export default function RenameSyllabus({syllabus,onRenamed}:{syllabus:Curriculum;onRenamed:()=>Promise<void>}){
 const [open,setOpen]=useState(false),[name,setName]=useState(syllabus.name),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function save(e:FormEvent){e.preventDefault();if(!name.trim()){setError('Enter a syllabus name.');return;}setBusy(true);setError('');try{await api.put(`/api/syllabus/curricula/${syllabus.id}`,{name:name.trim(),class_name:syllabus.class_name,version:syllabus.version,description:syllabus.description||'',archived:syllabus.archived});await onRenamed();setOpen(false);}catch(e){setError(e instanceof Error?e.message:'Could not rename syllabus');}finally{setBusy(false);}}
 return <div>{open?<form onSubmit={save} className="row" aria-label="Rename syllabus"><label>Syllabus name<input autoFocus required maxLength={160} value={name} disabled={busy} onChange={e=>setName(e.target.value)}/></label><button disabled={busy||!name.trim()}>{busy?'Saving…':'Save name'}</button><button type="button" className="secondary" disabled={busy} onClick={()=>{setOpen(false);setError('');}}>Cancel</button></form>:<button type="button" className="secondary" onClick={()=>{setName(syllabus.name);setOpen(true);setError('');}}>Rename syllabus</button>}{error&&<p className="error" role="alert">{error}</p>}</div>;
}
