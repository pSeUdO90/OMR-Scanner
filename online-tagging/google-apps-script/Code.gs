/* GV OMR online collection. Install in a NEW standalone Apps Script project.
 * Script Properties: SHARED_SECRET and PUBLISH_SECRET (different random secrets).
 * setup() opens the new private spreadsheet supplied with this package.
 */
const TAG_HEADERS=['Timestamp','Submission ID','Batch digest','Exam ID','Exam name','Syllabus ID','Syllabus name','Syllabus version','Question','Teacher email','Teacher name','Primary concept ID','Concept IDs','Concept paths','Difficulty','Skill','Note','Catalog version','Entry JSON'];
function setup(){
  const p=PropertiesService.getScriptProperties();
  if((p.getProperty('SHARED_SECRET')||'').length<32||(p.getProperty('PUBLISH_SECRET')||'').length<32)throw Error('Set two different secrets of at least 32 characters in Script Properties first.');
  if(p.getProperty('SHARED_SECRET')===p.getProperty('PUBLISH_SECRET'))throw Error('Use separate relay and publishing secrets.');
  let id=p.getProperty('SPREADSHEET_ID')||'1rgIN8v8HS3v83Ek4itCa2hMN1p3Wgg1Dtz4KxynNz6c';p.setProperty('SPREADSHEET_ID',id);if(!id){const ss=SpreadsheetApp.create('GV OMR · Online Question Tagging');id=ss.getId();p.setProperty('SPREADSHEET_ID',id);}
  const ss=SpreadsheetApp.openById(id);
  ensureSheet_(ss,'Question Tags',TAG_HEADERS);
  ensureSheet_(ss,'Exams',['Exam ID','Exam name','Date','Status','Questions','Syllabus ID','Subject ranges']);
  ensureSheet_(ss,'Syllabus',['Syllabus ID','Syllabus name','Version','Concept ID','Subject','Class','Branch','Unit','Level','Parent ID','Concept','Path']);
  ensureSheet_(ss,'Catalog Versions',['Version','Chunk','Total chunks','JSON chunk']);
  console.log(ss.getUrl());return ss.getUrl();
}
function ensureSheet_(ss,name,headers){let s=ss.getSheetByName(name);if(!s)s=ss.insertSheet(name);if(s.getMaxColumns()<headers.length)s.insertColumnsAfter(s.getMaxColumns(),headers.length-s.getMaxColumns());if(!s.getLastRow()){s.getRange(1,1,1,headers.length).setValues([headers]);s.setFrozenRows(1);s.getRange(1,1,1,headers.length).setBackground('#137f89').setFontColor('#ffffff').setFontWeight('bold');}else if(JSON.stringify(s.getRange(1,1,1,headers.length).getValues()[0])!==JSON.stringify(headers))throw Error('Unexpected headers in '+name+'. Restore the original headers before continuing.');return s;}
function json_(value){return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);}
function hex_(bytes){return bytes.map(b=>('0'+((b+256)%256).toString(16)).slice(-2)).join('');}
function digest_(text){return hex_(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,text,Utilities.Charset.UTF_8));}
function equal_(a,b){if(typeof a!=='string'||typeof b!=='string'||a.length!==b.length)return false;let mismatch=0;for(let i=0;i<a.length;i++)mismatch|=a.charCodeAt(i)^b.charCodeAt(i);return mismatch===0;}
function text_(value){const s=String(value??'');return /^[=+\-@\t\r]/.test(s)?"'"+s:s;}
function doGet(){return json_({ok:false,error:'Use the authenticated OMR collection service.'});}
function doPost(e){
  let lock;
  try{
    if(!e?.postData?.contents||e.postData.contents.length>15000000)throw Error('Invalid or oversized request.');
    const envelope=JSON.parse(e.postData.contents),timestamp=envelope.timestamp;
    if(!Number.isInteger(timestamp)||Math.abs(Date.now()/1000-timestamp)>300)throw Error('Expired request.');
    const raw=Utilities.newBlob(Utilities.base64Decode(envelope.payload)).getDataAsString('UTF-8'),payload=JSON.parse(raw),p=PropertiesService.getScriptProperties();
    const publishing=payload.action==='publish_catalog';
    const secret=p.getProperty(publishing?'PUBLISH_SECRET':'SHARED_SECRET')||'';
    if(secret.length<32||!equal_(envelope.signature,hex_(Utilities.computeHmacSha256Signature(timestamp+'.'+envelope.payload,secret,Utilities.Charset.UTF_8))))throw Error('Unauthorised request.');
    if(!['publish_catalog','catalog','load','save'].includes(payload.action))throw Error('Unknown operation.');
    const id=p.getProperty('SPREADSHEET_ID');if(!id)throw Error('Run setup() first.');const ss=SpreadsheetApp.openById(id);
    lock=LockService.getScriptLock();if(!lock.tryLock(20000))throw Error('Another request is saving. Retry shortly.');
    if(publishing)return json_(publish_(ss,p,payload.catalog));
    const catalog=readCatalog_(ss,p);
    if(payload.action==='catalog')return json_({ok:true,catalog});
    const exam=catalog.exams.find(v=>v.id===payload.exam.id),syllabus=catalog.syllabi.find(v=>v.id===payload.syllabus.id);
    if(!exam||!syllabus||payload.catalog_version!==catalog.version)throw Error('Catalog changed. Download edits and reload the page.');
    const sheet=ensureSheet_(ss,'Question Tags',TAG_HEADERS),values=sheet.getLastRow()>1?sheet.getRange(2,1,sheet.getLastRow()-1,TAG_HEADERS.length).getValues():[];
    const existing=values.map((row,i)=>({row,index:i+2})).filter(v=>v.row[3]===exam.id&&v.row[5]===syllabus.id);
    const revision=existing.length?existing.at(-1).index:0;
    if(payload.action==='load'){
      const latest=new Map();for(const v of existing)if(payload.allowed_questions.includes(v.row[8]))latest.set(v.row[8],JSON.parse(v.row[18]));
      return json_({ok:true,revision,questions:[...latest.values()].map(({concepts,...entry})=>entry)});
    }
    if(!Array.isArray(payload.questions)||!payload.questions.length||payload.questions.length>300||!/^[-a-f0-9]{36}$/i.test(payload.submission_id||''))throw Error('Invalid submission.');
    const batchDigest=digest_(JSON.stringify({exam_id:exam.id,syllabus_id:syllabus.id,teacher:payload.teacher.email,questions:payload.questions}));
    const prior=values.map((row,i)=>({row,index:i+2})).filter(v=>v.row[1]===payload.submission_id);
    if(prior.length){if(prior.length!==payload.questions.length||prior.some(v=>v.row[2]!==batchDigest))throw Error('Submission ID conflict.');return json_({ok:true,revision:Math.max(revision,prior.at(-1).index),receipt:payload.submission_id,duplicate:true});}
    if(payload.expected_revision!==revision)return json_({ok:false,code:409,error:'Another teacher updated this exam. Download edits, reload, then review before resubmitting.'});
    const seen=new Set(),byId=new Map(syllabus.nodes.map(n=>[n.id,n]));
    const rows=payload.questions.map(q=>{
      if(!Number.isInteger(q.question_no)||!payload.allowed_questions.includes(q.question_no)||seen.has(q.question_no))throw Error('Invalid question number.');seen.add(q.question_no);
      const subject=exam.subject_maps.find(m=>q.question_no>=m.start_q&&q.question_no<=m.end_q)?.subject_id;
      if(!Array.isArray(q.concept_ids)||q.concept_ids.length>12||new Set(q.concept_ids).size!==q.concept_ids.length||q.concept_ids.some(id=>byId.get(id)?.subject_id!==subject))throw Error('Invalid syllabus concepts.');
      if((q.concept_ids.length&&!q.concept_ids.includes(q.primary_concept_id))||(!q.concept_ids.length&&q.primary_concept_id!==null))throw Error('Invalid primary concept.');
      if(!['unspecified','easy','medium','hard'].includes(q.difficulty)||!['unspecified','recall','application','analytical'].includes(q.skill)||typeof q.note!=='string'||q.note.length>1000)throw Error('Invalid question options.');
      const clean={question_no:q.question_no,concept_ids:q.concept_ids,primary_concept_id:q.primary_concept_id,difficulty:q.difficulty,skill:q.skill,note:q.note};
      return [new Date().toISOString(),payload.submission_id,batchDigest,exam.id,text_(exam.name),syllabus.id,text_(syllabus.name),text_(syllabus.version),q.question_no,text_(payload.teacher.email),text_(payload.teacher.name),q.primary_concept_id??'',q.concept_ids.join(','),text_(q.concept_ids.map(id=>byId.get(id).path).join('\n')),q.difficulty,q.skill,text_(q.note),catalog.version,JSON.stringify(clean)];
    });
    const start=sheet.getLastRow()+1;capacity_(sheet,start+rows.length-1,TAG_HEADERS.length);sheet.getRange(start,1,rows.length,TAG_HEADERS.length).setValues(rows);SpreadsheetApp.flush();
    return json_({ok:true,revision:start+rows.length-1,receipt:payload.submission_id});
  }catch(error){return json_({ok:false,error:String(error.message||error)});}finally{if(lock)lock.releaseLock();}
}
function readCatalog_(ss,p){const version=p.getProperty('CATALOG_VERSION');if(!version)throw Error('Push exam and syllabus data from the OMR software first.');const s=ss.getSheetByName('Catalog Versions');const chunks=s.getRange(2,1,Math.max(1,s.getLastRow()-1),4).getValues().filter(r=>r[0]===version).sort((a,b)=>a[1]-b[1]);if(!chunks.length||chunks.length!==chunks[0][2])throw Error('Incomplete catalog. Push again from OMR.');const raw=chunks.map(r=>r[3]).join('');if(digest_(raw)!==version)throw Error('Catalog checksum failed. Push again.');const catalog=JSON.parse(raw);catalog.version=version;return catalog;}
function publish_(ss,p,catalog){
  if(catalog?.schema!=='gv-omr-online-catalog-v1'||!Array.isArray(catalog.exams)||!Array.isArray(catalog.syllabi)||!Array.isArray(catalog.subjects))throw Error('Invalid OMR catalog.');
  const raw=JSON.stringify(catalog);if(raw.length>9000000)throw Error('Catalog is too large for one push.');const version=digest_(raw);
  if(version!==p.getProperty('CATALOG_VERSION')){
    const chunks=[];for(let i=0;i<raw.length;i+=30000)chunks.push(raw.slice(i,i+30000));
    const storage=ensureSheet_(ss,'Catalog Versions',['Version','Chunk','Total chunks','JSON chunk']);capacity_(storage,storage.getLastRow()+chunks.length,4);storage.getRange(storage.getLastRow()+1,1,chunks.length,4).setValues(chunks.map((chunk,i)=>[version,i,chunks.length,chunk]));
    const exams=ensureSheet_(ss,'Exams',['Exam ID','Exam name','Date','Status','Questions','Syllabus ID','Subject ranges']);replaceData_(exams,catalog.exams.map(e=>[e.id,text_(e.name),e.exam_date,e.status,e.total_questions,e.syllabus_id??'',JSON.stringify(e.subject_maps)]),7);
    const syllabus=ensureSheet_(ss,'Syllabus',['Syllabus ID','Syllabus name','Version','Concept ID','Subject','Class','Branch','Unit','Level','Parent ID','Concept','Path']);replaceData_(syllabus,catalog.syllabi.flatMap(c=>c.nodes.map(n=>[c.id,text_(c.name),text_(c.version),n.id,text_(n.subject_name),text_(n.class_name),text_(n.branch),text_(n.unit),n.level,n.parent_id??'',text_(n.name),text_(n.path)])),12);
    SpreadsheetApp.flush();p.setProperty('CATALOG_VERSION',version);
  }
  return {ok:true,version,exams:catalog.exams.length,syllabi:catalog.syllabi.length,concepts:catalog.syllabi.reduce((sum,c)=>sum+c.nodes.length,0),spreadsheet_url:ss.getUrl()};
}
function capacity_(sheet,rows,cols){if(sheet.getMaxRows()<rows)sheet.insertRowsAfter(sheet.getMaxRows(),rows-sheet.getMaxRows());if(sheet.getMaxColumns()<cols)sheet.insertColumnsAfter(sheet.getMaxColumns(),cols-sheet.getMaxColumns());}
function replaceData_(sheet,rows,width){const old=sheet.getLastRow();capacity_(sheet,rows.length+1,width);if(rows.length)sheet.getRange(2,1,rows.length,width).setValues(rows);if(old>rows.length+1)sheet.getRange(rows.length+2,1,old-rows.length-1,width).clearContent();}
