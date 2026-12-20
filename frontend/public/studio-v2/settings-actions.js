const settingsBeforeDashboardActions=settings;
settings=function(){
  settingsBeforeDashboardActions();
  const panel=document.createElement('section');panel.className='panel';panel.style.marginBottom='22px';
  panel.innerHTML='<h2>Reports & Progress</h2><p class="sub" style="margin:8px 0 16px">Export syllabus progress for the selected dashboard filters, or record a daily teaching update.</p><div class="actions"><button id="settingsExportReport">⇩ &nbsp; Export Report</button><button class="primary" id="settingsAddProgress">＋ &nbsp; Add Progress</button></div>';
  $('#app>.heading').after(panel);
  $('#settingsExportReport').onclick=()=>{const rows=dashboardRows(),cols=['section','subject','chapter','topic','subtopic','status','chapterPeriods','topicPeriods'];download('GV_Syllabus_Report.csv','\ufeff'+csv([cols,...rows.map(r=>cols.map(k=>/^[=+@-]/.test(String(r[k]??''))?"'"+r[k]:r[k]))]));toast('Syllabus progress report exported.')};
  $('#settingsAddProgress').onclick=()=>go('entry');
};
const renderBeforeSettingsActions=render;
render=function(){renderBeforeSettingsActions();if(view==='overview')$('.dashboard-toolbar .toolbar-actions')?.remove()};
render();
