let studioAuthenticated=false,accountRole=null;
const sessionStatus=document.createElement('section');sessionStatus.id='academicSessionStatus';sessionStatus.innerHTML='<p role="status" id="academicSessionMessage">Opening shared workspace…</p><button id="academicSessionRetry" hidden>Retry connection</button>';document.body.append(sessionStatus);
function lockStudio(message='Opening shared workspace…'){studioAuthenticated=false;document.body.classList.add('studio-locked');document.body.classList.remove('academic-ready');document.getElementById('academicSessionMessage').textContent=message;document.getElementById('academicSessionRetry').hidden=message==='Opening shared workspace…';}
function unlockStudio(){studioAuthenticated=true;document.body.classList.remove('studio-locked');document.body.classList.add('academic-ready');}
const importBeforeLogin=importOmrMetadata;
importOmrMetadata=async function(data){accountRole=data.role||'teacher';await importBeforeLogin(data);unlockStudio();document.body.classList.toggle('account-teacher',accountRole!=='admin')};
async function authenticatedBootstrap(options={}){
 const requested=options.view||window.academicRequestedView||new URLSearchParams(location.search).get('view')||'overview';
 const light=!options.full&&!cloudLoaded&&['overview','syllabus','collector'].includes(requested);
 const query=new URLSearchParams({action:'bootstrap'});
 if(light){query.set('workspace_view',requested);if(requested==='syllabus'){query.set('section',section||'');query.set('subject',subject||'All Subjects');query.set('limit',String(syllabusPageSize));query.set('offset',String(syllabusPage*syllabusPageSize));query.set('search',syllabusSearch);query.set('status',syllabusStatus);}}
 else query.set('include_state','1');
 const response=await fetch(GV_ONLINE_API+'?'+query,{credentials:'same-origin',cache:'no-store'});const result=await response.json();
 if(!response.ok||!result.ok)throw Object.assign(Error(result.error||result.detail||'Unable to open the shared workspace.'),{status:response.status});await importOmrMetadata(result);return result;
}
const renderNativeBeforeLogin=renderNativeCollector;
renderNativeCollector=function(){if(!studioAuthenticated)return;renderNativeBeforeLogin();};
async function openAcademicSession(){lockStudio();try{
 if(typeof cloudBlocked!=='undefined')cloudBlocked=false;
 const requested=window.academicRequestedView||new URLSearchParams(location.search).get('view')||'overview';
 if(['overview','syllabus','collector'].includes(requested)){await authenticatedBootstrap({view:requested});}
 else{const preview=fetch(GV_ONLINE_API+'?action=preview',{cache:'no-store'}).then(async response=>{if(response.ok)displayStudioPreview(await response.json());}).catch(()=>{});const cachedRead=typeof studioReadCache==='function'?await Promise.race([studioReadCache(),new Promise(resolve=>setTimeout(()=>resolve(null),200))]):null;if(!cachedRead?.value)await preview;await authenticatedBootstrap({full:true});}
 workspaceRole=accountRole==='admin'?'admin':'teacher';document.body.classList.toggle('teacher-workspace',workspaceRole==='teacher');view=workspaceRole==='admin'?'overview':'teacherdashboard';render();
 }catch(error){lockStudio(error.status===401?'Your session has expired. Return to Academic Studio to sign in.':error.message||'Connection unavailable. Check the main computer and retry.');if(error.status===401)parent.postMessage({type:'academic-auth-required'},location.origin);}}

document.getElementById('academicSessionRetry').onclick=()=>void openAcademicSession();
const sharedSessionStyle=document.createElement('style');sharedSessionStyle.textContent='body.studio-locked>aside,body.studio-locked>main,body.studio-locked>dialog,body.studio-locked>.toast{display:none!important}#academicSessionStatus{display:none;padding:40px 24px;color:var(--muted);font-size:14px}body.studio-locked #academicSessionStatus{display:block}#academicSessionRetry[hidden]{display:none}.native-collector [data-omr-id=login],.native-collector [data-omr-id=logout],.collector-session-bar button,#unifiedSignin,#unifiedSignout,#studioLogout{display:none!important}';document.head.append(sharedSessionStyle);
lockStudio();if(document.readyState!=='complete')window.addEventListener('DOMContentLoaded',()=>void openAcademicSession(),{once:true});else queueMicrotask(()=>void openAcademicSession());
