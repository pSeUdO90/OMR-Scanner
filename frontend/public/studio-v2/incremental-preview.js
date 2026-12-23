// Read-only first paint. Detailed forms remain unavailable until the full workspace arrives.
let studioPreviewData=null,studioPreviewPending=false,studioPreviewGeneration=0;
function studioDetailsLoaded(){return typeof cloudLoaded!=='undefined'?cloudLoaded:typeof academicLoaded!=='undefined'&&academicLoaded;}
function displayStudioPreview(data){
 if(studioDetailsLoaded()||!data?.preview)return;
 studioPreviewData=data.preview;studioPreviewPending=true;accountRole=data.role;unlockStudio();const generation=++studioPreviewGeneration;const sections=data.preview.sections||[];
 const app=document.querySelector('#app');app.innerHTML=title('Syllabus progress','Section summaries are ready. Detailed topics load in the background.')+'<div class="notice" role="status"><span id="studioIncrementalStatus">Loading detailed topics…</span> <progress aria-label="Loading detailed syllabus topics"></progress></div><p class="sub">'+sections.length+' sections · '+Number(data.preview.topics||0).toLocaleString()+' planning topics</p><div class="section-grid" id="studioPreviewGrid"></div><button id="studioPreviewMore" class="secondary">Load more sections</button>';
 let shown=0,observer;const grid=document.getElementById('studioPreviewGrid'),more=document.getElementById('studioPreviewMore');
 function append(){if(generation!==studioPreviewGeneration||!studioPreviewPending){observer?.disconnect();return;}const chunk=sections.slice(shown,shown+6);grid.insertAdjacentHTML('beforeend',chunk.map(section=>'<section class="section-group"><div class="section-group-heading"><h2>'+esc(section.name)+'</h2></div><div class="subject-table">'+section.subjects.map(subject=>'<div class="subject-row"><span class="subject-row-name"><strong>'+esc(subject.name)+'</strong><small>'+subject.total+' chapters</small></span><span class="subject-row-count">'+subject.completed+'/'+subject.total+'</span><span class="badge pending">'+(subject.running?'Running':subject.total&&subject.completed===subject.total?'Complete':'Pending')+'</span></div>').join('')+'</div></section>').join(''));shown+=chunk.length;more.hidden=shown>=sections.length;if(more.hidden)observer?.disconnect();}
 more.onclick=append;append();if(window.IntersectionObserver&&!more.hidden){observer=new IntersectionObserver(entries=>{if(entries.some(entry=>entry.isIntersecting))append();},{rootMargin:'160px'});observer.observe(more);}
}
const renderBeforeIncrementalPreview=render;
render=function(){if(studioPreviewPending&&!studioDetailsLoaded())return;studioPreviewPending=false;studioPreviewGeneration++;return renderBeforeIncrementalPreview();};
