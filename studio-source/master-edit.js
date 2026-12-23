function renameMasterSection(oldKey,newKey){
 for(const row of [...state.rows,...state.entries])if(row.section===oldKey)row.section=newKey;
 for(const t of state.teachers)t.sections=t.sections.map(s=>s===oldKey?newKey:s);
 for(const map of [state.master.allocations,state.sectionBoards,state.sectionCampuses])if(map&&Object.hasOwn(map,oldKey)){map[newKey]=map[oldKey];delete map[oldKey]}
 if(section===oldKey)section=newKey;if(mappingSection===oldKey)mappingSection=newKey;
 dashboardSelectedSections=dashboardSelectedSections.map(s=>s===oldKey?newKey:s);
 if(typeof detailSelection!=='undefined'&&detailSelection?.section===oldKey)detailSelection.section=newKey;
}
function editMasterRecord(kind,index){
 if(accountRole!=='admin')return;
 const m=state.master,value=m[kind][index],label=typeof value==='string'?value:kind==='sections'?value.className+'-'+value.name:value.name;
 const field=(id,name,val,extra='')=>`<label>${name}<input id="${id}" required maxlength="60" value="${esc(val)}" ${extra}></label>`;
 let fields=kind==='sessions'?field('editStart','Start year',value.split('-')[0],'type="number" min="2000" max="2100"')+field('editEnd','End year',value.split('-')[1],'type="number" min="2001" max="2101"'):kind==='sections'?`<label>Class<select id="editClass">${opts(m.classes,value.className)}</select></label>`+field('editName','Section name',value.name):field('editName',kind==='subjects'?'Subject name':kind==='boards'?'Board name':'Class name',typeof value==='string'?value:value.name)+(kind==='subjects'?field('editShort','Short name',value.short):'');
 const modal=$('#modal');modal.innerHTML=`<button class="close" aria-label="Close">×</button><h2>Edit ${esc(label)}</h2><p class="sub" style="margin:12px 0 18px">Updates linked Studio assignments and recorded progress. Original OMR records stay unchanged.</p><form id="masterEditForm"><div class="master-fields">${fields}</div><p id="masterEditError" role="alert" style="color:#ffaaaa"></p><div class="form-footer"><button type="button" id="cancelMasterEdit">Cancel</button><button class="primary">Save Changes</button></div></form>`;
 modal.querySelector('.close').onclick=()=>modal.close();$('#cancelMasterEdit').onclick=()=>modal.close();modal.showModal();
 $('#masterEditForm').onsubmit=e=>{e.preventDefault();if(accountRole!=='admin')return;const fail=msg=>$('#masterEditError').textContent=msg;
 let name=kind==='sessions'?`${Number($('#editStart').value)}-${Number($('#editEnd').value)}`:$('#editName').value.trim();if(!name)return fail('Enter a name.');if(kind==='boards'||kind==='sections')name=name.toUpperCase();
 if(kind==='sessions'&&Number($('#editEnd').value)!==Number($('#editStart').value)+1)return fail('End year must follow the start year.');
 if(['classes','sections'].includes(kind)&&/[-_]/.test(name))return fail('Do not use hyphens or underscores in this name.');
 const className=kind==='sections'?$('#editClass').value:null;
 if(m[kind].some((v,i)=>i!==index&&(kind==='sections'?v.className===className&&v.name.toLowerCase()===name.toLowerCase():(typeof v==='string'?v:v.name).toLowerCase()===name.toLowerCase())))return fail('This record already exists.');
 if(kind==='subjects'){
  const short=$('#editShort').value.trim();if(!short)return fail('Enter a short name.');if(m.subjects.some((s,i)=>i!==index&&s.short.toLowerCase()===short.toLowerCase()))return fail('This short name is already used.');
  for(const row of [...state.rows,...state.entries])if(row.subject===value.name)row.subject=name;
  for(const t of state.teachers)if(t.subject===value.name)t.subject=name;
  for(const list of Object.values(m.allocations))for(const a of list)if(a.subject===value.name)a.subject=name;
  if(subject===value.name)subject=name;if(typeof detailSelection!=='undefined'&&detailSelection?.subject===value.name)detailSelection.subject=name;
  delete shortSubjectNames[value.name];shortSubjectNames[name]=short;Object.assign(value,{name,short});
 }else if(kind==='sections'){renameMasterSection(value.className+'-'+value.name,className+'-'+name);Object.assign(value,{className,name});
 }else if(kind==='classes'){for(const s of m.sections.filter(s=>s.className===value)){renameMasterSection(value+'-'+s.name,name+'-'+s.name);s.className=name}m.classes[index]=name;if(mappingClass===value)mappingClass=name;
 }else if(kind==='boards'){for(const sec of sections())if(boardForSection(sec)===value)state.sectionBoards[sec]=name;m.boards[index]=name;if(selectedBoard===value)selectedBoard=name;
 }else{m.sessions[index]=name;if(value===(state.activeAcademicSession||'2026-2027'))state.activeAcademicSession=name;}
 if(session)session=state.teachers.find(t=>t.id===session.id)||session;save();modal.close();render();toast('Master record updated.');
 };
}
const masterBeforeEdit=renderMaster;
renderMaster=function(){masterBeforeEdit();for(const [kind,form] of Object.entries({boards:'masterBoard',sessions:'masterSession',classes:'masterClass',sections:'masterSection',subjects:'masterSubject'}))document.querySelector('#'+form)?.closest('.panel').querySelectorAll('.master-item').forEach((item,i)=>{const value=state.master[kind][i],label=typeof value==='string'?value:kind==='sections'?value.className+'-'+value.name:value.name,button=document.createElement('button');button.type='button';button.className='teacher-icon-button master-edit';button.title='Edit '+label;button.setAttribute('aria-label','Edit '+label);button.innerHTML=teacherActionIcons.edit;item.querySelector('.master-delete').before(button);button.onclick=()=>editMasterRecord(kind,i)})};
const masterEditStyle=document.createElement('style');masterEditStyle.textContent='.master-edit{margin-left:auto;flex-shrink:0}.master-edit+.master-delete{margin-left:0}.master-delete svg{fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}';document.head.append(masterEditStyle);
const renderBeforeAcademicSession=render;render=function(){renderBeforeAcademicSession();if(state.activeAcademicSession){const el=document.querySelector('.header-academic-year b');if(el)el.textContent=state.activeAcademicSession;document.querySelectorAll('#app .eyebrow').forEach(el=>{if(el.textContent.includes('ACADEMIC OPERATIONS'))el.textContent='ACADEMIC OPERATIONS · '+state.activeAcademicSession})}};
const deleteReasonBeforeSession=masterDeleteReason;masterDeleteReason=function(kind,value){if(kind==='sessions'&&value===(state.activeAcademicSession||'2026-2027'))return 'This is the current academic session.';if(kind==='sessions')return '';return deleteReasonBeforeSession(kind,value)};
render();
