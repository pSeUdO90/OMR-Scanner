let adminEntryTeacherId=null;
const entryBeforeAdminSelection=entry;
entry=function(){
  if(accountRole!=='admin'){entryBeforeAdminSelection();return}
  const teachers=state.teachers.filter(t=>t.source==='gv-omr');
  const selected=teachers.find(t=>t.id===adminEntryTeacherId)||teachers.find(t=>t.id===session?.id)||teachers[0];
  if(!selected){$('#app').innerHTML=title('Daily Progress','Administrator entry')+'<div class="panel"><p>No teacher profiles are available. Add or synchronize teachers in Master first.</p></div>';return}
  session=selected;adminEntryTeacherId=selected.id;entryBeforeAdminSelection();
  const panel=document.createElement('div');panel.className='panel';panel.style.cssText='margin-bottom:18px;max-width:960px';panel.innerHTML=`<label>Enter Progress for Teacher<select id="adminEntryTeacher">${teachers.map(t=>`<option value="${t.id}" ${t.id===selected.id?'selected':''}>${esc(t.name)} · ${esc(t.subject)}</option>`).join('')}</select></label><p class="sub" style="font-size:12px">Administrator entry uses this teacher’s assigned sections and subject.</p>`;$('#app>.heading').after(panel);$('#adminEntryTeacher').onchange=e=>{adminEntryTeacherId=Number(e.target.value);session=teachers.find(t=>t.id===adminEntryTeacherId);render()};
};
