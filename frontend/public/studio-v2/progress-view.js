let progressGrouping=localStorage.getItem('gv-progress-grouping')||'section';
const renderBeforeGrouping=render;
render=function(){
  renderBeforeGrouping();if(view!=='overview')return;
  $('#app > .stats')?.remove();
  const head=$('#app > .section-head'),toggle=document.createElement('div');toggle.className='tabs progress-view-toggle';toggle.setAttribute('aria-label','Progress grouping');
  toggle.innerHTML=`<button data-grouping="section" class="${progressGrouping==='section'?'active':''}" aria-pressed="${progressGrouping==='section'}">Section-wise Subject Progress</button><button data-grouping="subject" class="${progressGrouping==='subject'?'active':''}" aria-pressed="${progressGrouping==='subject'}">Subject-wise Progress</button>`;
  head.before(toggle);toggle.querySelectorAll('button').forEach(b=>b.onclick=()=>{progressGrouping=b.dataset.grouping;localStorage.setItem('gv-progress-grouping',progressGrouping);render()});
  const subjectMode=progressGrouping==='subject';
  $('#app h1').textContent=subjectMode?'Syllabus Progress by Subject':'Syllabus Progress by Section';
  $('#app .heading p').textContent=subjectMode?'Each subject, with progress across its allotted sections.':'Each section, with the progress of every subject allotted to it.';
  head.querySelector('h2').textContent=subjectMode?'Subject-wise Progress':'Section-wise Subject Progress';
  head.querySelector('p').textContent=subjectMode?'Compare section progress under each subject. Select a section row for full details.':'Select a subject row for details, or a section card to view all its subjects.';
  if(!subjectMode)return;
  const chosen=eligibleDashboardSections().filter(s=>!dashboardSelectedSections.length||dashboardSelectedSections.includes(s));
  const subjectsToShow=uniq(chosen.flatMap(sec=>(state.master.allocations[sec]||[]).map(a=>a.subject))).filter(s=>subject==='All Subjects'||s===subject);
  const grid=$('.section-grid');grid.innerHTML=subjectsToShow.map(sub=>{
    const secs=chosen.filter(sec=>(state.master.allocations[sec]||[]).some(a=>a.subject===sub));
    const rows=state.rows.filter(r=>secs.includes(r.section)&&r.subject===sub),cs=chapters(rows),[d,r,p]=counts(cs),pct=cs.length?Math.round(d/cs.length*100):0;
    const shown=secs.filter(sec=>statusFilter==='All'||chapters(rows.filter(r=>r.section===sec)).some(c=>c.status===statusFilter));
    return `<section class="section-group subject-progress-group" style="--subject-colour:${subjectColour(sub)}"><div class="section-card-icon" style="color:${subjectColour(sub)}">▤</div><div class="section-group-heading"><div><h2 style="color:${subjectColour(sub)}">${esc(sub)}</h2><p class="section-subject-abbreviations">${secs.length} allotted sections</p></div><span class="pill">2026–27</span></div><div class="section-meta"><span>${cs.length} section chapters</span><span>${r} running · ${p} pending</span></div><div class="subject-table">${shown.map(sec=>{const wrapper=document.createElement('div');wrapper.innerHTML=sectionSubjectCard(sub,sec);let button=wrapper.firstElementChild;button.querySelector('strong').textContent=sectionLabel(sec);return wrapper.innerHTML}).join('')||'<p class="sub">No sections match this status.</p>'}</div><div class="section-total"><span>Syllabus completed</span><b>${d} / ${cs.length} <span>(${pct}%)</span></b></div><div class="progress"><div style="width:${pct}%;background:${subjectColour(sub)}"></div></div><div class="section-card-footer"><span>${esc(shortSubjectNames[sub]||sub)}</span><span>Progress across selected sections</span></div></section>`;
  }).join('')||'<p class="empty">No allotted subjects match these filters.</p>';
  grid.querySelectorAll('[data-section-subject]').forEach(b=>b.onclick=()=>{const old=section;section=b.dataset.section;showChapters(b.dataset.sectionSubject);section=old});
  paintSubjectColours();
};
const groupingStyles=document.createElement('style');groupingStyles.textContent=`.progress-view-toggle{margin:18px 0 8px;display:flex;flex-wrap:wrap;gap:8px}.progress-view-toggle button{padding:10px 15px;font-size:14px}.progress-view-toggle+.section-head{margin-top:15px}.subject-progress-group{cursor:default}.subject-progress-group .running-topic+.running-topic:before{content:' · ';}.subject-progress-group .subject-row-name strong{font-size:13px!important}`;document.head.append(groupingStyles);
render();
