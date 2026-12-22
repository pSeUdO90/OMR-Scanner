// Only full workspaces can be edited or saved. Read views use bounded server responses.
let studioViewLoad=null,studioViewRenderWait=null;
function studioDataReadyForView(target){return cloudLoaded||(cloudLightReady&&cloudWorkspaceMode===target&&['overview','syllabus','collector'].includes(target));}
function ensureStudioDataForView(target){
 if(studioDataReadyForView(target))return Promise.resolve();
 if(studioViewLoad)return studioViewLoad.then(()=>ensureStudioDataForView(target));
 const request=(async()=>{if(!cloudLoaded)cloudBlocked=false;await authenticatedBootstrap({view:target,full:!['overview','syllabus','collector'].includes(target)});})();
 const tracked=request.finally(()=>{if(studioViewLoad===tracked)studioViewLoad=null;});studioViewLoad=tracked;return tracked;
}
function showStudioViewLoading(target){
 if(studioViewRenderWait)return;
 $('#app').innerHTML='<div class="panel"><p role="status">Loading this workspace…</p><progress aria-label="Loading workspace"></progress></div>';
 const request=ensureStudioDataForView(target);studioViewRenderWait=request;
 request.then(()=>{if(studioViewRenderWait===request)studioViewRenderWait=null;render();}).catch(error=>{
  if(studioViewRenderWait===request)studioViewRenderWait=null;
  if(error.status===401){lockStudio('Your session expired. Return to Academic Studio to sign in.');parent.postMessage({type:'academic-auth-required'},location.origin);return;}
  $('#app').innerHTML='<div class="panel"><p class="error" role="alert">'+esc(error.message||'The workspace could not load.')+'</p><button id="studioDataRetry">Retry connection</button></div>';
  $('#studioDataRetry').onclick=()=>showStudioViewLoading(view);
 });
}
const offerBeforeDemandWorkspace=offerOmrImport;
offerOmrImport=async function(catalog){
 try{if(!cloudLoaded){cloudIndicator('Loading planning records…');await ensureStudioDataForView('settings');}return offerBeforeDemandWorkspace(catalog);}
 catch(error){toast(error.message||'Planning records could not load. No syllabus was imported.');}
};
const chaptersBeforeDemandWorkspace=showChapters;
showChapters=async function(name){const selected=section;try{await ensureStudioDataForView('detail');const previous=section;section=selected;chaptersBeforeDemandWorkspace(name);section=previous;}catch(error){toast(error.message);}};
const renderBeforeDemandExport=render;
render=function(){renderBeforeDemandExport();if(view==='overview'&&!cloudLoaded){const button=$('#dashboardExport');if(button){button.onclick=async()=>{button.disabled=true;button.textContent='Loading report…';try{await ensureStudioDataForView('settings');render();$('#dashboardExport')?.click();}catch(error){toast(error.message);button.disabled=false;button.textContent='Export Report';}};}}};
