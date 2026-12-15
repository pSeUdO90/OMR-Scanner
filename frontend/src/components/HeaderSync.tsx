import {useState} from 'react';
import {api} from '../api';
import {showToast} from './ToastProvider';
export default function HeaderSync(){
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('Send exams, teacher allotments and syllabus lists to the online website');
 async function sync(){if(busy)return;setBusy(true);try{const result=await api.post<{exams:number;syllabi:number;concepts:number}>('/api/online-tagging/push',{});const text=`Synced ${result.exams} exams, ${result.syllabi} syllabuses and ${result.concepts} concepts.`;setMessage(text);showToast('ok',text);window.dispatchEvent(new Event('omr-online-synced'));}catch(e){const text=e instanceof Error?e.message:'Online sync failed';setMessage(text);showToast('error',text);}finally{setBusy(false);}}
 return <><button type="button" className="header-online-sync" title={message} aria-label="Sync Tagging" aria-busy={busy} disabled={busy} onClick={()=>void sync()}><span aria-hidden="true">↻</span><span>{busy?'Syncing…':'Sync Tagging'}</span></button><span className="sr-only" role="status">{message}</span></>;
}
