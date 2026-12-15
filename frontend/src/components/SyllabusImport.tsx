import {useState} from 'react';
import {authFileUrl} from '../api';
import type {ImportPreview} from '../syllabus';
import { UploadBar, useUpload } from './TaskProgress';

export default function SyllabusImport({endpoint,template,onImported,disabled=false,help}:{endpoint:string;template:string;onImported:()=>void;disabled?:boolean;help?:string}){
  const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<ImportPreview|null>(null),[committing,setCommitting]=useState(false),[error,setError]=useState('');
  const upload = useUpload();
  const busy = Boolean(upload.progress);
  async function run(commit:boolean){
    if(!file||busy)return;setCommitting(commit);setError('');
    try{const data=new FormData();data.append('file',file);const result=await upload.send<ImportPreview>(`${endpoint}${endpoint.includes('?')?'&':'?'}preview=${!commit}`,data);setPreview(result);if(result.imported){onImported();setFile(null);}}
    catch(e){setError(e instanceof Error?e.message:'Import failed');setPreview(null);}
  }
  return <details className="card"><summary>Import or export Excel / CSV</summary><p>{help}</p><p>Download the Excel template. You can also save its first sheet as CSV. Review the preview before importing; invalid rows are not partially saved.</p>
    <a className="btn secondary" href={authFileUrl(template)}>Download Excel template / current data</a>
    <label>CSV or XLSX file<input type="file" accept=".csv,.xlsx" disabled={disabled||busy} onChange={e=>{setFile(e.target.files?.[0]||null);setPreview(null);setError('');}}/></label>
    <div className="row-actions"><button type="button" disabled={disabled||busy||!file} onClick={()=>void run(false)}>Preview import</button><button type="button" disabled={disabled||busy||!file||!preview?.valid||preview.imported} onClick={()=>void run(true)}>Import reviewed rows</button></div>
    <UploadBar progress={upload.progress} label="Uploading import file" processing={committing ? "Importing reviewed rows…" : "Validating import rows…"} />
    {preview&&<p role="status">{preview.rows} rows · {preview.new_concepts!==undefined?`${preview.new_concepts} new concepts`:`${preview.mapped} mapped questions · ${preview.linked} linked questions`}{preview.imported?' · Imported':preview.valid?' · Ready to import':' · Fix the errors below'}</p>}
    {preview?.errors.length? <ul className="error">{preview.errors.slice(0,40).map((e,i)=><li key={i}>{e.row?`Row ${e.row}: `:''}{e.message}</li>)}</ul>:null}
    {error&&<p className="error" role="alert">{error}</p>}
  </details>;
}
