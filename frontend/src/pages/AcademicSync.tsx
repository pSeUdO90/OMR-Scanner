import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import PageTitle from '../components/PageTitle';
import './sync.css';

type Status={destination:string;desktop:boolean;connected:boolean;username?:string;groups:{id:string;label:string}[]};
type Summary={digest:string;records:number;files:number};
type Plan={id:string;rows:{group:string;label:string;local:Summary;website:Summary;action:'same'|'push'|'pull'|'review'}[]};
const labels={same:'Already matches',push:'Send local changes to website',pull:'Bring website changes to this computer',review:'Choose which copy to keep'};

export default function AcademicSync(){
 const [status,setStatus]=useState<Status|null>(null),[selected,setSelected]=useState<string[]>([]),[username,setUsername]=useState(''),[password,setPassword]=useState('');
 const [busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[plan,setPlan]=useState<Plan|null>(null),[choices,setChoices]=useState<Record<string,string>>({});
 const refresh=()=>api.get<Status>('/api/academic-sync/status').then(setStatus);
 useEffect(()=>{void refresh().catch(e=>setError(e.message));},[]);
 const run=async(label:string,action:()=>Promise<void>)=>{setBusy(label);setError('');setNotice('');try{await action();}catch(e){setError(e instanceof Error?e.message:'The connection failed. Preview again before retrying.');}finally{setBusy('');}};
 return <>
  <PageTitle icon="settings" subtitle="Choose which records to synchronize between this computer and Academic Studio." actions={<Link className="btn secondary" to="/settings">Back to Settings</Link>}>Data sync</PageTitle>
  <section className="card tagging-sync">
   <label>Sync destination<select value="academic" disabled><option value="academic">Academic — academic.jeeneetprep.in</option></select></label>
   <p><a href="https://academic.jeeneetprep.in/" target="_blank" rel="noreferrer">Open academic.jeeneetprep.in ↗</a></p>
   <p className="muted">Local and website records remain separate. Matching categories use their last synchronized version to determine the direction. If both copies changed, choose a source after reviewing the preview.</p>
  </section>
  {error&&<p className="error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
  {status&&!status.desktop?<section className="card tagging-sync"><h3>Academic website destination</h3><p>Start two-way synchronization from Settings → Data sync in the Windows Academic Studio app. This website uses its connected computer for processing.</p><p>Every receiving database is backed up before changes. Sessions, license settings and computer paths stay local.</p></section>:status&&<>
   <section className="card tagging-sync"><h3>Website connection</h3>
    {status.connected?<><p>Connected as {status.username}. The saved session is protected by this Windows user’s account.</p><button className="secondary" disabled={!!busy} onClick={()=>void run('Disconnecting',async()=>{await api.post('/api/academic-sync/disconnect',{});setPlan(null);await refresh();})}>Disconnect</button></>:<form onSubmit={e=>{e.preventDefault();void run('Connecting',async()=>{await api.post('/api/academic-sync/connect',{username,password});setPassword('');await refresh();setNotice('Academic website administrator connection verified.');});}}><div className="row"><label>Website administrator username<input autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} required disabled={!!busy}/></label><label>Website administrator password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required disabled={!!busy}/></label></div><button disabled={!!busy}>{busy||'Connect to Academic Studio'}</button><p className="muted">Your password is used only to sign in and is not saved. Reconnect when the website session expires.</p></form>}
   </section>
   <section className="card tagging-sync"><h3>Select what to sync</h3><div className="academic-sync-options">{status.groups.map(group=><label className="inline-check" key={group.id}><input type="checkbox" disabled={!!busy} checked={selected.includes(group.id)} onChange={e=>{setSelected(e.target.checked?[...selected,group.id]:selected.filter(x=>x!==group.id));setPlan(null);setChoices({});}}/>{group.label}</label>)}</div><p className="muted">Select related categories together when adding new records. Account synchronization includes passwords and access roles and requires signing in again. Missing files or conflicting record identities stop the operation.</p><button disabled={!!busy||!status.connected||!selected.length} onClick={()=>void run('Preparing preview',async()=>{setPlan(await api.post<Plan>('/api/academic-sync/preview',{groups:selected}));setChoices({});})}>{busy||'Preview two-way sync'}</button></section>
   {plan&&<section className="card tagging-sync"><h3>Sync preview</h3><div style={{overflowX:'auto'}}><table><thead><tr><th>Category</th><th>This computer</th><th>Website</th><th>Action</th></tr></thead><tbody>{plan.rows.map(row=><tr key={row.group}><td>{row.label}</td><td>{row.local.records} records · {row.local.files} files</td><td>{row.website.records} records · {row.website.files} files</td><td>{row.action==='review'?<select aria-label={'Source for '+row.label} value={choices[row.group]||''} disabled={!!busy} onChange={e=>setChoices({...choices,[row.group]:e.target.value})}><option value="">Choose a source…</option><option value="push">Keep this computer’s category → website</option><option value="pull">Keep website’s category → this computer</option></select>:labels[row.action]}</td></tr>)}</tbody></table></div><p>Each selected category is synchronized as a complete set of records. Choosing a source replaces that category in the receiving copy, including removals. A private database backup is saved on each receiving computer. Files are copied and verified without deleting existing originals.</p><button disabled={!!busy||plan.rows.some(row=>row.action==='review'&&!choices[row.group])} onClick={()=>{if(!window.confirm('Apply this preview? The receiving copies of the selected categories will be replaced after private backups are saved. Changed records or conflicting links will stop the operation.'))return;void run('Synchronizing — keep this window open',async()=>{const result=await api.post<{relogin:boolean}>('/api/academic-sync/apply',{plan_id:plan.id,choices});setPlan(null);setNotice(result.relogin?'Synchronization completed. Accounts changed; sign in again locally and reconnect the website session.':'Synchronization completed and matching category versions were recorded.');});}}>{busy||'Apply reviewed sync'}</button></section>}
  </>}
 </>;
}
