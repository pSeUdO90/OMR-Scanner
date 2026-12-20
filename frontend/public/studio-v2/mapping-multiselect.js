function enhanceTeacherMultiselect(){
  document.querySelectorAll('select[data-mapping-teacher]').forEach(select=>{
    if(select.dataset.enhanced)return;select.dataset.enhanced='true';select.hidden=true;
    const index=select.dataset.mappingTeacher,details=document.createElement('details');details.className='mapping-multi';const summary=document.createElement('summary'),list=document.createElement('div');list.className='mapping-multi-list';details.append(summary,list);select.after(details);
    function refresh(){const names=[...select.selectedOptions].map(o=>o.textContent);summary.textContent=names.join(', ')||'Select Teachers';summary.title=names.join(', ');details.classList.toggle('mapping-disabled',select.disabled);list.querySelectorAll('input').forEach(input=>input.disabled=select.disabled)}
    [...select.options].filter(o=>o.value&&!o.disabled).forEach(option=>{const label=document.createElement('label'),checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.checked=option.selected;label.append(checkbox,document.createTextNode(option.textContent));list.append(label);checkbox.onchange=()=>{option.selected=checkbox.checked;refresh()}});
    if(!list.children.length)list.textContent='Create a teacher for this subject first.';
    details.addEventListener('click',e=>{if(select.disabled){e.preventDefault();details.open=false}});document.querySelector(`[data-mapping-subject="${index}"]`)?.addEventListener('change',()=>{details.open=false;refresh()});refresh();
  });
}
const masterBeforeTeacherMultiselect=renderMaster;
document.addEventListener('click',event=>{
  document.querySelectorAll('.mapping-multi[open]').forEach(dropdown=>{if(!dropdown.contains(event.target))dropdown.open=false});
});
document.addEventListener('keydown',event=>{if(event.key==='Escape')document.querySelectorAll('.mapping-multi[open]').forEach(dropdown=>dropdown.open=false)});
renderMaster=function(){masterBeforeTeacherMultiselect();enhanceTeacherMultiselect();$('#mappingClass')?.addEventListener('change',enhanceTeacherMultiselect);$('#mappingSection')?.addEventListener('change',enhanceTeacherMultiselect)};
const mappingMultiStyles=document.createElement('style');mappingMultiStyles.textContent=`.mapping-multi{position:relative;min-width:0}.mapping-multi summary{border:1px solid var(--line);background:var(--field);border-radius:7px;padding:12px;font-size:14px;cursor:pointer;line-height:1.4}.mapping-multi-list{position:absolute;top:calc(100% + 5px);left:0;right:0;padding:10px 13px;background:var(--panel);border:1px solid var(--accent-border);border-radius:8px;box-shadow:0 10px 25px #0008;z-index:10;max-height:240px;overflow:auto}.mapping-multi-list label{padding:8px 0!important;font-size:14px}.mapping-multi-list input{width:17px;height:17px;accent-color:var(--green)}.mapping-disabled{opacity:.45}.mapping-disabled summary{cursor:not-allowed}.mapping-row select[hidden]{display:none!important}`;document.head.append(mappingMultiStyles);
