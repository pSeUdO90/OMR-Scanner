import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import PageTitle from '../components/PageTitle';
import SyncActivity from '../components/SyncActivity';
import { AcademicSyncProgress, SyncChangeReport, type SyncChanges, type SyncProgress } from '../components/AcademicSyncDetails';
import './sync.css';

type Status={destination:string;desktop:boolean;connected:boolean;username?:string;groups:{id:string;label:string}[]};
type Summary={digest:string;records:number;files:number};
type ConnectionTest={ok:boolean;website_reachable:boolean;backend_ready:boolean;signed_in:boolean;message:string;elapsed_ms:number};
type Plan={id:string;rows:{group:string;label:string;local:Summary;website:Summary;action:'same'|'push'|'pull'|'review';changes?:SyncChanges}[]};
type Operation={id:string;title:string};
const labels={same:'Already matches',push:'Send local changes to website',pull:'Bring website changes to this computer',review:'Choose which copy to keep'};

export default function AcademicSync(){
 const [status,setStatus]=useState<Status|null>(null),[selected,setSelected]=useState<string[]>([]),[username,setUsername]=useState(''),[password,setPassword]=useState('');
 const [busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[plan,setPlan]=useState<Plan|null>(null),[choices,setChoices]=useState<Record<string,string>>({});
 const [testing,setTesting]=useState(false),[connectionTest,setConnectionTest]=useState<ConnectionTest|null>(null),[connectionError,setConnectionError]=useState(''),[syncProgress,setSyncProgress]=useState<SyncProgress|null>(null);
 const [pollError,setPollError]=useState('');
 const [operation,setOperation]=useState<Operation|null>(null),[showChanges,setShowChanges]=useState(false);
 const refresh=()=>api.get<Status>('/api/academic-sync/status').then(setStatus);
 useEffect(()=>{void refresh().catch(e=>setError(e.message));},[]);
 useEffect(()=>{
  if(!operation)return;
  let active=true,pending=false;
  const poll=async()=>{
   if(pending)return;
   pending=true;
   try{const value=await api.get<SyncProgress>('/api/academic-sync/progress');if(active&&value.operation_id===operation.id){setSyncProgress(value);setPollError('');}}catch(error){if(active)setPollError(error instanceof Error?error.message:'Progress updates interrupted.');}
   finally{pending=false;}
  };
  void poll();const timer=window.setInterval(()=>void poll(),750);
  return()=>{active=false;window.clearInterval(timer);};
 },[operation]);
 const testConnection=async()=>{setTesting(true);setConnectionError('');setConnectionTest(null);try{setConnectionTest(await api.post<ConnectionTest>('/api/academic-sync/test-connection',{}));}catch(e){setConnectionError(e instanceof Error?e.message:'Connection test failed.');}finally{setTesting(false);}};
 const run=async(label:string,action:()=>Promise<void>)=>{setBusy(label);setError('');setNotice('');try{await action();}catch(e){setError(e instanceof Error?e.message:'The connection failed. Preview again before retrying.');}finally{setBusy('');}};
 const runTracked=async(title:string,action:(id:string)=>Promise<void>)=>{
  const hex=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  const id=`${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
  setSyncProgress({phase:'Starting'});setOperation({id,title});setPollError('');
  await run(title,async()=>{
   try{
    await action(id);
    setSyncProgress({phase:title.startsWith('Checking')?'Changes checked':title.startsWith('Preparing')?'Preview ready':'Synchronization completed',complete:true});
   }catch(error){
    const message=error instanceof Error?error.message:'The connection failed. Preview again before retrying.';
    setSyncProgress(value=>({...value,phase:'Stopped with an error',complete:true,error:message}));
    throw error;
   }
  });
 };
 const preview=(groups:string[],track:boolean)=>{
  setSelected(groups);setPlan(null);setChoices({});setShowChanges(track);
  void runTracked(track?'Checking changes':'Preparing sync preview',async operation_id=>{
   setPlan(await api.post<Plan>('/api/academic-sync/preview',{groups,track_changes:track,operation_id}));
  });
 };
 const apply=()=>{
  if(!plan||!window.confirm('Apply this preview? The receiving copies of the selected categories will be replaced after private backups are saved. Changed records or conflicting links will stop the operation.'))return;
  void runTracked('Synchronizing records and files',async operation_id=>{
   const result=await api.post<{relogin:boolean}>('/api/academic-sync/apply',{plan_id:plan.id,choices,operation_id});
   setPlan(null);
   setNotice(result.relogin?'Synchronization completed. Accounts changed; sign in again locally and reconnect the website session.':'Synchronization completed. Receiving-only catalog items were retained.');
  });
 };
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
    <div className="row-actions"><button type="button" className="secondary" disabled={testing||!!busy} onClick={()=>void testConnection()}>{testing?'Testing connection…':'Test connection'}</button></div>
    {connectionTest&&<p role="status" className={connectionTest.ok?'':'error'}>{connectionTest.message} <span className="muted">({(connectionTest.elapsed_ms/1000).toFixed(1)} s)</span></p>}
    {connectionError&&<p role="alert" className="error">{connectionError}</p>}
    {status.connected?<><p>Connected as {status.username}. The saved session is protected by this Windows user’s account.</p><button className="secondary" disabled={!!busy} onClick={()=>void run('Disconnecting',async()=>{await api.post('/api/academic-sync/disconnect',{});setPlan(null);await refresh();})}>Disconnect</button></>:<form onSubmit={e=>{e.preventDefault();void run('Connecting',async()=>{await api.post('/api/academic-sync/connect',{username,password});setPassword('');await refresh();setNotice('Academic website administrator connection verified.');});}}><div className="row"><label>Website administrator username<input autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} required disabled={!!busy}/></label><label>Website administrator password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required disabled={!!busy}/></label></div><button disabled={!!busy}>{busy||'Connect to Academic Studio'}</button><p className="muted">Your password is used only to sign in and is not saved. Reconnect when the website session expires.</p></form>}
   </section>
   <section className="card tagging-sync">
    <h3>Select what to sync</h3>
    <div className="row-actions">
     <button type="button" className="secondary" disabled={!!busy} onClick={()=>{setSelected(status.groups.map(group=>group.id));setPlan(null);setChoices({});}}>Select all categories</button>
     <button type="button" className="secondary" disabled={!!busy} onClick={()=>{setSelected([]);setPlan(null);setChoices({});}}>Clear selection</button>
     <button type="button" disabled={!!busy||!status.connected} onClick={()=>preview(status.groups.map(group=>group.id),false)}>Update all categories</button>
    </div>
    <p className="muted">Review directions before applying changes.</p>
    <div className="academic-sync-options">{status.groups.map(group=><label className="inline-check" key={group.id}><input type="checkbox" disabled={!!busy} checked={selected.includes(group.id)} onChange={e=>{setSelected(e.target.checked?[...selected,group.id]:selected.filter(x=>x!==group.id));setPlan(null);setChoices({});}}/>{group.label}</label>)}</div>
    <p className="muted">Select related categories together when adding records. Account sync includes passwords and roles and requires signing in again.</p>
    <h4>Track changes</h4>
    <p className="muted">Check the selected categories, or all categories if none are selected. Checking does not apply changes.</p>
    <div className="row-actions">
     <button type="button" disabled={!!busy||!status.connected} onClick={()=>preview(selected.length ? selected : status.groups.map(group=>group.id),true)}>Check Changes</button>
     <button type="button" className="secondary" disabled={!!busy||!status.connected||!selected.length} onClick={()=>preview(selected,false)}>Preview two-way sync</button>
    </div>
   </section>
   {operation&&syncProgress&&<AcademicSyncProgress key={operation.id} title={operation.title} value={syncProgress} busy={!!busy} pollError={pollError}/>}
   {plan&&showChanges&&<SyncChangeReport rows={plan.rows}/>}
   {plan&&<section key={plan.id} className="card tagging-sync"><h3>Sync preview</h3><label>Bulk direction for categories needing review<select aria-label="Bulk sync direction" defaultValue="" disabled={!!busy} onChange={e=>{const value=e.target.value;setChoices(value?Object.fromEntries(plan.rows.filter(row=>row.action==='review').map(row=>[row.group,value])):{});}}><option value="">Choose a bulk direction…</option><option value="push">Computer → website for all review categories</option><option value="pull">Website → computer for all review categories</option></select></label><div style={{overflowX:'auto'}}><table><thead><tr><th>Category</th><th>This computer</th><th>Website</th><th>Action</th></tr></thead><tbody>{plan.rows.map(row=><tr key={row.group}><td>{row.label}</td><td>{row.local.records} records · {row.local.files} files</td><td>{row.website.records} records · {row.website.files} files</td><td>{row.action==='review'?<select aria-label={'Source for '+row.label} value={choices[row.group]||''} disabled={!!busy} onChange={e=>setChoices({...choices,[row.group]:e.target.value})}><option value="">Choose a source…</option><option value="push">Keep this computer’s category → website</option><option value="pull">Keep website’s category → this computer</option></select>:labels[row.action]}</td></tr>)}</tbody></table></div><p>The exam catalog retains receiving-only exams, layouts and templates. Other selected categories use the reviewed source as a complete set, including removals. Student IDs are not silently reassigned. A private database backup is saved on each receiving computer. Files are copied and verified without deleting existing originals.</p><button disabled={!!busy||plan.rows.every(row=>row.action==='same')||plan.rows.some(row=>row.action==='review'&&!choices[row.group])} onClick={apply}>{busy||'Apply reviewed sync'}</button></section>}
  </>}
  {status&&!status.desktop&&<SyncActivity/>}
 </>;
}
