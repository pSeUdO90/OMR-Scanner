import {ReactNode,useEffect,useRef,useState} from 'react';
import {NavLink,useLocation,useNavigate} from 'react-router-dom';
import type {AuthUser} from '../auth';
import {Icon,iconPaths,NavIcon} from './Icons';
import {showToast} from './ToastProvider';
import './academicNavigation.css';
import {OMR_MENU_ASSETS} from '../omrMenuAssets';
import {useAppVersion} from './BrandAttribution';
type Item={to:string;label:string;tab?:string;action?:string;staff?:boolean;admin?:boolean};
type Group={label:string;icon:keyof typeof iconPaths;items:Item[]};
export const NAV_ITEMS=[{to:'/question-bank',tab:'question_bank',label:'Question Bank'},{to:'/students',tab:'students',label:'Students'},{to:'/exams',tab:'exams',label:'Exams'},{to:'/analytics',tab:'reports',label:'Analytics'}];
export const ACADEMIC_MENU_GROUPS:Group[]=[
 {label:'OMR Studio',icon:'scan',items:[
  {to:'/exams',label:'Exams',tab:'exams'},
  {to:'/exams/evaluation',label:'Evaluation',tab:'evaluation'},{to:'/syllabus-mapping',label:'Exam syllabus mapping',tab:'exams'},{to:'/layouts',label:'OMR layouts',tab:'layouts'},

  {to:'/exams/history',label:'Old exams and marks',tab:'students'},{to:'/analytics',label:'Analytics overview',tab:'reports'},




  ]},
 {label:'Syllabus Studio',icon:'syllabus',items:[
  {to:'/studio/syllabus',label:'Syllabus progress',admin:true},
  {to:'/studio/entry',label:'Daily progress',staff:true},
  {to:'/studio/collector',label:'Question mapping',staff:true},{to:'/studio/activity',label:'Activity and submissions',staff:true},
  {to:'/studio/settings',label:'Import, reports and backup',admin:true}]},
 {label:'Question Bank',icon:'subjects',items:[{to:'/question-bank',label:'Question bank',staff:true}]},
 {label:'Master',icon:'classes',items:[
  {to:'/students',label:'Students',tab:'students'},{to:'/teachers',label:'Teachers',tab:'students'},
  {to:'/student-profiles',label:'Student profiles',staff:true},{to:'/teacher-profile',label:'My teacher profile',staff:true},

  {to:'/syllabus',label:'Syllabus library',tab:'subjects'},
  {to:'/exams/templates',label:'Exam templates',tab:'exams'},{to:'/master/academic',label:'Academic',staff:true},
  {to:'/master/allocations',label:'Subject and teacher allocations',admin:true},{to:'/master/timings',label:'Campus timings and periods',admin:true}]},
 {label:'Accounts',icon:'users',items:[{to:'/accounts/students',label:'Student accounts',tab:'users'},{to:'/accounts/teachers',label:'Teacher accounts',tab:'users'},{to:'/users',label:'Staff and administrators',tab:'users'}]},
 {label:'Settings',icon:'settings',items:[{to:'/settings',label:'General settings',tab:'settings'},{to:'/settings/factory-reset',label:'Factory reset',admin:true},{to:'/settings/user-roles',label:'User roles',admin:true},{to:'/settings/backup-restore',label:'Backup & Restore',admin:true},{to:'/settings/update-history',label:'Version history',tab:'settings'}]}
];
export function academicMenuAllowed(item:Item,user:AuthUser){if(item.to==='/settings/factory-reset'&&(user.id!==1||typeof location==='undefined'||location.hostname!=='academic.jeeneetprep.in'))return false;if(user.hidden_menus?.includes(item.to))return false;if(item.to==='/student-profiles')return user.role==='admin'||user.role==='teacher';if(item.to==='/teacher-profile')return user.role==='teacher';if(item.to==='/master/academic')return user.role==='admin'||['students','subjects'].some(tab=>(user.permissions?.[tab]||[]).includes('view'));return item.admin?user.role==='admin':item.staff?(user.role==='admin'||user.role==='teacher'||(item.to==='/question-bank'&&(user.permissions?.exams||[]).includes('view'))):(user.permissions?.[item.tab||'']||[]).includes(item.action||'view');}
export default function WorkspaceShell({user,logoSrc,onProfile,onLogout,children}:{user:AuthUser;logoSrc:string;onProfile:()=>void;onLogout:()=>void;children:ReactNode}){
 const version=useAppVersion();
 const location=useLocation(),navigate=useNavigate(),main=useRef<HTMLElement>(null);const [open,setOpen]=useState<Record<string,boolean>>({'OMR Studio':true});const [mobile,setMobile]=useState(false);
 const can=(item:Item)=>academicMenuAllowed(item,user);
 const groups=ACADEMIC_MENU_GROUPS.map(g=>({...g,items:g.items.filter(can)})).filter(g=>g.items.length||(g.label==='OMR Studio'&&(user.permissions?.dashboard||[]).includes('view')));
 const active=groups.flatMap(g=>g.items.map(i=>({...i,group:g.label}))).sort((a,b)=>b.to.length-a.to.length).find(i=>location.pathname===i.to||(i.to!=='/'&&location.pathname.startsWith(i.to+'/')))||(['/','/omr-studio'].includes(location.pathname)?{to:'/omr-studio',label:'Overview',group:'OMR Studio'}:undefined)||(location.pathname==='/studio/overview'?{to:'/studio/overview',label:'Overview',group:'Syllabus Studio'}:undefined);
 useEffect(()=>{if(active)setOpen({[active.group]:true});setMobile(false);main.current?.scrollTo({top:0});},[location.pathname,active?.group]);
 const name=user.display_name||user.username,initials=name.trim().split(/\s+/).map(x=>x[0]).slice(0,2).join('').toUpperCase();
 async function follow(event:React.MouseEvent<HTMLAnchorElement>,to:string){if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.button!==0)return;const flush=(window as Window&{academicStudioBeforeNavigate?:()=>Promise<void>}).academicStudioBeforeNavigate;if(!flush)return;event.preventDefault();try{await flush();navigate(to);}catch(e){showToast('error',e instanceof Error?e.message:'Wait for your changes to finish saving.');}}
 return <div className={'shell academic-shell'+(mobile?' academic-menu-open':'')}><a className="skip-link" href="#main-content">Skip to content</a>
 <aside className="academic-sidebar no-print"><NavLink className="academic-sidebar-brand" to="/" onClick={e=>void follow(e,'/')}><img src={logoSrc} alt="Institution logo"/><span>Academic Studio</span></NavLink>
 <nav id="academic-navigation" aria-label="Main navigation" className="academic-sidebar-navigation">{groups.map(group=>{
 const items=open[group.label]&&<div className="academic-group-items" role="group" aria-label={group.label+' submenu'}>{group.items.map(item=><NavLink to={item.to} end key={item.to} onClick={e=>void follow(e,item.to)}>{OMR_MENU_ASSETS[item.to]&&<img className="academic-submenu-icon" src={'/menu-icons/'+OMR_MENU_ASSETS[item.to].file} alt="" width="18" height="18"/>}<span>{item.label}</span></NavLink>)}</div>;
 const current=active?.group===group.label?' current':'';
 const landing=group.label==='Syllabus Studio'?(user.role==='admin'?'/studio/overview':'/studio/teacherdashboard'):'/omr-studio';
 return <section className="academic-nav-group" key={group.label}>{group.label==='Question Bank'?<NavLink to="/question-bank" className={'academic-group-toggle academic-direct-link'+current} onClick={e=>void follow(e,'/question-bank')}><NavIcon name={group.icon}/><span>Question Bank</span></NavLink>:<>{['OMR Studio','Syllabus Studio'].includes(group.label)?<div className="academic-omr-heading"><NavLink to={landing} className={'academic-group-toggle academic-direct-link'+current} onClick={e=>{setOpen({[group.label]:true});setMobile(false);void follow(e,landing);}}><NavIcon name={group.icon}/><span>{group.label}</span></NavLink><button type="button" className="academic-omr-chevron" aria-label={'Toggle '+group.label+' submenu'} aria-expanded={!!open[group.label]} onClick={()=>setOpen(value=>({...value,[group.label]:!value[group.label]}))}><span className={'academic-chevron'+(open[group.label]?' expanded':'')}><Icon path={iconPaths.chevron} size={14}/></span></button></div>:<button type="button" className={'academic-group-toggle'+current} aria-expanded={!!open[group.label]} onClick={()=>setOpen(value=>({[group.label]:!value[group.label]}))}><NavIcon name={group.icon}/><span>{group.label}</span><span className={'academic-chevron'+(open[group.label]?' expanded':'')}><Icon path={iconPaths.chevron} size={14}/></span></button>}{items}</>}</section>;
 })}</nav>
 <div className="academic-sidebar-footer"><span className="academic-shared-dot"/>One academic workspace{version&&<span className="academic-footer-version">v{version}</span>}</div></aside>
 {mobile&&<button className="academic-menu-backdrop" aria-label="Close navigation" onClick={()=>setMobile(false)}/>}
 <div className="academic-body"><header className="workspace-header no-print"><div className="academic-topbar"><div className="academic-page-context"><button className="academic-mobile-toggle" type="button" aria-label="Toggle navigation" aria-expanded={mobile} aria-controls="academic-navigation" onClick={()=>setMobile(!mobile)}><Icon path={iconPaths.menu}/></button><span>{active?.group||'OMR Studio'}<strong>{active?.label||'Workspace'}</strong></span></div><div className="workspace-account"><button type="button" className="header-account" aria-label="Open profile" onClick={onProfile}><span className="user-avatar">{initials}</span><span className="account-name">{name}<small>{user.role==='admin'?'Administrator':user.role==='teacher'?'Teacher':'Staff'}</small></span></button><button type="button" className="header-signout" aria-label="Sign out" title="Sign out" onClick={onLogout}><NavIcon name="logout"/><span>Sign out</span></button></div></div></header><main className="main" id="main-content" tabIndex={-1} ref={main}><div className="workspace-content">{children}</div></main></div></div>;
}
