import { ReactNode, useEffect, useRef, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import type { AuthUser } from '../auth';
import BrandAttribution from './BrandAttribution';
import { Icon, iconPaths, NavIcon } from './Icons';

export const NAV_ITEMS = [
  {to:'/',tab:'dashboard',label:'Overview',icon:'dashboard' as const,end:true},
  {to:'/students',tab:'students',label:'Students',icon:'students' as const},
  {to:'/teachers',tab:'students',label:'Teachers',icon:'users' as const},
  {to:'/classes',tab:'students',label:'Classes & Sections',icon:'classes' as const},
  {to:'/subjects',tab:'subjects',label:'Subjects',icon:'subjects' as const},
  {to:'/syllabus-mapping',tab:'exams',label:'Syllabus mapping',icon:'syllabus' as const},
  {to:'/syllabus',tab:'subjects',label:'Syllabus library',icon:'syllabus' as const},
  {to:'/question-bank',tab:'exams',label:'Question Bank',icon:'exams' as const},
  {to:'/layouts',tab:'layouts',label:'OMR layouts',icon:'layouts' as const},
  {to:'/exams/history',tab:'students',label:'Old exams & marks',icon:'exams' as const},
  {to:'/exams',tab:'exams',label:'Exams',icon:'exams' as const},
  {to:'/analytics',tab:'reports',label:'Analytics',icon:'reports' as const},
  {to:'/settings',tab:'settings',label:'Settings',icon:'settings' as const},
  {to:'/users',tab:'users',label:'Users',icon:'users' as const},
];
function sectionName(path:string){
  if(path.startsWith('/exams/create'))return 'Create exam';
  if(path.startsWith('/exams/templates'))return 'Exam templates';
  if(path==='/evaluation'||path.startsWith('/exams/evaluation'))return 'Evaluation';
  if(/^\/exams\/\d+\/scorecards\/\d+/.test(path))return 'Student scorecard';
  if(/^\/exams\/\d+\/results/.test(path))return 'Exam results';
  if(/^\/exams\/\d+/.test(path))return 'Exam details';
  if(/^\/students\/\d+/.test(path))return 'Student profile';
  if(path.startsWith('/layouts/studio'))return 'A4 OMR Studio';
  if(path.startsWith('/layouts/pdf-import'))return 'PDF layout import';
  if(/^\/layouts\/\d+/.test(path))return 'Layout details';
  if(path.startsWith('/analytics/settings'))return 'Analytics Settings';
  if(path.startsWith('/analytics/print'))return 'Analytics Report';
  if(path.startsWith('/analytics/reports'))return 'Reports';
  if(path.startsWith('/analytics/students'))return 'Student Analytics';
  if(path.startsWith('/analytics/cumulative'))return 'Cumulative Analytics';
  if(path.startsWith('/analytics/academic'))return 'Academic Analytics';
  if(path.startsWith('/analytics/interventions'))return 'Interventions';
  if(path.startsWith('/analytics/generate'))return 'Generate Diagnostic';
  if(path.startsWith('/analytics'))return 'Analytics';
  if(path==='/settings/update-history')return 'Update History';
  if(path==='/settings/sync')return 'Sync';
  return NAV_ITEMS.find(item=>item.to===path)?.label||'Workspace';
}
export default function WorkspaceShell({user,logoSrc,onProfile,onLogout,children}:{user:AuthUser;logoSrc:string;onProfile:()=>void;onLogout:()=>void;children:ReactNode}){
  const location=useLocation(),header=useRef<HTMLElement>(null),main=useRef<HTMLElement>(null);
  const [menu,setMenu]=useState(''),[mobileOpen,setMobileOpen]=useState(false);
  const can=(tab:string,action='view')=>(user.permissions?.[tab]||[]).includes(action);
  const isTeacher=user.role==='teacher';
  const displayName=user.display_name||user.username;
  const initials=displayName.trim().split(/\s+/).map(part=>part[0]).slice(0,2).join('').toUpperCase();
  useEffect(()=>{setMenu('');setMobileOpen(false);main.current?.scrollTo({top:0});},[location.pathname]);
  useEffect(()=>{
    const close=(event:PointerEvent)=>{if(!header.current?.contains(event.target as Node))setMenu('');};
    const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'){setMenu('');setMobileOpen(false);}};
    document.addEventListener('pointerdown',close);window.addEventListener('keydown',escape);
    return()=>{document.removeEventListener('pointerdown',close);window.removeEventListener('keydown',escape);};
  },[]);
  type MenuItem={to:string;label:string;tab:string;action?:string};
  function dropdown(label:string,icon:keyof typeof iconPaths,items:MenuItem[]){
    const visible=items.filter(item=>can(item.tab,item.action));if(!visible.length)return null;
    const active=visible.some(item=>location.pathname===item.to||location.pathname.startsWith(item.to+'/'));
    const id='navigation-'+label.toLowerCase();
    return <div className={'topnav-dropdown'+(active?' active':'')}><button type="button" aria-expanded={menu===label} aria-controls={id} onClick={()=>setMenu(menu===label?'':label)}><NavIcon name={icon}/><span>{label}</span><Icon path={iconPaths.chevron} size={13}/></button>{menu===label&&<div className="topnav-menu" id={id} aria-label={label+' navigation'}>{visible.map(item=><NavLink key={item.to} to={item.to} end onClick={()=>setMenu('')}>{item.label}<Icon path={iconPaths.arrow} size={14}/></NavLink>)}</div>}</div>;
  }
  return <div className="shell">
    <a className="skip-link" href="#main-content">Skip to content</a>
    <header className="workspace-header no-print" ref={header}>
      <div className="workspace-masthead">
        <div className="workspace-brand">
          <img src={logoSrc} alt="Gyana Vikash English Medium School"/>
          <span className="brand-divider" aria-hidden="true"/>
          <div className="workspace-brand-copy">
            <h1>GV OMR App</h1>
            <BrandAttribution/>
          </div>
        </div>
        <div className="workspace-account"><span className="workspace-edition"><i/>Assessment workspace</span><button type="button" className="header-account" aria-label="Open profile" onClick={onProfile}><span className="user-avatar" aria-hidden="true">{initials}</span><span className="account-name">{displayName}<small>{user.role==='admin'?'Administrator':isTeacher?'Teacher':'Staff account'}</small></span><Icon path={iconPaths.chevron} size={13}/></button><button type="button" className="header-signout" aria-label="Sign out" title="Sign out" onClick={onLogout}><NavIcon name="logout"/></button><button type="button" className="mobile-menu" aria-label="Toggle navigation" aria-expanded={mobileOpen} aria-controls="main-navigation" onClick={()=>setMobileOpen(!mobileOpen)}><Icon path={mobileOpen?iconPaths.close:iconPaths.menu}/></button></div>
      </div>
      <div className={'workspace-nav-row'+(mobileOpen?' mobile-open':'')}><nav className="workspace-nav" id="main-navigation" aria-label="Main navigation">
        {isTeacher&&<NavLink to="/question-bank"><NavIcon name="exams"/><span>Question Bank</span></NavLink>}
        {can('dashboard')&&<NavLink to="/" end><NavIcon name="dashboard"/><span>Overview</span></NavLink>}
        {dropdown('Master','syllabus',[{to:'/students',label:'Students',tab:'students'},{to:'/teachers',label:'Teachers',tab:'students'},{to:'/classes',label:'Classes & Sections',tab:'students'},{to:'/subjects',label:'Subjects',tab:'subjects'},{to:'/layouts',label:'OMR Layouts',tab:'layouts'},{to:'/syllabus',label:'Syllabus library',tab:'subjects'}])}
        {dropdown('Exams','exams',[{to:'/exams',label:'All exams',tab:'exams'},{to:'/exams/create',label:'Create',tab:'exams',action:'edit'},{to:'/exams/history',label:'Old exams & marks',tab:'students'},{to:'/exams/evaluation',label:'Evaluation',tab:'evaluation'},{to:'/exams/templates',label:'Exam templates',tab:'exams'},{to:'/syllabus-mapping',label:'Syllabus mapping',tab:'exams'},{to:'/question-bank',label:'Question Bank',tab:'exams'}])}
        {can('reports')&&dropdown('Analytics','reports',[
          {to:'/analytics',label:'Overview',tab:'reports'},
          {to:'/analytics/reports',label:'Reports',tab:'reports'},
          {to:'/analytics/generate',label:'Generate Diagnostic',tab:'reports'},
          {to:'/analytics/students',label:'Student Analytics',tab:'reports'},
          {to:'/analytics/cumulative',label:'Cumulative',tab:'reports'},
          {to:'/analytics/academic',label:'Academic',tab:'reports'},
          {to:'/analytics/interventions',label:'Interventions',tab:'reports'},
          {to:'/analytics/settings',label:'Analytics Settings',tab:'reports'},
        ])}
        {dropdown('Settings','settings',[{to:'/settings',label:'General settings',tab:'settings'},...(user.role==='admin'?[{to:'/settings/sync',label:'Sync',tab:'settings'}]:[]),{to:'/settings/update-history',label:'Update History',tab:'settings'},{to:'/users',label:'Users',tab:'users'}])}
      </nav><div className="workspace-page-actions"><span className="current-workspace-page">{sectionName(location.pathname)}</span></div></div>
    </header>
    <main className="main" id="main-content" tabIndex={-1} ref={main}><div className="workspace-content">{children}</div></main>
  </div>;
}
