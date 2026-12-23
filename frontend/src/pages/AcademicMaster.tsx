import {useSearchParams} from 'react-router-dom';
import {useAuth} from '../auth';
import Classes from './Classes';
import Subjects from './Subjects';
import StudioWorkspace from './StudioWorkspace';
export default function AcademicMaster(){
 const {user}=useAuth(),[params,setParams]=useSearchParams();
 const tabs=[...((user?.permissions?.students||[]).includes('view')?[['classes','Classes and sections']]:[]),...((user?.permissions?.subjects||[]).includes('view')?[['subjects','Subjects']]:[]),...(user?.role==='admin'?[['organization','Sessions, boards and campuses']]:[])];
 const selected=tabs.some(([key])=>key===params.get('tab'))?params.get('tab'):tabs[0]?.[0];
 return <><div className="academic-frame-heading"><div><h2>Academic</h2><p>Manage classes, sections, subjects, sessions, boards and campuses.</p></div></div><nav className="tabs role-page-tabs" aria-label="Academic master sections">{tabs.map(([key,label])=><button type="button" key={key} className={selected===key?'active':''} onClick={()=>setParams({tab:key})}>{label}</button>)}</nav>{selected==='classes'?<Classes/>:selected==='subjects'?<Subjects/>:selected==='organization'?<StudioWorkspace master/>:<p>No academic master access is assigned to this account.</p>}</>;
}
