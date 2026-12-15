import {useCallback,useEffect,useState} from 'react';
import {api,authFileUrl} from '../api';
import {useConfirm} from './ConfirmProvider';
import {useUpload,UploadBar} from './TaskProgress';
import {localDateISO} from '../dates';

type OldTest={external_id:string;name:string;exam_date:string;exam_type:string;score:number;max_score:number;syllabus:string;comparison_group:string;subjects:{name:string;score:number;max_score:number;syllabus:string}[]};
type History={state:string;tests:(OldTest&{id:number})[]};
type Preview={state:string;tests:OldTest[];changes:{external_id:string;name:string;status:string}[]};
const blank=()=>({external_id:'',name:'',exam_date:'',exam_type:'Other',score:'',max_score:'',syllabus:'',comparison_group:''});

export default function HistoricalTests({studentId,editable,deletable,onChanged}:{studentId:number;editable:boolean;deletable:boolean;onChanged:()=>Promise<void>}){
  const [data,setData]=useState<History|null>(null),[preview,setPreview]=useState<Preview|null>(null),[replace,setReplace]=useState(false);
  const [form,setForm]=useState(blank),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const upload=useUpload(),confirm=useConfirm();
  const url=`/api/students/${studentId}/historical-tests`;
  const load=useCallback(async()=>setData(await api.get<History>(url)),[url]);
  useEffect(()=>{let cancelled=false;api.get<History>(url).then(d=>{if(!cancelled)setData(d);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[url]);
  async function save(batch:Preview,allowReplace=false){
    setBusy(true);setError('');setNotice('');
    try{
      const result=await api.post<{created:number;updated:number;unchanged:number}>(url+'/import',{state:batch.state,tests:batch.tests,replace_existing:allowReplace});
      setNotice(`${result.created} tests added · ${result.updated} replaced · ${result.unchanged} unchanged`);
      setPreview(null);setReplace(false);setForm(blank());await load();await onChanged();
    }catch(e){setError(e instanceof Error?e.message:'Could not import marks');}finally{setBusy(false);}
  }
  return <div className="historical-tests">
    <div className="card"><h3>Previous tests & imported marks</h3><p>Add a student's older test totals, optional subject marks and test syllabus. These remain separate from OMR exam results and never alter ranks, answer keys or scores.</p><p className="muted">Marks alone cannot establish question accuracy, attempt rate or topic mastery. Syllabus notes describe what was tested; they are not question mappings.</p>
      {error&&<p className="error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    </div>
    {editable&&<div className="card no-print"><h3>Import CSV or Excel</h3><a className="button secondary" href={authFileUrl(url+'/template.xlsx')}>Download marks template</a>
      <p>Use one row per test, or repeat its Test ID for each subject with the same test totals. Date: YYYY-MM-DD. Maximum 500 rows / 2 MB. Use a stable Test ID to prevent duplicates.</p>
      <label>CSV / XLSX file<input type="file" accept=".csv,.xlsx" disabled={busy} onChange={async e=>{
        const file=e.target.files?.[0];e.target.value='';setPreview(null);setReplace(false);setError('');setNotice('');if(!file)return;
        if(file.size>2*1024*1024){setError('Choose a file up to 2 MB');return;}
        setBusy(true);try{const body=new FormData();body.append('file',file);setPreview(await upload.send<Preview>(url+'/preview',body));}
        catch(err){setError(err instanceof Error?err.message:'Could not preview');}finally{setBusy(false);}
      }}/></label><UploadBar progress={upload.progress} label="Uploading marks" processing="Validating tests and subject totals…"/>
      {preview&&<><div className="syllabus-table"><table><thead><tr><th>Test ID</th><th>Test</th><th>Action</th></tr></thead><tbody>{preview.changes.map(c=><tr key={c.external_id}><td>{c.external_id}</td><td>{c.name}</td><td>{c.status==='replace'?'Replacement needs approval':c.status}</td></tr>)}</tbody></table></div>
        {preview.changes.some(c=>c.status==='replace')&&<label className="inline-check"><input type="checkbox" checked={replace} onChange={e=>setReplace(e.target.checked)}/>Replace the existing imported marks for matching Test IDs. OMR results stay unchanged.</label>}
        <div className="row-actions"><button disabled={busy||preview.changes.some(c=>c.status==='replace')&&!replace} onClick={()=>void save(preview,replace)}>Confirm import ({preview.tests.length} tests)</button><button className="secondary" disabled={busy} onClick={()=>setPreview(null)}>Cancel preview</button></div></>}
    </div>}
    {editable&&data&&<details className="card no-print"><summary>Add one previous test without a file</summary><form onSubmit={e=>{e.preventDefault();void save({state:data.state,changes:[],tests:[{...form,score:Number(form.score),max_score:Number(form.max_score),subjects:[]}]});}}>
      <div className="syllabus-form">{(['external_id','name','exam_date','exam_type','score','max_score'] as const).map(key=><label key={key}>{({external_id:'Test ID',name:'Test name',exam_date:'Test date',exam_type:'Test type',score:'Marks obtained',max_score:'Maximum marks'})[key]}<input required maxLength={key==='name'?200:100} type={key==='exam_date'?'date':key==='score'||key==='max_score'?'number':'text'} step="any" max={key==='exam_date'?localDateISO():undefined} min={key==='max_score'?'0.01':undefined} value={form[key]} disabled={busy} onChange={e=>setForm({...form,[key]:e.target.value})}/></label>)}</div>
      <label>Test syllabus / chapters / topics<textarea maxLength={6000} value={form.syllabus} onChange={e=>setForm({...form,syllabus:e.target.value})} placeholder="For example: Physics — Mechanics; Chemistry — Atomic Structure"/></label>
      <label>Comparable paper group (optional)<input maxLength={150} value={form.comparison_group} onChange={e=>setForm({...form,comparison_group:e.target.value})} placeholder="Same test format, marking and syllabus"/></label><p className="muted">Historical trends group only identical labels, test types, totals and syllabus notes. These are reported trends, not difficulty-adjusted comparisons.</p><button disabled={busy}>Add previous test</button>
    </form></details>}
    <div className="card syllabus-table"><h3>Saved historical evidence ({data?.tests.length??0})</h3><table><thead><tr><th>Test / date</th><th>Marks</th><th>Syllabus & subject detail</th><th>Action</th></tr></thead><tbody>{data?.tests.map(t=><tr key={t.id}><td>{t.name}<small>{t.external_id} · {t.exam_date} · {t.exam_type}</small></td><td>{t.score}/{t.max_score}<small>{(100*t.score/t.max_score).toFixed(1)}% · Imported</small></td><td><p>{t.syllabus||'Syllabus not supplied'}</p>{t.subjects.map(s=><p key={s.name}>{s.name}: {s.score}/{s.max_score} ({(100*s.score/s.max_score).toFixed(1)}% of subject maximum){s.syllabus?` · ${s.syllabus}`:''}</p>)}</td><td>{deletable&&<button className="secondary" disabled={busy} onClick={async()=>{
      if(!await confirm({title:'Remove imported test',message:`Remove imported marks for ${t.name}? OMR exam results are unaffected.`,confirmLabel:'Remove imported test'}))return;
      setBusy(true);setError('');try{await api.del(url+'/'+t.id);setPreview(null);await load();await onChanged();}catch(e){setError(e instanceof Error?e.message:'Could not remove');}finally{setBusy(false);}
    }}>Remove</button>}</td></tr>)}</tbody></table>{data&&!data.tests.length&&<p>No historical marks imported yet.</p>}</div>
  </div>;
}
