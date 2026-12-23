export type SyncProgressData={phase:string;error?:string;complete?:boolean;overall_percent?:number;overall_bytes_done?:number;overall_bytes_total?:number;overall_files_done?:number;overall_files_total?:number;bytes_per_second?:number;eta_seconds?:number|null;group?:string;file?:number;files?:number;bytes?:number;total_bytes?:number;groups?:{id:string;label:string;percent:number;status:string;files_done:number;files_total:number}[]};
const mb=(n=0)=>(n/1e6).toFixed(1);
export default function SyncProgressPanel({value}:{value:SyncProgressData}){
 const percent=value.overall_percent??0;
 return <section className="card tagging-sync" aria-live="polite"><h3>Synchronization progress</h3><div className="row-actions"><strong>{value.phase}</strong><span>{percent}%</span></div><progress aria-label="Overall synchronization progress" max={100} value={percent} style={{width:'100%',height:14}}/>
 <p>{mb(value.overall_bytes_done)} / {mb(value.overall_bytes_total)} MB verified · {value.overall_files_done||0} / {value.overall_files_total||0} files</p>
 {!!value.bytes_per_second&&<p className="muted">{mb(value.bytes_per_second)} MB/s{value.eta_seconds!=null?' · About '+Math.max(1,Math.ceil(value.eta_seconds/60))+' min remaining':''}</p>}
 {value.group&&<p className="muted">{value.group}{value.file!=null?' · File '+value.file+' / '+value.files:''}</p>}
 {!!value.total_bytes&&<progress aria-label="Current file transfer" max={value.total_bytes} value={value.bytes||0} style={{width:'100%'}}/>}
 {value.groups?.map(group=><div key={group.id} style={{marginTop:12}}><div className="row-actions"><span>{group.label}</span><small>{group.status} · {group.files_done}/{group.files_total} files</small></div><progress aria-label={group.label+' sync progress'} max={100} value={group.percent} style={{width:'100%',height:7}}/></div>)}
 {value.error&&<p className="error" role="alert">{value.error}</p>}
 <p className="muted">Verified existing files are reused. Records are applied after transfer checks and a receiving backup.</p></section>;
}
