import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api,authFileUrl} from '../api';
import {useAuth} from '../auth';
import {useUpload,UploadBar} from '../components/TaskProgress';
import {localDateISO} from '../dates';

type OldExam={test_id:string;name:string;exam_date:string;max_score:number;students:number};
type Preview={state:string;valid:boolean;errors:string[];marks:unknown[];matches:{student_id:number;roll_no:string;name:string;score:number;max_score:number;action:string}[]};
const blank=()=>({external_id:'',name:'',exam_date:'',exam_type:'Other',max_score:720,syllabus:'',comparison_group:''});
export default function OldExams(){
 const {user}=useAuth();const editable=(user?.permissions?.students??[]).includes('edit');
 const [rows,setRows]=useState<OldExam[]>([]),[form,setForm]=useState(blank),[preview,setPreview]=useState<Preview|null>(null),[replace,setReplace]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const upload=useUpload();
 const load=()=>api.get<OldExam[]>('/api/historical-exams').then(setRows);
 useEffect(()=>{load().catch(e=>setError(e.message));},[]);
 const change=(next:typeof form)=>{setForm(next);setPreview(null);setReplace(false);setNotice('');};
 async function save(){if(!preview)return;setBusy(true);setError('');try{
  const result=await api.post<{created:number;updated:number;unchanged:number}>('/api/historical-exams/import',{state:preview.state,marks:preview.marks,replace_existing:replace});
  setNotice(`${result.created} student marks added · ${result.updated} replaced · ${result.unchanged} unchanged. Open a student's profile to see Previous tests & imported marks.`);setPreview(null);setReplace(false);await load();
 }catch(e){setError(e instanceof Error?e.message:'Could not save marks');}finally{setBusy(false);}}
 return <><div className="page-title"><h2>Old exams & marks</h2><p>Record tests conducted before OMR was introduced and link their marks to current students.</p></div>
 {error&&<p className="error" role="alert">{error}</p>}{notice&&<p className="card" role="status">{notice}</p>}
 {editable&&<form className="card" onSubmit={async e=>{e.preventDefault();const input=e.currentTarget.elements.namedItem('marksFile') as HTMLInputElement;const file=input.files?.[0];if(!file)return;setBusy(true);setError('');setNotice('');setPreview(null);setReplace(false);try{
  const body=new FormData();body.append('details',JSON.stringify(form));body.append('file',file);setPreview(await upload.send<Preview>('/api/historical-exams/preview',body));
 }catch(err){setError(err instanceof Error?err.message:'Could not preview marks');}finally{setBusy(false);}}}>
 <h3>1. Enter old exam details</h3><div className="row">
 <label>Old Test ID<input required maxLength={100} disabled={busy} value={form.external_id} onChange={e=>change({...form,external_id:e.target.value})} placeholder="OLD-NEET-2023-01"/></label>
 <label>Exam name<input required maxLength={200} disabled={busy} value={form.name} onChange={e=>change({...form,name:e.target.value})}/></label>
 <label>Exam date<input required type="date" min="1900-01-01" max={localDateISO()} disabled={busy} value={form.exam_date} onChange={e=>change({...form,exam_date:e.target.value})}/></label>
 <label>Exam type<select disabled={busy} value={form.exam_type} onChange={e=>change({...form,exam_type:e.target.value})}>{['Other','Unit Test','Term','Annual','NEET Mock','JEE Mock','Custom'].map(v=><option key={v}>{v}</option>)}</select></label>
 <label>Maximum marks<input required type="number" step="any" min="0.001" max="1000000" disabled={busy} value={form.max_score} onChange={e=>change({...form,max_score:Number(e.target.value)})}/></label></div>
 <div className="row"><label>Test syllabus / chapters (optional)<textarea maxLength={6000} disabled={busy} value={form.syllabus} onChange={e=>change({...form,syllabus:e.target.value})}/></label><label>Comparison group (optional)<input maxLength={150} disabled={busy} value={form.comparison_group} onChange={e=>change({...form,comparison_group:e.target.value})} placeholder="Class 11, batch 2023-24"/></label></div>
 <h3>2. Upload student marks</h3><a className="button secondary" href={authFileUrl('/api/historical-exams/template.xlsx')}>Download old-exam marks template</a>
 <p>Required columns: <strong>Roll No</strong>, <strong>Score</strong>. Optional: Student name, Subject, Subject score, Subject max, Syllabus. Enter the current student's roll exactly, keeping leading zeros. Use one row per student for total marks only. For subject detail, repeat the roll and total Score on each subject row.</p>
 <p>Excel: fill the Data sheet. CSV: UTF-8. Maximum 500 rows / 2 MB. Use values, not formulas. Maximum marks and exam details come from the fields above.</p>
 <div className="row"><label>Marks file<input name="marksFile" required type="file" accept=".csv,.xlsx" disabled={busy} onChange={()=>{setPreview(null);setReplace(false);}}/></label><button type="submit" disabled={busy}>Preview student matches</button></div>
 <UploadBar progress={upload.progress} label="Uploading old exam marks" processing="Checking student matches and marks…"/>
 </form>}
 {preview&&<section className="card"><h3>3. Review and confirm</h3>{preview.errors.map((v,i)=><p className="error" key={i}>{v}</p>)}
 <div className="syllabus-table"><table><thead><tr><th>Current roll</th><th>Existing student</th><th>Marks</th><th>Action</th></tr></thead><tbody>{preview.matches.map(m=><tr key={m.student_id}><td>{m.roll_no}</td><td><Link to={`/students/${m.student_id}`}>{m.name}</Link></td><td>{m.score} / {m.max_score}</td><td>{m.action==='replace'?'Replacement needs approval':m.action}</td></tr>)}</tbody></table></div>
 {preview.matches.some(m=>m.action==='replace')&&<label className="inline-check"><input type="checkbox" disabled={busy} checked={replace} onChange={e=>setReplace(e.target.checked)}/>Replace existing imported marks for these students and this Old Test ID.</label>}
 <div className="row-actions"><button disabled={busy||!preview.valid||(preview.matches.some(m=>m.action==='replace')&&!replace)} onClick={()=>void save()}>Confirm import ({preview.matches.length} students)</button><button className="secondary" disabled={busy} onClick={()=>setPreview(null)}>Cancel preview</button></div></section>}
 <section className="card"><h3>Recorded old exams</h3><p>Imported marks appear in each existing student's history and performance report. OMR results stay unchanged. Summary marks do not establish question accuracy or topic mastery; the syllabus field records what the test covered.</p>
 {!rows.length?<p>No old exams have been recorded yet.</p>:<div className="syllabus-table"><table><thead><tr><th>Old Test ID</th><th>Exam</th><th>Date</th><th>Maximum</th><th>Students</th></tr></thead><tbody>{rows.map((r,i)=><tr key={i}><td>{r.test_id}</td><td>{r.name}</td><td>{r.exam_date}</td><td>{r.max_score}</td><td>{r.students}</td></tr>)}</tbody></table></div>}</section>
 </>;
}
