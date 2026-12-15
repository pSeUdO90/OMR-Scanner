import {useEffect,useState} from 'react';
import {api} from '../api';
import {useAuth} from '../auth';
import {useConfirm} from './ConfirmProvider';
export default function DeleteSyllabus({id,name,onDeleted}:{id:number;name:string;onDeleted:()=>void}){
  const {user}=useAuth(),confirm=useConfirm();
  const [usage,setUsage]=useState<{can_delete:boolean;reason:string}|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let active=true;setUsage(null);setError('');api.get<{can_delete:boolean;reason:string}>(`/api/syllabus/curricula/${id}/usage`).then(row=>{if(active)setUsage(row);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[id]);
  if(!(user?.permissions?.subjects||[]).includes('delete'))return null;
  return <div className="syllabus-delete"><button type="button" className="secondary" disabled={busy||!usage?.can_delete} onClick={async()=>{
    if(!await confirm({title:'Delete syllabus',confirmLabel:'Delete syllabus',message:`Permanently delete “${name}” and all its chapters, topics and sub-topics? Only an unused syllabus can be deleted.`}))return;
    setBusy(true);setError('');try{await api.del(`/api/syllabus/curricula/${id}`);onDeleted();}catch(e){setError(e instanceof Error?e.message:'Could not delete syllabus');}finally{setBusy(false);}
  }}>Delete syllabus</button>{usage?.reason&&<p className="muted">{usage.reason}</p>}{error&&<p className="error" role="alert">{error}</p>}</div>;
}
