const collectorNav=document.createElement('button');collectorNav.dataset.view='collector';collectorNav.innerHTML='<span class="nav-icon">▤</span>Syllabus Collector';document.querySelector('[data-view="syllabus"]').after(collectorNav);collectorNav.onclick=()=>go('collector');
let collectorFrame=null;
const renderBeforeCollector=render;
render=function(){
  if(view!=='collector'){if(collectorFrame?.isConnected)collectorFrame.remove();renderBeforeCollector();return}
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view==='collector'));$('#breadcrumb').textContent='Syllabus Collector';
  if(collectorFrame?.isConnected)return;
  $('#app').innerHTML=title('Syllabus Collector','Connected to the existing GV OMR question-tagging service.')+'<div class="notice">Sign in using your OMR teacher account. Saved question tags are stored in the academic portal database. To bring a syllabus into this progress tracker, choose its version and click <b>Use Syllabus in Progress</b>. Importing syllabus does not mark lessons as taught.</div><div id="collectorImport"></div><div id="collectorHost"></div>';
  if(!collectorFrame){collectorFrame=document.createElement('iframe');collectorFrame.title='GV OMR Syllabus Collector';collectorFrame.src=GV_ONLINE_BASE+'collector/';collectorFrame.style.cssText='width:100%;height:78vh;min-height:650px;border:1px solid var(--line);border-radius:12px;background:#fff';}$('#collectorHost').append(collectorFrame);
};
window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==collectorFrame?.contentWindow||event.data?.type!=='gv-omr-syllabus')return;
  if(workspaceRole!=='admin')return toast('Syllabus imports are available in Admin View.');
  const catalog=event.data.catalog;if(!catalog?.syllabus||!Array.isArray(catalog.syllabus.nodes)||!Array.isArray(catalog.subjects))return toast('Invalid OMR syllabus data.');
  const nodes=catalog.syllabus.nodes,chapters=nodes.filter(n=>n.level==='chapter');const box=$('#collectorImport');box.className='panel';box.style.marginBottom='20px';
  box.innerHTML=`<h2>Import ${esc(catalog.syllabus.name)} · ${esc(catalog.syllabus.version)}</h2><p class="sub">${chapters.length} chapters · ${nodes.length} concepts. Select destination sections. Existing progress and submissions are preserved; matching rows are skipped.</p><div class="collector-targets">${sections().map(sec=>`<label><input type="checkbox" data-collector-section value="${esc(sec)}">${esc(sectionLabel(sec))} · ${campusForSection(sec)}</label>`).join('')}</div><button class="primary" id="importOmrSyllabus">Import Syllabus</button><p class="sub" style="margin-top:12px">Chapter class metadata is matched to each destination class. Period allocations remain unset until supplied. OMR concept IDs are retained.</p>`;
  $('#importOmrSyllabus').onclick=()=>{
    const targets=[...box.querySelectorAll('[data-collector-section]:checked')].map(x=>x.value);if(!targets.length)return toast('Select at least one destination section.');
    let added=0,skipped=0;const keys=new Set(state.rows.map(r=>JSON.stringify([r.section,r.subject,r.chapter,r.topic,r.subtopic])));
    for(const sec of targets)for(const chapter of chapters){if(chapter.class_name&&String(chapter.class_name).trim()!==classOf(sec))continue;const subject=catalog.subjects.find(s=>s.id===chapter.subject_id)?.name;if(!subject)continue;const topics=nodes.filter(n=>n.parent_id===chapter.id&&n.level==='topic');
      for(const topic of topics.length?topics:[null]){const subs=topic?nodes.filter(n=>n.parent_id===topic.id&&n.level==='subtopic'):[];for(const sub of subs.length?subs:[null]){
        const row={section:sec,subject,chapter:chapter.name,topic:topic?.name||'Whole Chapter',subtopic:sub?.name||'Whole Topic',status:'Pending',chapterPeriods:null,topicPeriods:null,source:'gv-omr',sourceSyllabusId:catalog.syllabus.id,sourceVersion:catalog.syllabus.version,sourceChapterId:chapter.id,sourceTopicId:topic?.id||null,sourceSubtopicId:sub?.id||null};const key=JSON.stringify([row.section,row.subject,row.chapter,row.topic,row.subtopic]);if(keys.has(key)){skipped++;continue}keys.add(key);row.id=crypto.randomUUID();state.rows.push(row);added++;
      }}
    }
    syncMaster();save();toast(`${added} syllabus rows imported; ${skipped} existing rows preserved. Allot imported subjects in Master.`);box.innerHTML=`<h2>Import Complete</h2><p>${added} rows added. ${skipped} matching rows preserved. Teacher assignments can be configured in Master → Subject & Teacher Mapping.</p>`;
  };
  box.scrollIntoView({behavior:'smooth',block:'start'});
});
const collectorStyles=document.createElement('style');collectorStyles.textContent='.collector-targets{display:flex;flex-wrap:wrap;gap:15px;margin:18px 0}.collector-targets label{display:flex;gap:8px;align-items:center;font-size:13px}.collector-targets input{margin:0;width:16px;height:16px;accent-color:var(--green)}';document.head.append(collectorStyles);render();
