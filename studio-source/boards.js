state.master.boards??=['CBSE','CHSE','BSE'];
state.sectionBoards??={};let selectedBoard='All Boards';
const boardForSection=sec=>state.sectionBoards[sec]||'CBSE';
const eligibleBeforeBoards=eligibleDashboardSections;
eligibleDashboardSections=function(){return eligibleBeforeBoards().filter(s=>selectedBoard==='All Boards'||boardForSection(s)===selectedBoard)};
const rowsBeforeBoards=dashboardRows;
dashboardRows=function(){return rowsBeforeBoards().filter(r=>selectedBoard==='All Boards'||boardForSection(r.section)===selectedBoard)};
const masterBeforeBoards=renderMaster;
renderMaster=function(){
  masterBeforeBoards();
  const panel=document.createElement('section');panel.className='panel';panel.innerHTML=`<div class="panel-top"><h2>Boards</h2><span class="pill">${state.master.boards.length} records</span></div><form id="masterBoard"><label>Board name<input id="newBoard" placeholder="e.g. CBSE" maxlength="40" required></label><button class="primary">Add Board</button></form>${masterList(state.master.boards.map(b=>`<div class="master-item"><b>${esc(b)}</b></div>`))}`;
  $('#app .master-grid').prepend(panel);
  $('#masterBoard').onsubmit=e=>{e.preventDefault();const name=$('#newBoard').value.trim().toUpperCase();if(!name)return;if(state.master.boards.some(b=>b.toUpperCase()===name))return toast('This board already exists.');state.master.boards.push(name);save();render();toast('Board created.')};
  $('#masterSection').closest('.panel').querySelectorAll('.master-item').forEach((item,i)=>{const s=state.master.sections[i],sec=s.className+'-'+s.name,field=document.createElement('select');field.setAttribute('aria-label',`Board for ${sec}`);field.title='Board';field.innerHTML=opts(state.master.boards,boardForSection(sec));field.style.cssText='font-size:12px;padding:6px;max-width:105px';item.append(field);field.onchange=()=>{state.sectionBoards[sec]=field.value;save();toast('Section board updated.')}});
  const note=document.createElement('p');note.className='sub';note.style.cssText='font-size:12px;margin:10px 0';note.textContent='Section selectors: Campus, then Board. Existing sections default to CBSE until changed.';$('#masterSection').after(note);
};
const renderBeforeBoards=render;
render=function(){
  renderBeforeBoards();if(view!=='overview')return;
  const toolbar=$('.dashboard-toolbar');if(!toolbar)return;
  const filter=document.createElement('select');filter.id='dashboardBoard';filter.setAttribute('aria-label','Board');filter.innerHTML=opts(['All Boards',...state.master.boards],selectedBoard);
  toolbar.querySelector('.progress-view-toggle').after(filter);filter.onchange=e=>{selectedBoard=e.target.value;dashboardSelectedSections=[];render()};
  const allowed=new Set(eligibleDashboardSections());document.querySelectorAll('.section-group:not(.subject-progress-group)').forEach(card=>{const sec=sections().find(s=>card.querySelector('h2')?.textContent===sectionLabel(s));if(!allowed.has(sec))card.remove()});
  if(!$('.section-grid').children.length)$('.section-grid').innerHTML='<p class="empty">No sections match the selected campus, board and class.</p>';
};
const boardStyles=document.createElement('style');boardStyles.textContent=`#dashboardBoard{min-width:115px;max-width:155px;flex:0 1 145px}#masterBoard button{margin-top:12px}#masterSection~.master-list .master-item{flex-wrap:wrap;gap:8px}@media(max-width:600px){#dashboardBoard{flex:1;max-width:none}}`;document.head.append(boardStyles);save();render();
