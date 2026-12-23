const renderBeforeToolbar=render;
render=function(){
  renderBeforeToolbar();if(view!=='overview')return;
  const filters=$('#app>.filters'),toggle=$('.progress-view-toggle'),headingActions=$('#app>.heading .actions');
  if(!filters||!toggle)return;
  const toolbar=document.createElement('div');toolbar.className='dashboard-toolbar';filters.before(toolbar);toolbar.append(toggle);
  const classSection=filters.querySelector('.class-section-filters');if(classSection){classSection.querySelectorAll('.filter-field').forEach(field=>{[...field.childNodes].filter(n=>n.nodeType===3).forEach(n=>n.remove());});toolbar.append(classSection)}
  const sub=filters.querySelector('#dashboardSubject');if(sub)toolbar.append(sub);
  if(headingActions){headingActions.classList.add('toolbar-actions');toolbar.append(headingActions)}
  filters.remove();
};
const toolbarStyles=document.createElement('style');toolbarStyles.textContent=`
.dashboard-toolbar{display:flex;align-items:center;gap:10px;padding:16px 0 6px;border-top:1px solid var(--line);flex-wrap:wrap;margin-top:8px}
.dashboard-toolbar .progress-view-toggle{margin:0;gap:7px;flex-wrap:nowrap}.dashboard-toolbar .progress-view-toggle button{white-space:nowrap;padding:11px 13px;font-size:13px}
.dashboard-toolbar .class-section-filters{gap:10px;align-items:center;flex:1;min-width:260px}.dashboard-toolbar .filter-field{gap:0;flex:1}.dashboard-toolbar select{font-size:14px;min-height:44px;padding:10px 12px}.dashboard-toolbar .filter-field select{min-width:100px}.dashboard-toolbar .section-multiselect{min-width:125px;max-width:none}.dashboard-toolbar .section-multiselect summary{min-height:44px;padding-top:10px;padding-bottom:10px}.dashboard-toolbar>#dashboardSubject{flex:1;min-width:135px;max-width:190px}.dashboard-toolbar .toolbar-actions{gap:8px;margin-left:auto}.dashboard-toolbar .toolbar-actions button{white-space:nowrap;padding:11px 13px;font-size:13px}.dashboard-toolbar+.section-head{margin:17px 0 16px}.dashboard-toolbar+.section-head .tabs{margin-left:auto}.dashboard-toolbar+.section-head p{font-size:13px}
@media(min-width:1600px){.dashboard-toolbar{flex-wrap:nowrap}.dashboard-toolbar .class-section-filters{min-width:300px}.dashboard-toolbar .progress-view-toggle button{font-size:14px}}
@media(max-width:800px){.dashboard-toolbar .progress-view-toggle{width:100%}.dashboard-toolbar .progress-view-toggle button{flex:1;white-space:normal}.dashboard-toolbar .class-section-filters{width:auto;min-width:230px}.dashboard-toolbar .toolbar-actions{width:auto}.dashboard-toolbar+.section-head{flex-direction:row;flex-wrap:wrap}.dashboard-toolbar+.section-head .tabs{margin-left:0}.dashboard-toolbar .section-options{left:0;right:auto}}
@media(max-width:480px){.dashboard-toolbar .class-section-filters{width:100%;min-width:0}.dashboard-toolbar .toolbar-actions{width:100%}.dashboard-toolbar>#dashboardSubject{max-width:none}}
`;document.head.append(toolbarStyles);
render();
