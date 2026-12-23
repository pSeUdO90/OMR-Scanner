// Read-only explorer controls. Paging and filtering never alter planning records.
let syllabusPageRequest=0,syllabusPageAbort=null,syllabusPageLoading=false;
let syllabusPage=0,syllabusPageSize=50,syllabusSearch='',syllabusStatus='All',syllabusFilterKey='';
explorer=function(){
 const key=JSON.stringify([section,subject]);if(key!==syllabusFilterKey){syllabusPage=0;syllabusFilterKey=key;}
 const remote=typeof cloudWorkspaceMode!=='undefined'&&!cloudLoaded&&cloudWorkspaceMode==='syllabus';
 const rows=remote?[]:filtered();
 const subjectChoices=remote?(cloudTopicSubjects[section]||[]):uniq(state.rows.filter(r=>r.section===section).map(r=>r.subject));
 $('#app').innerHTML=title('Syllabus progress','Browse topics by section, subject and progress status.')+
 `<div class="syllabus-toolbar" role="group" aria-label="Syllabus filters">
 <label>Class &amp; section<select id="sectionFilter" aria-label="Class section">${opts(sections(),section)}</select></label>
 <label>Subject<select id="subjectFilter" aria-label="Subject">${opts(['All Subjects',...subjectChoices],subject)}</select></label>
 <label class="syllabus-search">Search topics<input id="syllabusSearch" type="search" aria-label="Search syllabus topics" placeholder="Chapter, topic or sub-topic" value="${esc(syllabusSearch)}"></label>
 <label>Status<select id="syllabusStatus" aria-label="Syllabus status">${opts(['All','Pending','Running','Completed'],syllabusStatus)}</select></label>
 <label class="syllabus-page-size">Rows<select id="syllabusPageSize" aria-label="Rows per page">${opts(['25','50','100'],String(syllabusPageSize))}</select></label>
 </div><section class="panel syllabus-table-panel"><div class="syllabus-table-scroll" tabindex="0" aria-label="Syllabus topics table">
 <table><thead><tr><th>Chapter / topic</th><th>Subject</th><th>Sub-topic</th><th>Status</th></tr></thead><tbody id="syllabusRows"></tbody></table>
 </div><div id="syllabusPagination" class="syllabus-pagination"></div></section>`;
 $('#app>.heading').classList.add('syllabus-page-heading');
 function paint(visible,total,start){
  const pages=Math.max(1,Math.ceil(total/syllabusPageSize));syllabusPage=Math.max(0,Math.min(syllabusPage,pages-1));
  $('#syllabusRows').innerHTML=visible.map(r=>`<tr data-syllabus-id="${esc(r.id||'')}"><td>${esc(r.chapter)}<small>${esc(r.topic)}</small></td><td>${esc(r.subject)}</td><td>${esc(r.subtopic)}</td><td><span class="badge ${r.status==='Completed'?'completed':r.status==='Running'?'running':'pending'}">${esc(r.status)}</span></td></tr>`).join('')||'<tr><td colspan="4" class="syllabus-empty">No topics match these filters.</td></tr>';
  $('#syllabusPagination').innerHTML=`<span role="status" aria-live="polite">${total?`${(start+1).toLocaleString()}–${Math.min(start+syllabusPageSize,total).toLocaleString()}`:'0'} of ${total.toLocaleString()} topics</span><div><button type="button" id="syllabusPrevious" aria-label="Previous syllabus page" ${syllabusPage===0?'disabled':''}>Previous</button><span class="syllabus-page-number">${syllabusPage+1} / ${pages}</span><button type="button" id="syllabusNext" aria-label="Next syllabus page" ${syllabusPage>=pages-1?'disabled':''}>Next</button></div>`;
  $('#syllabusPrevious').onclick=()=>{syllabusPage--;draw();$('.syllabus-table-scroll').scrollTop=0;};
  $('#syllabusNext').onclick=()=>{syllabusPage++;draw();$('.syllabus-table-scroll').scrollTop=0;};
 }
 const pageKey=page=>JSON.stringify([page.section,page.subject,page.search.trim().toLocaleLowerCase(),page.status,Number(page.offset),Number(page.limit)]);
 let searchTimer;
 async function draw(){
  const query=syllabusSearch.trim().toLocaleLowerCase(),start=syllabusPage*syllabusPageSize;
  if(!remote){const matching=rows.filter(r=>(syllabusStatus==='All'||r.status===syllabusStatus)&&(!query||[r.chapter,r.topic,r.subtopic,r.subject].join(' ').toLocaleLowerCase().includes(query)));syllabusPage=Math.max(0,Math.min(syllabusPage,Math.max(0,Math.ceil(matching.length/syllabusPageSize)-1)));const offset=syllabusPage*syllabusPageSize;paint(matching.slice(offset,offset+syllabusPageSize),matching.length,offset);return;}
  const wanted={section,subject,search:syllabusSearch.trim(),status:syllabusStatus,offset:start,limit:syllabusPageSize};
  const generation=++syllabusPageRequest;syllabusPageAbort?.abort();
  if(cloudTopicPage&&pageKey(cloudTopicPage)===pageKey(wanted)){syllabusPageLoading=false;paint(cloudTopicPage.rows,cloudTopicPage.total,cloudTopicPage.offset);return;}
  syllabusPageLoading=true;$('#syllabusRows').innerHTML='<tr><td colspan="4" class="syllabus-empty" role="status">Loading topics…</td></tr>';$('#syllabusPagination').textContent='Loading the selected page…';
  const controller=new AbortController();syllabusPageAbort=controller;
  try{const response=await fetch(GV_ONLINE_API+'?'+new URLSearchParams({action:'topics',...wanted}),{cache:'no-store',signal:controller.signal}),data=await response.json();if(!response.ok||!data.ok)throw Object.assign(Error(data.error||data.detail||'Topics could not load.'),{status:response.status});if(generation!==syllabusPageRequest||view!=='syllabus')return;cloudTopicPage=data.page;cloudTopicSubjects=data.page.section_subjects;syllabusPage=Math.floor(data.page.offset/data.page.limit);paint(data.page.rows,data.page.total,data.page.offset);}
  catch(error){if(generation!==syllabusPageRequest||error.name==='AbortError')return;$('#syllabusRows').innerHTML='<tr><td colspan="4" class="syllabus-empty" role="alert">'+esc(error.message)+'</td></tr>';$('#syllabusPagination').innerHTML='<button id="retrySyllabusPage">Retry topics</button>';$('#retrySyllabusPage').onclick=()=>void draw();if(error.status===401)parent.postMessage({type:'academic-auth-required'},location.origin);}
  finally{if(generation===syllabusPageRequest)syllabusPageLoading=false;}
 }
 $('#syllabusSearch').oninput=e=>{syllabusSearch=e.target.value;syllabusPage=0;clearTimeout(searchTimer);if(remote)searchTimer=setTimeout(()=>void draw(),180);else draw();};
 $('#syllabusStatus').onchange=e=>{syllabusStatus=e.target.value;syllabusPage=0;draw();};
 $('#syllabusPageSize').onchange=e=>{syllabusPageSize=Number(e.target.value);syllabusPage=0;draw();};
 draw();
};
const compactSyllabusStyles=document.createElement('style');compactSyllabusStyles.textContent=`
.compact-syllabus-page #app>.heading{margin-bottom:14px}.compact-syllabus-page #app>.heading h1{font-size:24px;margin-bottom:5px}.compact-syllabus-page #app>.heading .eyebrow{display:none}.compact-syllabus-page #app>.heading p{font-size:12px;margin:0}
.academic-embedded.compact-syllabus-page #app>.syllabus-page-heading{display:none}
.syllabus-toolbar{display:flex;align-items:end;gap:8px;flex-wrap:wrap;margin:0 0 10px;padding:0 0 10px;border-bottom:1px solid var(--line)}
.syllabus-toolbar label{display:grid;gap:4px;margin:0;min-width:125px;font-size:11px;color:var(--muted);flex:0 1 160px}.syllabus-toolbar input,.syllabus-toolbar select{margin:0;width:100%;padding:7px 9px;min-height:34px;border-radius:6px;font-size:12px;line-height:1.3}.syllabus-toolbar .syllabus-search{flex:1 1 220px;min-width:160px}.syllabus-toolbar .syllabus-page-size{flex:0 0 72px;min-width:72px}
.compact-syllabus-page .syllabus-table-panel{padding:0;border-radius:9px;overflow:hidden;margin:0}
.syllabus-table-scroll{max-height:calc(100dvh - 155px);min-height:120px;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable}
.syllabus-table-scroll table{table-layout:fixed;min-width:620px;font-size:12px}.syllabus-table-scroll th{position:sticky;top:0;z-index:1;background:var(--panel);padding:10px;font-size:10px;letter-spacing:.6px;white-space:nowrap}.syllabus-table-scroll td{padding:7px 10px;line-height:1.4;vertical-align:top;overflow-wrap:anywhere}.syllabus-table-scroll td small{font-size:11px;line-height:1.3;margin-top:2px}.syllabus-table-scroll th:nth-child(1){width:30%}.syllabus-table-scroll th:nth-child(2){width:13%}.syllabus-table-scroll th:nth-child(3){width:45%}.syllabus-table-scroll th:nth-child(4){width:12%}.syllabus-table-scroll .badge{font-size:10px;padding:3px 6px;white-space:nowrap}.syllabus-table-scroll tbody tr:last-child td{border-bottom:0}.syllabus-table-scroll .syllabus-empty{text-align:center;padding:28px;color:var(--muted)}
.syllabus-pagination{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:9px 10px;border-top:1px solid var(--line);font-size:11px;color:var(--muted)}.syllabus-pagination>div{display:flex;gap:8px;align-items:center}.syllabus-pagination button{padding:5px 9px;font-size:11px;min-height:29px;border-radius:6px}.syllabus-pagination button:disabled{opacity:.4;cursor:default}.syllabus-page-number{min-width:44px;text-align:center}
@media(max-width:700px){.syllabus-toolbar{display:grid;grid-template-columns:1fr 1fr;gap:8px}.syllabus-toolbar label{min-width:0}.syllabus-toolbar .syllabus-search{grid-column:1/-1;grid-row:2}.syllabus-toolbar .syllabus-page-size{min-width:0}.syllabus-toolbar select,.syllabus-toolbar input{min-height:36px}.syllabus-table-scroll{max-height:calc(100dvh - 245px)}.syllabus-pagination{font-size:11px}.syllabus-pagination button{min-height:32px}}
`;document.head.append(compactSyllabusStyles);
const renderBeforeCompactSyllabus=render;
render=function(){
 renderBeforeCompactSyllabus();const active=view==='syllabus';if(!active){syllabusPageAbort?.abort();syllabusPageRequest++;syllabusPageLoading=false;}document.body.classList.toggle('compact-syllabus-page',active);
 try{const host=window.frameElement?.parentElement;if(host){host.classList.toggle('compact-syllabus-host',active);const doc=host.ownerDocument;if(!doc.getElementById('compact-syllabus-host-style')){const style=doc.createElement('style');style.id='compact-syllabus-host-style';style.textContent='.compact-syllabus-host .academic-frame-heading{margin-bottom:8px;gap:12px}.compact-syllabus-host .academic-frame-heading h2{font-size:22px;line-height:1.25}.compact-syllabus-host .academic-frame-heading p{font-size:12px;margin-top:3px}.compact-syllabus-host .academic-studio-frame{display:block;height:calc(100dvh - 205px);min-height:420px;border-radius:8px}@media(max-width:760px){.compact-syllabus-host .academic-frame-heading h2{font-size:20px}.compact-syllabus-host .academic-studio-frame{height:calc(100dvh - 225px);min-height:380px}}';doc.head.append(style);}}}catch{}
};
