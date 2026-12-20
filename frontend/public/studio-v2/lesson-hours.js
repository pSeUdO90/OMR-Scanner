function lessonHours(e){return Number(e.durationHours)===2?2:1}
function topicHours(sec,sub,ch,topic){return state.entries.filter(e=>e.section===sec&&e.subject===sub&&e.chapter===ch&&e.topic===topic).reduce((sum,e)=>sum+lessonHours(e),0)}
function periodsOverlap(a,b){return Number(a.period)<Number(b.period)+lessonHours(b)&&Number(b.period)<Number(a.period)+lessonHours(a)}
const entryBeforeHours=entry;
entry=function(){
  entryBeforeHours();if(!session||!$('#entryForm'))return;
  const duration=document.createElement('label');duration.textContent='Period Duration';duration.innerHTML+='<select id="durationHours" required><option value="1">Single Period — 1 Hr</option><option value="2">Double Period — 2 Hr</option></select>';
  $('#period').closest('label').after(duration);
  const hint=document.createElement('p');hint.className='sub wide';hint.style.fontSize='12px';hint.textContent='Each submission records one teaching block for the selected topic. Double periods use two consecutive period slots. Hours accumulate automatically.';$('#entryForm .form-grid').append(hint);
  function updatePeriods(){let double=$('#durationHours').value==='2',selected=$('#period').value;$('#period').innerHTML=Array.from({length:double?7:8},(_,i)=>`<option value="${i+1}">Period ${i+1}${double?' + '+(i+2):''} · ${8+i}:00–${9+i+(double?1:0)}:00</option>`).join('');$('#period').value=Number(selected)<=(double?7:8)?selected:'7'}
  $('#durationHours').onchange=updatePeriods;
  $('#entryForm').onsubmit=e=>{
    e.preventDefault();const t=session;
    const row=state.rows.find(r=>r.section===$('#entrySection').value&&r.subject===t.subject&&r.chapter===$('#chapter').value&&r.topic===$('#topic').value&&r.subtopic===$('#subtopic').value);
    if(!row)return toast('Please choose a valid syllabus sub-topic.');
    let durationHours=Number($('#durationHours').value),period=Number($('#period').value);if(![1,2].includes(durationHours)||period<1||period+durationHours>schoolSlots(campusForSection(row.section)).length+1)return toast('Choose a valid period and duration.');
    const data={id:Date.now(),teacherId:t.id,teacher:t.name,subject:t.subject,section:row.section,chapter:row.chapter,topic:row.topic,subtopic:row.subtopic,date:$('#entryDate').value,period:String(period),durationHours,status:$('#entryStatus').value,remarks:$('#remarks').value.trim()};
    const overlap=state.entries.some(x=>x.date===data.date&&(x.teacherId?x.teacherId===t.id:x.teacher===t.name)&&periodsOverlap(x,data));
    if(overlap)return toast('This teacher already has a lesson in one of these period slots. Choose a free period.');
    row.status=data.status;state.entries.unshift(data);save();$('#remarks').value='';toast(`Progress saved: ${durationHours} Hr added. Topic total: ${topicHours(row.section,t.subject,row.chapter,row.topic)} Hr.`);
  };
};
function appendTopicHours(table,sec,sub,chapter,topicIndex,chapterIndex){
  if(!table?.tHead&& !table?.querySelector('thead'))return;
  const header=table.querySelector('thead tr'),th=document.createElement('th');th.textContent='Periods / Hours';header.append(th);
  let lastKey=null,firstCell=null,count=0;
  table.querySelectorAll('tbody tr').forEach(row=>{
    const cells=[...row.cells],ch=chapterIndex===null?chapter:cells[chapterIndex]?.textContent,topic=cells[topicIndex]?.textContent,key=JSON.stringify([ch,topic]);
    const cell=document.createElement('td');cell.className='topic-hours';row.append(cell);
    if(key===lastKey){count++;firstCell.rowSpan=count;cell.remove()}else{lastKey=key;firstCell=cell;count=1;const h=topicHours(sec,sub,ch,topic);cell.innerHTML=`<b>${h} Hr</b><small>${h} ${h===1?'period':'periods'}</small>`}
  });
}
const renderBeforeHours=render;
render=function(){
  renderBeforeHours();
  if(view==='detail'&&detailSelection){document.querySelectorAll('.detail-chapter').forEach(panel=>appendTopicHours(panel.querySelector('table'),detailSelection.section,detailSelection.subject,panel.querySelector('h2').textContent,0,null));const note=document.createElement('p');note.className='sub';note.style.marginTop='12px';note.textContent='Hours are total recorded teaching time per topic. 1 period = 1 Hr. Older submissions without a duration count as 1 Hr; sample completion statuses add no hours.';$('.detail-summary')?.after(note)}
  if(view==='activity'){const table=$('#app table');if(table){const th=document.createElement('th');th.textContent='Duration';table.querySelector('thead tr').append(th);const entries=workspaceRole==='teacher'?state.entries.filter(e=>session&&e.teacher===session.name&&e.subject===session.subject&&session.sections.includes(e.section)):state.entries;table.querySelectorAll('tbody tr').forEach((row,i)=>{const td=document.createElement('td');td.textContent=lessonHours(entries[i]||{})+' Hr';row.append(td)})}}
};
const hourStyles=document.createElement('style');hourStyles.textContent=`.topic-hours{white-space:nowrap;vertical-align:top}.topic-hours b{color:var(--green);font-weight:600}.topic-hours small{font-size:11px}.detail-chapter table{min-width:880px}`;document.head.append(hourStyles);
render();
