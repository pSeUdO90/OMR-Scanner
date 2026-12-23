const userRolesNav=document.createElement('button');userRolesNav.dataset.view='userroles';userRolesNav.hidden=true;userRolesNav.innerHTML='<span class="nav-icon">♧</span>User Roles';document.querySelector('[data-view="teachers"]').after(userRolesNav);userRolesNav.onclick=()=>go('userroles');
async function renderUserRoles(){
  if(!studioAuthenticated||accountRole!=='admin'||workspaceRole!=='admin')return;
  $('#breadcrumb').textContent='User Roles';document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view==='userroles'));
  $('#app').innerHTML=title('User Roles','Assign access to existing OMR accounts. Passwords stay unchanged.')+'<div class="panel"><p class="sub">Admin: full administration and question mapping. Teacher: assigned progress and question mapping. Operator: dashboard and read-only submission logs.</p><div id="rolesTable" class="table-wrap" style="margin-top:18px">Loading accounts…</div></div>';
  try{const r=await fetch('/api/admin?action=users',{cache:'no-store'}),data=await r.json();if(!r.ok||!data.ok)throw Error(data.error||'Unable to load users.');if(view!=='userroles')return;
    $('#rolesTable').innerHTML=`<table><thead><tr><th>User</th><th>Username / Email</th><th>Role</th><th>Action</th></tr></thead><tbody>${data.users.map((u,i)=>`<tr><td>${esc(u.name)}</td><td>${esc(u.email)}</td><td><select aria-label="Role for ${esc(u.name)}" id="role-${i}" ${u.locked?'disabled':''}>${['admin','teacher','operator'].map(role=>`<option value="${role}" ${u.role===role?'selected':''}>${role[0].toUpperCase()+role.slice(1)}</option>`).join('')}</select></td><td>${u.locked?'<span class="pill">Built-in Admin</span>':`<button data-save-role="${i}">Save Role</button>`}</td></tr>`).join('')}</tbody></table><p class="sub" style="font-size:12px;margin-top:15px">Role changes apply at the next sign-in. Only admins can change roles. The built-in admin is protected against accidental lockout.</p>`;
    document.querySelectorAll('[data-save-role]').forEach(b=>b.onclick=async()=>{if(!studioAuthenticated||accountRole!=='admin')return;const i=Number(b.dataset.saveRole),role=$(`#role-${i}`).value;b.disabled=true;try{const r=await fetch('/api/admin?action=set-role',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:data.users[i].email,role})}),d=await r.json();if(!r.ok||!d.ok)throw Error(d.error);toast('User role updated.')}catch(e){toast(e.message||'Unable to save role.')}finally{b.disabled=false}});
  }catch(e){if(view==='userroles')$('#rolesTable').textContent=e.message}
}
const roleViewBefore=render;
render=function(){
  document.body.classList.toggle('account-operator',accountRole==='operator');userRolesNav.hidden=!studioAuthenticated||accountRole!=='admin'||workspaceRole!=='admin';
  if(view==='userroles'){if(!studioAuthenticated||accountRole!=='admin'||workspaceRole!=='admin'){view='teacherdashboard';roleViewBefore();return}renderUserRoles();return}
  if(accountRole==='operator'&&!['teacherdashboard','activity'].includes(view))view='teacherdashboard';roleViewBefore();
  if(accountRole==='operator'){$('#teacherAddProgress')?.remove();$('#app .heading p')?.append(document.createTextNode(' · Read-only Operator'));}
};
const entryBeforeOperator=entry;entry=function(){if(accountRole==='operator'){$('#app').innerHTML='<div class="panel">Operators have read-only access.</div>';return}entryBeforeOperator()};
const operatorStyle=document.createElement('style');operatorStyle.textContent='.account-teacher [data-view=userroles],.teacher-workspace [data-view=userroles],[data-view=userroles][hidden]{display:none!important}.account-operator [data-view=collector],.account-operator [data-view=entry]{display:none!important}';document.head.append(operatorStyle);
