import {useEffect,useState} from 'react';
import {api} from '../api';
import {useAuth} from '../auth';

export default function OnlineTaggingPush({configure=false}:{configure?:boolean}){
 const {user}=useAuth();const [url,setUrl]=useState(''),[secret,setSecret]=useState(''),[configured,setConfigured]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 useEffect(()=>{if(user?.role==='admin')api.get<{url:string;configured:boolean}>('/api/online-tagging/config').then(c=>{setUrl(c.url);setConfigured(c.configured);}).catch(e=>setError(e.message));},[user?.role]);
 if(user?.role!=='admin')return null;
 async function push(){setBusy(true);setError('');setNotice('');try{
  const result=await api.post<{exams:number;syllabi:number;concepts:number}>('/api/online-tagging/push',{});
  setNotice(`Pushed ${result.exams} exams, ${result.syllabi} syllabuses and ${result.concepts} concepts to Hostinger. The online form uses these lists.`);
 }catch(e){setError(e instanceof Error?e.message:'Push failed');}finally{setBusy(false);}}
 return <section className="card"><h3>Online question tagging</h3><p>Send updated exams and syllabus lists to omr.jeeneetprep.in.</p><p role="status">{configured?'Connection configured':'Connection not configured'}</p>
 {configure&&<details><summary>Connection settings</summary><form onSubmit={async e=>{e.preventDefault();setBusy(true);setError('');try{await api.put('/api/online-tagging/config',{url,publish_secret:secret});setSecret('');setConfigured(true);setNotice('Online connection saved. You can now push the lists.');}catch(e){setError(e instanceof Error?e.message:'Could not save');}finally{setBusy(false);}}}>
 <div className="row"><label>Hostinger publishing URL<input type="url" required value={url} maxLength={500} disabled={busy} onChange={e=>setUrl(e.target.value)} placeholder="https://omr.jeeneetprep.in/publish.php"/></label><label>Private publishing secret<input type="password" value={secret} autoComplete="new-password" disabled={busy} onChange={e=>setSecret(e.target.value)} placeholder={configured?'Leave blank to keep saved secret':'At least 32 characters'} minLength={secret?32:undefined} required={!configured}/></label></div><button disabled={busy}>Save online connection</button>
 </form></details>}
 <div className="row-actions"><button type="button" disabled={busy||!configured} onClick={()=>void push()}>{busy?'Working…':'Push exam & syllabus data'}</button><a href="https://omr.jeeneetprep.in" target="_blank" rel="noreferrer">Open online form</a></div>
 {!configured&&!configure&&<p>Configure the Hostinger connection in Settings first.</p>}{error&&<p className="error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}</section>;
}
