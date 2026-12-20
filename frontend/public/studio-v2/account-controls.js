async function logoutStudio(){
  const button=$('#studioLogout');if(button)button.disabled=true;
  try{
    if(accountRole==='admin'){await fetch('/api/admin?action=logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})}
    else{const response=await fetch('/api/omr?action=bootstrap'),data=await response.json();if(response.ok&&data.ok)await fetch('/api/omr?action=logout',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':data.csrf},body:'{}'})}
    omrIdentity=null;session=null;accountRole=null;nativeCollectorController=null;nativeCollectorRoot=null;lockStudio();location.reload();
  }catch{toast('Logout could not complete. Please retry.');if(button)button.disabled=false}
}
const roleSwitchBeforeAccount=setWorkspaceRole;
setWorkspaceRole=function(role){if(accountRole!=='admin'&&role==='admin')return toast('Administrator access is required.');if(accountRole==='admin'&&role==='teacher'){session=state.teachers.find(t=>t.source==='gv-omr'&&t.sections.length)||state.teachers.find(t=>t.source==='gv-omr');workspaceRole='teacher';document.body.classList.add('teacher-workspace');go('teacherdashboard');return}roleSwitchBeforeAccount(role)};
const renderBeforeAccountControls=render;
render=function(){
  if(studioAuthenticated&&accountRole!=='admin'&&!['entry','activity','detail','teacherdashboard','collector'].includes(view))view='teacherdashboard';
  renderBeforeAccountControls();
  const bar=document.querySelector('header .header-right');if(bar&&!$('#studioLogout')){const button=document.createElement('button');button.id='studioLogout';button.textContent='Logout';button.onclick=logoutStudio;bar.append(button)}
  if(bar){let identity=$('#headerUserName');if(!identity){identity=document.createElement('div');identity.id='headerUserName';identity.setAttribute('aria-label','Signed-in user');bar.insertBefore(identity,$('#studioLogout'))}identity.replaceChildren();const name=document.createElement('strong');name.textContent=omrIdentity?.name||(accountRole==='admin'?'Administrator':'');const role=document.createElement('small');role.textContent=accountRole==='admin'?'admin · Administrator':'Teacher';identity.append(name,role);identity.hidden=!studioAuthenticated;const avatar=bar.querySelector('.avatar');if(avatar){avatar.textContent=(omrIdentity?.name||'Administrator').split(/\s+/).map(n=>n[0]).join('').slice(0,2).toUpperCase();avatar.title=name.textContent}}
  document.querySelector('.workspace-role-switch').hidden=accountRole!=='admin';
  document.body.classList.toggle('account-teacher',accountRole!=='admin');
  // The header is the single account control location for both roles.
  document.querySelector('.sidebar-bottom .unified-identity')?.remove();
  document.querySelector('.sidebar-bottom .profile')?.remove();
  if(workspaceRole==='teacher'&&view==='teacherdashboard'&&session){const subtitle=$('#app .heading p');if(subtitle)subtitle.textContent=session.subject+' · Your assigned sections'}
};
const nativeBeforeAccount=renderNativeCollector;
renderNativeCollector=function(){nativeBeforeAccount()};
const accountStyle=document.createElement('style');accountStyle.textContent=`#headerUserName{display:flex;flex-direction:column;gap:3px;text-align:right;max-width:230px}#headerUserName[hidden]{display:none}#headerUserName strong{font-size:13px;font-weight:600;color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#headerUserName small{font-size:11px;color:var(--muted)}@media(max-width:600px){#headerUserName{max-width:145px}header .header-right{gap:10px}header .header-right>.pill{display:none}}.workspace-role-switch[hidden]{display:none!important}.account-teacher aside [data-view=master],.account-teacher aside [data-view=teachers],.account-teacher aside [data-view=settings],.account-teacher aside [data-view=overview],.account-teacher aside [data-view=syllabus]{display:none!important}#studioLogout{font-size:13px;padding:8px 14px;border-color:var(--accent-border);color:var(--ink)}body.studio-locked #studioLogout{display:none}.unified-identity:empty{display:none}`;document.head.append(accountStyle);render();
