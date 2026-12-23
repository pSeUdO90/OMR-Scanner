const masterBeforeDeleteControls=renderMaster;
function masterDeleteReason(kind,value){
 const m=state.master,key=kind==='sections'?value.className+'-'+value.name:value;
 if(kind==='sessions'&&value==='2026-2027')return 'This is the current academic session.';
 if(kind==='classes'&&(m.sections.some(s=>s.className===value)||state.rows.some(r=>r.section.startsWith(value+'-'))))return 'Remove this class’s sections and syllabus assignments first.';
 if(kind==='sections'&&(state.rows.some(r=>r.section===key)||state.teachers.some(t=>t.sections.includes(key))||(m.allocations[key]||[]).length))return 'This section has syllabus or teacher assignments. Remove those assignments first.';
 if(kind==='subjects'&&(state.rows.some(r=>r.subject===value.name)||state.teachers.some(t=>t.subject===value.name)||Object.values(m.allocations).some(a=>a.some(x=>x.subject===value.name))))return 'This subject has syllabus or teacher assignments. Remove those assignments first.';
 if(kind==='boards'&&sections().some(s=>boardForSection(s)===value))return 'This board is assigned to sections. Change their board first.';
 return '';
}
renderMaster=function(){
 masterBeforeDeleteControls();
 for(const [kind,form] of Object.entries({boards:'masterBoard',sessions:'masterSession',classes:'masterClass',sections:'masterSection',subjects:'masterSubject'})){
  document.querySelector('#'+form)?.closest('.panel').querySelectorAll('.master-item').forEach((item,i)=>{
   const value=state.master[kind][i],label=typeof value==='string'?value:kind==='sections'?value.className+'-'+value.name:value.name;
   const button=document.createElement('button');button.type='button';button.className='master-delete';button.title='Delete '+label;button.setAttribute('aria-label','Delete '+label);button.innerHTML=teacherActionIcons.delete;item.append(button);
   button.onclick=()=>{if(accountRole!=='admin')return;const reason=masterDeleteReason(kind,value),modal=$('#modal');modal.innerHTML=`<button class="close" aria-label="Close">×</button><h2>${reason?'Cannot delete':'Delete'} ${esc(label)}${reason?'':'?'}</h2><p class="sub" style="margin:16px 0">${esc(reason||'Remove this record from the Studio master? This does not delete records from the OMR website.')}</p><div class="form-footer"><button id="cancelMasterDelete">${reason?'Close':'Cancel'}</button>${reason?'':'<button id="confirmMasterDelete">Delete</button>'}</div>`;modal.querySelector('.close').onclick=()=>modal.close();$('#cancelMasterDelete').onclick=()=>modal.close();if(!reason)$('#confirmMasterDelete').onclick=()=>{if(accountRole!=='admin'||masterDeleteReason(kind,value))return;state.deletedMaster??=[];state.deletedMaster.push({kind,value,deletedAt:new Date().toISOString()});state.master[kind].splice(i,1);if(kind==='sections'){const key=value.className+'-'+value.name;delete state.master.allocations[key];delete state.sectionBoards[key];delete state.sectionCampuses?.[key]}save();modal.close();render();toast(label+' deleted.');};modal.showModal();};
  });
 }
};
const compactMappingStyle=document.createElement('style');compactMappingStyle.textContent=`
.mapping-panel{padding:18px;margin-bottom:18px}
.mapping-panel .panel-top{margin-bottom:16px;gap:12px;align-items:center}
.mapping-panel .panel-top h2{margin:0 0 5px}
.mapping-panel .panel-top p{margin:0;line-height:1.4}
.mapping-panel>.master-fields{max-width:720px;margin:0 0 14px;gap:14px}
.mapping-panel>.master-fields label{margin:0;font-size:14px}
.mapping-panel>.master-fields select{margin-top:6px;padding:9px 12px;min-height:40px}
.mapping-panel .mapping-head{padding:7px 0;font-size:12px}
.mapping-panel .mapping-row{padding:7px 0;gap:16px;min-height:51px}
.mapping-panel .mapping-row>label{font-size:14px;gap:9px}
.mapping-panel .mapping-multi summary{padding:8px 11px;min-height:37px;box-sizing:border-box;font-size:14px}
.mapping-panel .mapping-multi-list label{padding:8px 0!important}
.mapping-panel .form-footer{margin-top:14px;padding-top:12px;gap:12px}
.mapping-panel .form-footer button{padding:10px 16px}
.master-delete{flex:0 0 32px;width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;padding:7px;margin-left:auto}
.master-delete svg{width:17px;height:17px}.master-delete:hover{color:#ff9696;border-color:#c66565}
@media(max-width:600px){.mapping-panel{padding:14px}.mapping-panel .mapping-row{gap:7px;padding:9px 0}.mapping-panel>.master-fields{max-width:none}}
`;document.head.append(compactMappingStyle);
render();
