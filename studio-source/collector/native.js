import {blank,parseRange,subjectFor,trail,withPrimary} from './logic.js';
export async function mountCollector(root,hooks={}){


const $=id=>root.querySelector('[data-omr-id="'+id+'"], [id="'+id+'"]'),state={catalog:null,teacher:null,csrf:'',revision:0,entries:new Map(),dirty:new Set(),page:0,busy:false,requestId:null};

let dialogQuestion=0,dialogDraft=null;

function message(text,error=false){$('message').textContent=text;$('message').className=error?'error':'success';}

async function api(action,data){const response=await fetch(new URL('../'+(['bootstrap','load','save'].includes(action)?'collector.php':'api.php')+'?action='+encodeURIComponent(action),import.meta.url).href,{method:data?'POST':'GET',headers:data?{'Content-Type':'application/json','X-CSRF-Token':state.csrf}:{},credentials:'same-origin',body:data?JSON.stringify(data):undefined});let value;try{value=await response.json();}catch{throw Error('The server could not respond. Check PHP configuration.');}if(!response.ok||!value.ok)throw Error(value.error||'Request failed.');return value;}

const exam=()=>state.catalog?.exams.find(e=>String(e.id)===$('exam').value);

const syllabus=()=>state.catalog?.syllabi.find(c=>String(c.id)===$('syllabus').value);

const nodes=()=>syllabus()?.nodes||[];

const entry=q=>state.entries.get(q)||blank(q);

const allowed=q=>{const s=subjectFor(exam(),q);return s&&state.teacher.subject_ids.includes(s);};

function options(select,rows,label,placeholder,selected=''){select.replaceChildren();if(placeholder!==null)select.add(new Option(placeholder,''));for(const r of rows)select.add(new Option(label(r),String(r.id)));select.value=String(selected??'');}

function subjectName(id){return state.catalog.subjects.find(s=>s.id===id)?.name||'Unassigned';}

function picker(prefix,subjectIds,initial,onChange){const ss=$(prefix+'Subject'),cc=$(prefix+'Chapter'),tt=$(prefix+'Topic'),uu=$(prefix+'Subtopic');const paths=trail(nodes(),initial);const current=paths.at(-1);options(ss,state.catalog.subjects.filter(s=>subjectIds.includes(s.id)),s=>s.name,'Choose subject',current?.subject_id||subjectIds[0]);

 const chapters=()=>{options(cc,nodes().filter(n=>n.level==='chapter'&&n.subject_id===Number(ss.value)),n=>[n.name,n.class_name&&'Class '+n.class_name,n.branch,n.unit].filter(Boolean).join(' · '),'Choose chapter');topics();};

 const topics=()=>{tt.dataset.parentEmpty=String(!cc.value);tt.disabled=!cc.value;options(tt,nodes().filter(n=>n.parent_id===Number(cc.value)),n=>n.name,'Whole chapter');subtopics();};

 const subtopics=()=>{uu.dataset.parentEmpty=String(!tt.value);uu.disabled=!tt.value;options(uu,nodes().filter(n=>n.parent_id===Number(tt.value)),n=>n.name,'Whole topic');};

 chapters();for(const n of paths){if(n.level==='chapter'){cc.value=String(n.id);topics();}if(n.level==='topic'){tt.value=String(n.id);subtopics();}if(n.level==='subtopic')uu.value=String(n.id);}

 const value=()=>Number(uu.value||tt.value||cc.value)||null;ss.onchange=()=>{chapters();onChange(value());};cc.onchange=()=>{topics();onChange(value());};tt.onchange=()=>{subtopics();onChange(value());};uu.onchange=()=>onChange(value());return value;

}

function rowPicker(q,cell,id){const assigned=subjectFor(exam(),q),current=trail(nodes(),id);const path=current.at(-1);const selects=['Subject','Chapter','Topic','Subtopic'].map((label,index)=>{const td=document.createElement('td'),s=document.createElement('select');s.id=`q${q}${label}`;s.setAttribute('aria-label',`${label} for Q${q}`);td.append(s);cell.append(td);return s;});

 picker(`q${q}`,[assigned],path?.id||null,id=>{update(q,withPrimary(entry(q),id));});

 if(entry(q).concept_ids.length>1){const hint=document.createElement('small');hint.textContent=`${entry(q).concept_ids.length} linked concepts`;selects[3].parentElement.append(hint);}

}

function update(q,value){if(!state.dirty.has(q)&&state.dirty.size>=300){message('Save the current 300 changes before editing more questions.',true);return;}state.entries.set(q,value);state.dirty.add(q);state.requestId=null;render();}

function render(){for(const control of $('workspace').querySelectorAll('input,select,button'))control.disabled=state.busy||control.dataset.parentEmpty==='true';if(!exam()||!syllabus()){for(const id of ['save','download','previous','next','applyBatch'])$(id).disabled=true;return;}const search=$('search').value.trim().toLowerCase(),filter=$('status').value,sid=Number($('subjectFilter').value);const all=Array.from({length:exam().total_questions},(_,i)=>i+1).filter(allowed);const rows=all.filter(q=>{const v=entry(q);const text=`q${q} ${q} ${v.note} ${v.concept_ids.map(id=>nodes().find(n=>n.id===id)?.path||'').join(' ')}`.toLowerCase();return (!sid||subjectFor(exam(),q)===sid)&&(!search||text.includes(search))&&(filter!=='untagged'||!v.concept_ids.length)&&(filter!=='linked'||v.concept_ids.length>1)&&(filter!=='changed'||state.dirty.has(q));});

 state.page=Math.max(0,Math.min(state.page,Math.max(0,Math.ceil(rows.length/25)-1)));$('questions').replaceChildren();for(const q of rows.slice(state.page*25,state.page*25+25)){const tr=document.createElement('tr');tr.className=state.dirty.has(q)?'changed':'';const num=document.createElement('td');num.textContent=`Q${q}`;tr.append(num);$('questions').append(tr);rowPicker(q,tr,entry(q).primary_concept_id);const td=document.createElement('td'),button=document.createElement('button');button.className='secondary';button.textContent='More';button.setAttribute('aria-label',`More options for Q${q}`);button.onclick=()=>openMore(q);td.append(button);tr.append(td);$('questions').append(tr);}

 if(!rows.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=6;td.textContent='No questions match these filters, or no subject range is allotted to you.';tr.append(td);$('questions').append(tr);}

 $('progress').textContent=`${all.filter(q=>entry(q).concept_ids.length).length}/${all.length} tagged · ${state.dirty.size} unsaved changes · Your allotted subjects only`;$('pageLabel').textContent=`Page ${state.page+1} of ${Math.max(1,Math.ceil(rows.length/25))}`;$('previous').disabled=state.page===0;$('next').disabled=(state.page+1)*25>=rows.length;$('save').disabled=state.busy||!state.dirty.size;if(state.busy)for(const control of $('workspace').querySelectorAll('input,select,button'))control.disabled=true;

}

function drawLinked(){const container=$('linkedList');container.replaceChildren();for(const id of dialogDraft.concept_ids){const div=document.createElement('div');div.className='linked-item';const text=document.createElement('span');text.textContent=(id===dialogDraft.primary_concept_id?'Primary · ':'Linked · ')+(nodes().find(n=>n.id===id)?.path||id);const primary=document.createElement('button');primary.className='secondary';primary.textContent='Make primary';primary.onclick=()=>{dialogDraft.primary_concept_id=id;drawLinked();};const remove=document.createElement('button');remove.className='secondary';remove.textContent='Remove';remove.onclick=()=>{dialogDraft.concept_ids=dialogDraft.concept_ids.filter(n=>n!==id);if(dialogDraft.primary_concept_id===id)dialogDraft.primary_concept_id=dialogDraft.concept_ids[0]||null;drawLinked();};div.append(text,primary,remove);container.append(div);}}

function openMore(q){dialogQuestion=q;dialogDraft=structuredClone(entry(q));$('moreTitle').textContent=`Q${q} · Linked concepts & options`;$('difficulty').value=dialogDraft.difficulty;$('skill').value=dialogDraft.skill;$('note').value=dialogDraft.note;$('suggestion').value=dialogDraft.suggestion||'';drawLinked();const value=picker('link',[subjectFor(exam(),q)],null,()=>{});$('addLinked').onclick=()=>{const id=value();if(!id)return;if(dialogDraft.concept_ids.length>=12){message('A question can contain at most 12 concepts.',true);return;}if(!dialogDraft.concept_ids.includes(id))dialogDraft.concept_ids.push(id);dialogDraft.primary_concept_id??=id;drawLinked();};$('more').showModal();}

async function load(){if(!exam()||!syllabus()){$('questions').replaceChildren();return;}state.busy=true;render();try{const result=await api('load',{exam_id:exam().id,syllabus_id:syllabus().id});state.entries=new Map(result.questions.map(q=>[q.question_no,q]));state.revision=result.revision;state.dirty.clear();state.requestId=null;state.page=0;picker('batch',state.teacher.subject_ids,null,()=>{});render();}catch(e){message(e.message,true);}finally{state.busy=false;render();}}

async function start(){const result=await api('bootstrap');state.catalog=result.catalog;state.teacher=result.teacher;state.csrf=result.csrf;$('login').classList.add('hidden');$('workspace').classList.remove('hidden');$('logout').classList.remove('hidden');$('teacher').textContent=state.teacher.name;options($('exam'),state.catalog.exams,e=>`${e.name} · ${e.exam_date}`,state.catalog.exams.length?'Choose exam':'No allotted exams');options($('syllabus'),state.catalog.syllabi,c=>`${c.name} · ${c.class_name} · ${c.version}`,'Choose syllabus');options($('subjectFilter'),state.catalog.subjects.filter(s=>state.teacher.subject_ids.includes(s.id)),s=>s.name,'All subjects');render();await hooks.onAuthenticated?.({teacher:{...state.teacher,subject_ids:result.account_subject_ids??state.teacher.subject_ids},catalog:state.catalog,role:result.role,admin_connection_pending:result.admin_connection_pending});}

$('loginForm').onsubmit=async e=>{e.preventDefault();try{await api('login',{email:$('email').value,password:$('password').value});$('password').value='';await start();message('Choose an exam and syllabus to start tagging.');}catch(err){message(err.message,true);}};

$('logout').onclick=async()=>{if(state.dirty.size&&!confirm('Discard unsaved changes and sign out?'))return;try{await api('logout',{});state.dirty.clear();hooks.onLogout?.();location.reload();}catch(e){message(e.message,true);}};

$('exam').onchange=async()=>{if(state.dirty.size&&!confirm('Discard unsaved changes and change exam?')){$('exam').value=String(state.lastExam||'');return;}state.lastExam=$('exam').value;const cid=exam()?.syllabus_id;options($('syllabus'),state.catalog.syllabi.filter(c=>!cid||c.id===cid),c=>`${c.name} · ${c.class_name} · ${c.version}`,'Choose syllabus',cid||'');state.lastSyllabus=$('syllabus').value;await load();};

$('syllabus').onchange=async()=>{if(state.dirty.size&&!confirm('Discard unsaved changes and change syllabus?')){$('syllabus').value=String(state.lastSyllabus||'');return;}state.lastSyllabus=$('syllabus').value;await load();};

for(const id of ['search','status','subjectFilter'])$(id).addEventListener(id==='search'?'input':'change',()=>{state.page=0;render();});$('previous').onclick=()=>{state.page--;render();};$('next').onclick=()=>{state.page++;render();};

$('applyMore').onclick=()=>{dialogDraft.difficulty=$('difficulty').value;dialogDraft.skill=$('skill').value;dialogDraft.note=$('note').value.trim();dialogDraft.suggestion=$('suggestion').value.trim();update(dialogQuestion,dialogDraft);$('more').close();};$('clearTags').onclick=()=>{dialogDraft=blank(dialogQuestion);$('difficulty').value='unspecified';$('skill').value='unspecified';$('note').value='';$('suggestion').value='';drawLinked();};

$('applyBatch').onclick=()=>{try{const id=Number($('batchSubtopic').value||$('batchTopic').value||$('batchChapter').value);if(!id)throw Error('Choose a chapter, topic or subtopic.');const qs=parseRange($('range').value,exam().total_questions);if(qs.some(q=>!allowed(q)||subjectFor(exam(),q)!==Number($('batchSubject').value)))throw Error('All chosen questions must belong to this allotted subject.');if(new Set([...state.dirty,...qs]).size>300)throw Error('Save the current changes first. A save can contain up to 300 questions.');if(!confirm(`Replace concept tags for ${qs.length} questions?`))return;for(const q of qs){state.entries.set(q,{...entry(q),concept_ids:[id],primary_concept_id:id});state.dirty.add(q);}state.requestId=null;render();message(`Applied concept to ${qs.length} questions. Save changes to submit.`);}catch(e){message(e.message,true);}};

$('save').onclick=async()=>{state.busy=true;render();const questions=[...state.dirty].map(entry);state.requestId??=crypto.randomUUID();try{const result=await api('save',{submission_id:state.requestId,catalog_version:state.catalog.version,exam_id:exam().id,syllabus_id:syllabus().id,expected_revision:state.revision,questions});state.revision=result.revision;state.dirty.clear();state.requestId=null;message(`Saved ${questions.length} question${questions.length===1?'':'s'} to this website. Receipt: ${result.receipt}`);}catch(e){message(e.message+' Your edits are still on this page. Retry Save or download a copy.',true);}finally{state.busy=false;render();}};

$('download').onclick=()=>{const content={schema:'gv-omr-question-tags-v1',exam_id:exam()?.id,curriculum_id:syllabus()?.id,questions:[...state.entries.values()]};const url=URL.createObjectURL(new Blob([JSON.stringify(content,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='question-tags.json';a.click();URL.revokeObjectURL(url);};

window.addEventListener('beforeunload',e=>{if(state.dirty.size){e.preventDefault();e.returnValue='';}});

await start().catch(()=>hooks.onNeedsLogin?.());

const useSyllabus=document.createElement('button');useSyllabus.textContent='Use Syllabus in Progress';useSyllabus.className='secondary';root.querySelector('.action-bar>div').prepend(useSyllabus);useSyllabus.onclick=()=>{if(!syllabus())return message('Choose a syllabus version first.',true);hooks.onUseSyllabus?.({subjects:state.catalog.subjects,syllabus:syllabus()})};
return {isAuthenticated:()=>!!state.teacher,signOut:()=>$('logout').click(),refresh:()=>start()};
}
