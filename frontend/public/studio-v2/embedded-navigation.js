(()=>{
 const params=new URLSearchParams(location.search);if(params.get('embedded')!=='1')return;
 document.body.classList.add('academic-embedded');
 const style=document.createElement('style');style.textContent='body.academic-embedded{display:block!important;grid-template-columns:none!important;background:transparent!important}body.academic-embedded>aside,body.academic-embedded>main>header,.academic-embedded .footer-note{display:none!important}body.academic-embedded>main{width:100%!important;margin:0!important;min-height:100vh!important}.academic-embedded #app{padding:8px 4px!important}.academic-embedded .heading h1{font-size:25px}';document.head.append(style);
 window.academicRequestedView=params.get('view')||'overview';
 let requested=params.get('view')||'overview',focus=params.get('focus')||'',applied=false,lastView='',lastMode='';
 const allowed=new Set(['overview','syllabus','teacherdashboard','entry','activity','collector','master','settings']);
 const before=render;
 render=function(){
  if(studioAuthenticated&&!applied&&allowed.has(requested)){view=requested;applied=true;}
  if(studioAuthenticated&&typeof studioDataReadyForView==='function'&&!studioDataReadyForView(view)){showStudioViewLoading(view);return;}
  before();if(!studioAuthenticated)return;
  if(view==='master'){
   document.querySelector('#masterClass')?.closest('.panel')?.setAttribute('hidden','');document.querySelector('#masterSubject')?.closest('.panel')?.setAttribute('hidden','');
   const sectionForm=document.querySelector('#masterSection');if(sectionForm){sectionForm.setAttribute('hidden','');const card=sectionForm.closest('.panel');card.querySelector('h2').textContent='Section boards and campuses';card.querySelectorAll('[data-master-delete],[data-master-edit]').forEach(x=>x.setAttribute('hidden',''));}
   if(focus==='allocations'){document.querySelectorAll('#app>.panel,#app .master-grid').forEach(x=>{if(!x.classList.contains('mapping-panel'))x.setAttribute('hidden','');});}
   else document.querySelector('.mapping-panel')?.setAttribute('hidden','');
  }
  if(view==='settings'){
   const timing=document.querySelector('#campusTiming0')?.closest('section');
   if(focus==='timings'){document.querySelectorAll('#app>.panel,#app>.settings-grid,#app>.notice').forEach(x=>{if(x!==timing)x.setAttribute('hidden','');});}
   else timing?.setAttribute('hidden','');
  }
  if(view!==lastView){lastView=view;parent.postMessage({type:'academic-studio-view',view},location.origin);}
  if(workspaceRole!==lastMode){lastMode=workspaceRole;parent.postMessage({type:'academic-studio-mode-state',mode:workspaceRole},location.origin);}
 };
 window.academicStudioFlush=async()=>{if(accountRole!=='admin'||!cloudLoaded)return;clearTimeout(cloudTimer);const start=Date.now();while(cloudSaving){if(Date.now()-start>60000)throw Error('Changes are still saving. Try navigation again shortly.');await new Promise(r=>setTimeout(r,100));}await flushCloud();if(cloudBlocked)throw Error('Your changes could not save. Back up the workspace before leaving.');};
 window.addEventListener('message',async event=>{if(event.origin!==location.origin||event.source!==parent||event.data?.type!=='academic-studio-navigate'||!allowed.has(event.data.view))return;await window.academicStudioFlush();requested=event.data.view;window.academicRequestedView=requested;focus=event.data.focus||'';if(accountRole==='admin'&&['overview','syllabus','master','settings'].includes(requested)){workspaceRole='admin';document.body.classList.remove('teacher-workspace');}applied=false;render();});
 window.addEventListener('message',async event=>{if(event.origin!==location.origin||event.source!==parent||event.data?.type!=='academic-studio-mode'||accountRole!=='admin'||!['admin','teacher'].includes(event.data.mode))return;await window.academicStudioFlush();setWorkspaceRole(event.data.mode);});
 render();
})();
