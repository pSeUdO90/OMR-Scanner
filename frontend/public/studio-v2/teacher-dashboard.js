const teacherDashboardNav=document.createElement('button');teacherDashboardNav.dataset.view='teacherdashboard';teacherDashboardNav.innerHTML='<span class="nav-icon">▦</span>Dashboard';document.querySelector('[data-view="entry"]').before(teacherDashboardNav);teacherDashboardNav.onclick=()=>go('teacherdashboard');
function teacherOwns(sec,sub){return !!session&&session.subject===sub&&session.sections.includes(sec)&&(!state.master.allocations[sec]||state.master.allocations[sec].some(a=>a.subject===sub&&(a.teacherIds||[a.teacherId]).includes(session.id)))}
function todayForEntry(){return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())}
function renderTeacherDashboard(){
  if(!session){view='entry';render();return}
  const secs=session.sections.filter(s=>teacherOwns(s,session.subject));
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view==='teacherdashboard'));$('#breadcrumb').textContent='Teacher / Dashboard';
  $('#app').innerHTML=title('My Syllabus Progress',`${esc(session.name)} · ${esc(session.subject)} · Your assigned sections`, '<button class="primary" id="teacherAddProgress">Add Progress</button>')+`<div class="section-head"><div><h2>Section-wise Subject Progress</h2><p class="sub">Your classroom coverage and current topics.</p></div><span class="pill">${secs.length} assigned sections</span></div><div class="section-grid">${secs.map(sec=>{const rows=state.rows.filter(r=>r.section===sec&&r.subject===session.subject),cs=chapters(rows),[done,running,pending]=counts(cs),pct=cs.length?Math.round(done/cs.length*100):0;return `<section class="section-group"><div class="section-group-heading"><div><h2>${esc(sectionLabel(sec))}</h2><p class="section-subject-abbreviations">${esc(shortSubjectNames[session.subject]||session.subject)} · ${campusForSection(sec)}</p></div><span class="pill">2026–27</span></div><div class="section-meta"><span>${cs.length} chapters</span><span>${running} running · ${pending} pending</span></div><div class="subject-table">${sectionSubjectCard(session.subject,sec)}</div><div class="section-total"><span>Syllabus completed</span><b>${done} / ${cs.length} (${pct}%)</b></div><div class="progress"><div style="width:${pct}%;background:${subjectColour(session.subject)}"></div></div></section>`}).join('')||'<div class="panel empty">No section assignments yet. Contact your administrator.</div>'}</div>`;
  $('#teacherAddProgress').onclick=()=>go('entry');document.querySelectorAll('[data-section-subject]').forEach(b=>b.onclick=()=>{const old=section;section=b.dataset.section;showChapters(b.dataset.sectionSubject);section=old});paintSubjectColours();
  $('#adminViewButton').setAttribute('aria-pressed','false');$('#teacherViewButton').setAttribute('aria-pressed','true');
}
const renderBeforeTeacherDashboard=render;
render=function(){
  if(workspaceRole==='teacher'&&view==='teacherdashboard'){renderTeacherDashboard();return}
  if(workspaceRole==='teacher'&&view==='detail'&&(!detailSelection||!teacherOwns(detailSelection.section,detailSelection.subject))){view='teacherdashboard';renderTeacherDashboard();return}
  renderBeforeTeacherDashboard();
  if(view==='entry'){
    if($('#login')){const login=$('#login').onsubmit;$('#login').onsubmit=e=>{login(e);if(workspaceRole==='teacher'&&session)go('teacherdashboard')}}
    const form=$('#entryForm');if(form){const input=$('#entryDate'),today=todayForEntry();input.value=today;input.min=today;input.max=today;input.disabled=true;const submit=form.onsubmit;form.onsubmit=e=>{if(input.value!==todayForEntry()){e.preventDefault();toast('Only today’s date is allowed. Past and future entries are disabled.');return}submit(e)}}
  }
  if(workspaceRole==='teacher'&&view==='activity'){$('#app .heading p').textContent='Your submissions · Read only';$('#app').querySelectorAll('button').forEach(b=>b.remove());const badge=document.createElement('span');badge.className='pill';badge.textContent='Read Only';$('#app .heading').append(badge)}
  if(workspaceRole==='teacher'&&view==='detail')$('#backDashboard').onclick=()=>go('teacherdashboard');
};
const teacherDashboardStyles=document.createElement('style');teacherDashboardStyles.textContent=`body:not(.teacher-workspace) [data-view=teacherdashboard]{display:none}.teacher-workspace [data-view=teacherdashboard]{display:flex}.teacher-workspace .section-group{cursor:default}`;document.head.append(teacherDashboardStyles);
render();
