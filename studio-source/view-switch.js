let workspaceRole='admin';
const roleSwitch=document.createElement('div');roleSwitch.className='workspace-role-switch';roleSwitch.setAttribute('aria-label','Workspace view');
roleSwitch.innerHTML='<button id="adminViewButton" type="button" aria-pressed="true">Admin View</button><button id="teacherViewButton" type="button" aria-pressed="false">Teacher View</button>';
document.querySelector('.workspace').before(roleSwitch);
function setWorkspaceRole(role){workspaceRole=role;document.body.classList.toggle('teacher-workspace',role==='teacher');if(role==='teacher'){session=null;go('entry')}else go('overview')}
$('#adminViewButton').onclick=()=>setWorkspaceRole('admin');$('#teacherViewButton').onclick=()=>setWorkspaceRole('teacher');
const renderBeforeRoleSwitch=render;
render=function(){
  if(workspaceRole==='teacher'&&!['entry','activity','detail'].includes(view))view='entry';
  renderBeforeRoleSwitch();
  $('#adminViewButton').setAttribute('aria-pressed',workspaceRole==='admin');$('#teacherViewButton').setAttribute('aria-pressed',workspaceRole==='teacher');
  const profile=document.querySelector('.sidebar-bottom .profile');if(profile)profile.innerHTML=workspaceRole==='teacher'?`<span class="avatar">${session?esc(session.name.split(' ').map(n=>n[0]).join('').slice(0,2)):'T'}</span><div style="font-size:13px">${esc(session?.name||'Teacher Portal')}<small>Teacher preview</small></div>`:'<span class="avatar">GV</span><div style="font-size:13px">School Administrator<small>Preview workspace</small></div>';
  if(workspaceRole==='teacher'&&view==='activity'){
    const allEntries=state.entries;try{state.entries=session?allEntries.filter(e=>e.teacher===session.name&&e.subject===session.subject&&session.sections.includes(e.section)):[];activity();document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>go(b.dataset.go))}finally{state.entries=allEntries}
    $('#app .heading p').textContent=session?'Your recorded classroom progress.':'Choose a teacher account in Daily Progress to view its submissions.';
    $('#app .heading button')?.remove();
  }
};
const roleStyles=document.createElement('style');roleStyles.textContent=`.workspace-role-switch{display:flex;gap:3px;border:1px solid var(--line);padding:4px;border-radius:9px;background:var(--bg);margin:0 0 14px}.workspace-role-switch button{flex:1;padding:9px 4px;border:0;background:transparent;font-size:12px;white-space:nowrap;color:var(--muted)}.workspace-role-switch button[aria-pressed=true]{background:var(--tint);color:var(--green)}.teacher-workspace aside [data-view=overview],.teacher-workspace aside [data-view=syllabus],.teacher-workspace aside [data-view=master],.teacher-workspace aside [data-view=teachers],.teacher-workspace aside [data-view=settings],.teacher-workspace aside .nav-label{display:none!important}@media(max-width:800px){.sidebar-bottom{display:block!important;margin-top:12px}.sidebar-bottom>.workspace,.sidebar-bottom>.profile{display:none}.workspace-role-switch{margin:0;max-width:280px}}
`;document.head.append(roleStyles);
render();
