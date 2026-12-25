import test, { mock } from "node:test";
import assert from "node:assert/strict";
import cases from "./layout-cases.json";
import { cloneGeometry, timingRows, columnWidth, rowHeight, cellCenter, mmToCell, updateGeometrySpacing, gridOrigin, gridBounds, moveGridTo, resizeGrid, setGridEnd, centerGrid } from "../src/omrStudio/geometry.ts";
import { mappingFromGeometry, mappingFromDom } from "../src/omrStudio/exportMapping.ts";
import { parseStudioImportJson } from "../src/omrStudio/importStudioJson.ts";
import { buildDefaultBlocks, defaultConfig, bubbleRowsForBlocks } from "../src/omrStudio/layoutEngine.ts";
import { validateStudioLayout } from "../src/omrStudio/layoutValidation.ts";
import { runQualityCheck, qualitySummary } from "../src/omrStudio/qualityCheck.ts";
import { localDateISO } from "../src/dates.ts";
import { api, getToken, setToken, setUnauthorizedHandler } from "../src/api.ts";
import { brandingLogoUrl,refreshBranding,notifyLogoUpdated } from "../src/branding.ts";
import { UploadBar } from "../src/components/TaskProgress";
import { selectionForConcept, conceptOptions, addLinkedConcept, mappingEquals, withConcepts } from '../src/conceptSelection';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ConceptPicker from '../src/components/ConceptPicker';
import ExamForm, {examToForm} from '../src/components/ExamForm';
import {applyTemplate,templateConfig} from '../src/examTemplates';
import {classAssignmentLabel,retainedSections,sectionChoices} from '../src/academics';
import "./studioTypography.test.mjs";
import "./studioDecorations.test.mjs";
import "./studioPlacement.test.mjs";
import "./examMarking.test.mjs";
import "./readCache.test.mjs";
import { existsSync } from 'node:fs';
import { OMR_MENU_ASSETS } from '../src/omrMenuAssets';

test('profile and backup navigation use existing menu images', () => {
 for (const path of ['/settings/backup-restore', '/student-profiles', '/teacher-profile']) {
  assert.ok(OMR_MENU_ASSETS[path]);
  assert.ok(existsSync('public/menu-icons/'+OMR_MENU_ASSETS[path].file));
 }
});
import { taskProgress } from '../src/taskProgress';

test('task progress tracks overlapping requests and idempotent completion', () => {
 const before=taskProgress.snapshot(); let notifications=0;
 const unsubscribe=taskProgress.subscribe(()=>notifications++);
 const one=taskProgress.begin(),two=taskProgress.begin();
 assert.equal(taskProgress.snapshot(),before+2);
 one();one();assert.equal(taskProgress.snapshot(),before+1);
 two();assert.equal(taskProgress.snapshot(),before);
 assert.equal(notifications,4);unsubscribe();
});

test("Quality Check rejects mixing lettered and numbered question blocks", () => {
  const config = defaultConfig();
  const geometry = cloneGeometry();
  const blocks = buildDefaultBlocks(config, geometry);
  const question = blocks.find((block) => block.blockType === "GRID_MCQ");
  question.options = "1234";
  assert.ok(runQualityCheck(geometry, blocks, config.questionCount).some(({ code }) => code === "numeric_options"));
  blocks.filter((block) => block.blockType === "GRID_MCQ").forEach((block) => { block.options = "1234"; });
  assert.ok(qualitySummary(runQualityCheck(geometry, blocks, config.questionCount, "1234")).passed);
});

test('exam templates retain the new exam identity and never copy answers or dates',()=>{
  const form={name:'New exam',exam_date:'2026-12-10',test_id:'0099',test_id_override:'0077',test_no:'T2'};
  const config={exam_type:'NEET Mock',duration_minutes:180,correct_marks:4,wrong_marks:-1,unattempted_marks:0,layout_id:7,class_name:'12',section:'A',batch:'2026-27',subject_maps:[{subject_id:1,start_q:1,end_q:45}],name:'Old exam',exam_date:'2020-01-01',test_id:'0001',answer_key:{1:'A'}};
  const actual=applyTemplate(form,{id:1,name:'NEET template',description:'',config});
  assert.equal(actual.name,form.name);assert.equal(actual.exam_date,form.exam_date);assert.equal(actual.test_id,form.test_id);assert.equal(actual.test_no,form.test_no);
  assert.equal(actual.layout_id,7);assert.deepEqual(actual.class_names,['12']);assert.equal(actual.answer_key,undefined);assert.equal(actual.subject_maps,undefined);
  const saved=templateConfig(actual,config.subject_maps);
  assert.equal(saved.test_id,undefined);assert.equal(saved.exam_date,undefined);assert.deepEqual(saved.subject_maps,config.subject_maps);
  assert.equal(actual.test_id_override,'0077');assert.equal(saved.test_id_override,undefined);
  assert.deepEqual(saved.class_names,['12']);
  const multi=applyTemplate(actual,{id:2,name:'Combined',description:'',config:{...config,class_names:['10','12']}});
  assert.deepEqual(templateConfig(multi,[]).class_names,['10','12']);
  assert.equal(classAssignmentLabel(multi),'Classes 10, 12');
  assert.equal(classAssignmentLabel({class_names:[],class_name:'12'}),'All classes');
});

test('Test ID is locked until opted in and is absent from template forms',()=>{
  const form=examToForm({name:'Draft',test_id:'0012'});
  const noop=()=>{};
  const render=(props={})=>renderToStaticMarkup(createElement(ExamForm,{
    form, setForm:noop, maps:[], setMaps:noop, layouts:[], subjects:[], onSubmit:noop, ...props,
  }));
  const idInput=(html)=>html.match(/<input[^>]*inputMode="numeric"[^>]*>/)?.[0] ?? '';
  assert.equal(form.test_id_override,null);
  assert.match(idInput(render()),/disabled=""[^>]*value="0012"/);
  const editing=render({form:{...form,test_id_override:'0077'}});
  assert.match(editing,/type="checkbox" checked=""/);
  assert.match(idInput(editing),/value="0077"/);
  assert.doesNotMatch(idInput(editing),/disabled/);
  assert.match(idInput(render({locked:true})),/disabled/);
  assert.doesNotMatch(render({templateMode:true}),/Edit Test ID/);
});

test('class choices restrict sections to their registered class',()=>{
  const rows=[{id:1,name:'11',sections:[{id:1,name:'A'}]},{id:2,name:'12',sections:[{id:2,name:'B'},{id:3,name:'C'}]}];
  assert.deepEqual(sectionChoices(rows,'11'),['A']);assert.deepEqual(sectionChoices(rows,'12'),['B','C']);
  assert.deepEqual(sectionChoices(rows,''),['A','B','C']);assert.deepEqual(sectionChoices(rows,'unknown'),[]);
  assert.deepEqual(sectionChoices(rows,['11','12']),['A','B','C']);assert.deepEqual(sectionChoices(rows,[]),['A','B','C']);
  assert.equal(retainedSections('A, B',sectionChoices(rows,['12'])),'B');
});

const tagNode=(id,subject,parent,level,name,ancestors=[],archived=false)=>({id,curriculum_id:1,subject_id:subject,
  subject_name:subject===1?'Physics':'Chemistry',parent_id:parent,level,name,description:'',archived,effective_archived:archived,
  path:(subject===1?'Physics':'Chemistry')+' > '+name,ancestors});
const tagNodes=[tagNode(10,1,null,'chapter','Mechanics'),tagNode(11,1,10,'topic','Force',[10]),
  tagNode(12,1,11,'subtopic','Newton laws',[10,11]),tagNode(13,1,null,'chapter','Waves'),
  tagNode(14,1,13,'topic','Sound',[13]),tagNode(20,2,null,'chapter','Bonding'),
  tagNode(21,2,20,'topic','Shapes',[20]),tagNode(30,1,null,'chapter','Old chapter',[],true)];

test('saved chapter, topic and sub-topic tags reopen at their exact hierarchy level',()=>{
  assert.deepEqual(selectionForConcept(tagNodes,10),{subjectId:1,chapterId:10,topicId:0,subtopicId:0});
  assert.deepEqual(selectionForConcept(tagNodes,11),{subjectId:1,chapterId:10,topicId:11,subtopicId:0});
  assert.deepEqual(selectionForConcept(tagNodes,12),{subjectId:1,chapterId:10,topicId:11,subtopicId:12});
});

test('dropdowns contain only children in the chosen subject and chapter',()=>{
  assert.deepEqual(conceptOptions(tagNodes,'chapter',2,0,null).map(n=>n.id),[20]);
  assert.deepEqual(conceptOptions(tagNodes,'topic',1,10,null).map(n=>n.id),[11]);
  assert.deepEqual(conceptOptions(tagNodes,'topic',1,13,null).map(n=>n.id),[14]);
  assert.deepEqual(conceptOptions(tagNodes,'subtopic',1,11,null).map(n=>n.id),[12]);
});

test('compact exam tagging starts with the question subject and shows four dropdowns without duplicate labels',()=>{
  const html=renderToStaticMarkup(createElement(ConceptPicker,{nodes:tagNodes,value:[],onChange:()=>{},preferredSubjectId:2,compact:true}));
  assert.match(html,/concept-picker-compact/);
  assert.match(html,/<option value="2" selected="">Chemistry/);
  assert.match(html,/Bonding/);
  assert.doesNotMatch(html,/Mechanics|concept-picker-hint|concept-chips/);
  assert.equal((html.match(/<select/g)||[]).length,4);
});

test('editing one question tag preserves its metadata and does not change other rows',()=>{
  const saved={question_no:7,concept_ids:[12],primary_concept_id:12,difficulty:'hard',skill:'recall',note:'Keep this'};
  const updated=withConcepts(saved,[21]);
  assert.deepEqual(updated,{...saved,concept_ids:[21],primary_concept_id:21});
  assert.deepEqual(saved.concept_ids,[12]);
  assert.ok(!mappingEquals(saved,updated));
  assert.ok(mappingEquals(saved,withConcepts(updated,[12])));
  assert.ok(!mappingEquals(updated,{...updated,question_no:8}));
  assert.ok(!mappingEquals(updated,{...updated,note:'Other'}));
  assert.equal(withConcepts(saved,[12,21]).primary_concept_id,null);
});

test('archived saved tags remain visible without becoming new tagging choices',()=>{
  assert.ok(!conceptOptions(tagNodes,'chapter',1,0,null).some(n=>n.id===30));
  assert.ok(conceptOptions(tagNodes,'chapter',1,0,30).some(n=>n.id===30));
  const html=renderToStaticMarkup(createElement(ConceptPicker,{nodes:tagNodes,value:[30],onChange:()=>{}}));
  assert.match(html,/Old chapter \(archived\)/);
  assert.match(html,/<option value="30" disabled="" selected="">/);
});

test('dropdowns reach every matching concept beyond the former 100-match cap',()=>{
  const many=Array.from({length:140},(_,i)=>tagNode(100+i,1,null,'chapter','Chapter '+i));
  const html=renderToStaticMarkup(createElement(ConceptPicker,{nodes:many,value:[],onChange:()=>{}}));
  assert.match(html,/Chapter 139/);
  assert.equal((html.match(/<select/g)||[]).length,4);
  assert.doesNotMatch(html,/type="radio"|type="search"/);
});

test('linked concepts retain other subjects and never add duplicate tags',()=>{
  assert.deepEqual(addLinkedConcept([12],21),[12,21]);
  assert.deepEqual(addLinkedConcept([12,21],12),[12,21]);
  const html=renderToStaticMarkup(createElement(ConceptPicker,{nodes:tagNodes,value:[12,21],multiple:true,onChange:()=>{}}));
  assert.match(html,/Add linked concept/);
  assert.match(html,/Physics &gt; Newton laws/);
  assert.match(html,/Chemistry &gt; Shapes/);
});

test("moving the whole grid keeps spacing and moves mapping targets and timing rows together",()=>{
  const g={...cloneGeometry(),gridCols:28,gridRows:40,cellWidthMm:5.5,cellHeightMm:5.5};
  const before=moveGridTo(g,15,35),after=moveGridTo(before,22,48);
  const a=cellCenter(4,15,before),b=cellCenter(4,15,after);
  assert.equal(b.xMm-a.xMm,7);assert.equal(b.yMm-a.yMm,13);
  assert.equal(columnWidth(after),5.5);assert.equal(rowHeight(after),5.5);
  const mapping=mappingFromGeometry(cases[0].blocks,after);
  const reopened=parseStudioImportJson(mapping);
  assert.deepEqual(gridOrigin(reopened.geometry),{xMm:22,yMm:48});
  assert.deepEqual(reopened.blocks.map(b=>[b.col0,b.row0,b.rows,b.cols]),cases[0].blocks.map(b=>[b.col0,b.row0,b.rows,b.cols]));
  assert.deepEqual(mappingFromGeometry(reopened.blocks,reopened.geometry).dataBlocks.map(b=>b.targets.map(t=>t.centerRelative)),mapping.dataBlocks.map(b=>b.targets.map(t=>t.centerRelative)));
});

test("reducing rows keeps the selected top, bottom, or centre without changing row height",()=>{
  const g=cloneGeometry(),before=gridBounds(g);
  const top=gridBounds(resizeGrid(g,{gridRows:35},"start"));
  const bottom=gridBounds(resizeGrid(g,{gridRows:35},"end"));
  const centre=gridBounds(resizeGrid(g,{gridRows:35},"center"));
  assert.equal(top.yMm,before.yMm);assert.equal(top.endYMm,before.endYMm-65);
  assert.equal(bottom.endYMm,before.endYMm);assert.equal(bottom.yMm,before.yMm+65);
  assert.equal(centre.yMm+centre.heightMm/2,before.yMm+before.heightMm/2);
  assert.equal(rowHeight(resizeGrid(g,{gridRows:35},"end")),rowHeight(g));
  assert.equal(g.gridRows,45);
});

test("column resizing can keep either edge and expanding back restores the grid",()=>{
  const g=moveGridTo({...cloneGeometry(),gridCols:28,gridRows:40,cellWidthMm:5.5,cellHeightMm:5.5},15,35);
  const resized=resizeGrid(g,{gridCols:24},"end");
  assert.equal(gridBounds(resized).endXMm,gridBounds(g).endXMm);
  assert.equal(gridOrigin(resized).xMm,37);
  assert.deepEqual(gridBounds(resizeGrid(resized,{gridCols:28},"end")),gridBounds(g));
});

test("end position edits resize spacing while the start and cell counts remain fixed",()=>{
  const g=moveGridTo({...cloneGeometry(),gridCols:28,gridRows:40,cellWidthMm:5.5,cellHeightMm:5.5},15,35);
  const next=setGridEnd(setGridEnd(g,"x",183),"y",275);
  assert.deepEqual(gridOrigin(next),{xMm:15,yMm:35});
  assert.equal(gridBounds(next).endXMm,183);assert.equal(gridBounds(next).endYMm,275);
  assert.equal(next.gridRows,40);assert.equal(next.gridCols,28);
  assert.equal(columnWidth(next),6);assert.equal(rowHeight(next),6);
  const imported=parseStudioImportJson({kind:"gyana-omr-studio",version:1,config:defaultConfig(),geometry:next,blocks:cases[0].blocks});
  assert.deepEqual(gridBounds(imported.geometry),gridBounds(next));
});

test("legacy layouts retain automatic positioning and centre resets only the manual position",()=>{
  const g=cloneGeometry();
  assert.equal(g.gridOriginXMm,undefined);assert.deepEqual(gridOrigin(g),{xMm:1,yMm:2.25});
  assert.deepEqual(centerGrid(moveGridTo(g,0,0)),g);
  assert.deepEqual(gridOrigin(resizeGrid(g,{gridRows:35},"start")),{xMm:1,yMm:2.25});
});

test("screen mapping measures cells and circles without including their labels",()=>{
  const g=moveGridTo(cloneGeometry(),1,2.25),block=cases[0].blocks[1];
  const expected=mappingFromGeometry([block],g),bounds=expected.dataBlocks[0].boundsRelative;
  const rect=(left,top,width,height)=>({left,top,width,height});
  const hit={getBoundingClientRect:()=>rect(bounds.xPct*2.1,bounds.yPct*2.97,bounds.widthPct*2.1,bounds.heightPct*2.97)};
  const group={getBoundingClientRect:()=>rect(0,0,100,100),querySelector:()=>hit};
  const previousCss=globalThis.CSS;globalThis.CSS={escape:x=>x};
  try {
    const page={getBoundingClientRect:()=>rect(0,0,210,297),querySelector:selector=>{
      if(selector.includes('data-fiducial'))return null;
      const target=selector.match(/data-target-id="(\d+)"/);
      if(!target)return group;
      const t=expected.dataBlocks[0].targets[Number(target[1])-1];
      const circle={getBoundingClientRect:()=>rect(t.centerRelative.xPct*2.1-2,t.centerRelative.yPct*2.97-2,4,4)};
      return {matches:()=>false,querySelector:()=>circle,getBoundingClientRect:()=>rect(0,0,80,80)};
    }};
    const actual=mappingFromDom(page,[block],g);
    for(const key of Object.keys(bounds))assert.ok(Math.abs(actual.dataBlocks[0].boundsRelative[key]-bounds[key])<1e-10);
    actual.dataBlocks[0].targets.forEach((target,i)=>{
      assert.ok(Math.abs(target.centerRelative.xPct-expected.dataBlocks[0].targets[i].centerRelative.xPct)<1e-10);
      assert.ok(Math.abs(target.centerRelative.yPct-expected.dataBlocks[0].targets[i].centerRelative.yPct)<1e-10);
    });
  } finally {globalThis.CSS=previousCss;}
});

test("target gap moves both axes and a larger bubble retains independent gaps", () => {
  const original=cloneGeometry();
  const target=updateGeometrySpacing(original,{bubbleGapMm:1});
  assert.equal(columnWidth(target),5.5);assert.equal(rowHeight(target),5.5);
  const rectangular=updateGeometrySpacing(target,{cellWidthMm:6,cellHeightMm:7});
  const enlarged=updateGeometrySpacing(rectangular,{bubbleDiameterMm:5});
  assert.equal(columnWidth(enlarged)-enlarged.bubbleDiameterMm,1.5);
  assert.equal(rowHeight(enlarged)-enlarged.bubbleDiameterMm,2.5);
  const unlocked=updateGeometrySpacing(rectangular,{bubbleDiameterMm:5},false);
  assert.equal(columnWidth(unlocked),6);assert.equal(rowHeight(unlocked),7);
});

test("rectangular spacing reaches mapping targets and JSON import without changing old layouts", () => {
  const legacy=cloneGeometry();assert.equal(columnWidth(legacy),legacy.cellMm);
  const g={...legacy,cellWidthMm:5.8,cellHeightMm:6.9};
  const a=cellCenter(4,15,g),b=cellCenter(5,16,g);
  assert.ok(Math.abs(b.xMm-a.xMm-5.8)<1e-8);assert.ok(Math.abs(b.yMm-a.yMm-6.9)<1e-8);
  const c=mmToCell(a.xMm,a.yMm,g);assert.ok(Math.abs(c.col-4.5)<1e-8);
  const mapping=mappingFromGeometry(cases[0].blocks,g);
  const reopened=parseStudioImportJson(mapping);
  assert.equal(reopened.geometry.cellWidthMm,5.8);assert.equal(reopened.geometry.cellHeightMm,6.9);
  const first=mapping.dataBlocks.find(b=>b.blockType==='GRID_MCQ').targets[0];
  assert.ok(Math.abs(first.centerRelative.xPct-a.xMm/g.pageWidthMm*100)<1e-8);
});

for (const example of cases) {
  test(`layout: ${example.name}`, () => {
    const g = { ...cloneGeometry(), ...example.geometry };
    const codes = [...new Set(validateStudioLayout(g, example.blocks, 2).map((p) => p.code))].sort();
    assert.deepEqual(codes, [...example.expected].sort());
    assert.equal(qualitySummary(runQualityCheck(g, example.blocks, 2)).passed, example.expected.length === 0);
  });
}

test("default generated layout passes quality checks", () => {
  const config = defaultConfig();
  const g = cloneGeometry();
  const issues = runQualityCheck(g, buildDefaultBlocks(config, g), config.questionCount);
  assert.deepEqual(issues.filter((i) => i.level === "fail"), []);
});

test("timing rows omit corner safety areas when sync is disabled", () => {
  const g = { ...cloneGeometry(), syncTimingToBubbleRows: false };
  const rows = timingRows(g, bubbleRowsForBlocks(cases[0].blocks));
  assert.ok(!rows.includes(0));
  assert.ok(rows.includes(5));
  assert.ok(!rows.includes(44));
});

test("API preserves typed payloads, auth headers, and upload boundaries", async () => {
  const storage = new Map();
  const oldStorage = globalThis.localStorage;
  const oldDocument = globalThis.document;
  globalThis.localStorage = { getItem: (k) => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v), removeItem: (k) => storage.delete(k) };
  globalThis.document = { cookie: "" };
  try {
    setToken("test-token");
    const calls = [];
    mock.method(globalThis, "fetch", async (path, init) => {
      calls.push({ path, init });
      return Response.json([{ id: 1, name: "Student", roll_no: "00123" }]);
    });
    const students = await api.get("/api/students");
    assert.equal(students[0].roll_no, "00123");
    assert.equal(calls[0].init.headers.Authorization, "Bearer test-token");
    await api.put("/api/settings", { processed_images_dir: "test" });
    assert.equal(calls[1].init.headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(calls[1].init.body), { processed_images_dir: "test" });
    const data = new FormData();
    await api.post("/api/students/import", data);
    assert.equal(calls[2].init.body, data);
    assert.equal(calls[2].init.headers["Content-Type"], undefined);
    mock.restoreAll();
    const printPath = "/api/layouts/studio/blank-sheet.pdf";
    const draft = { name: "Unsaved sheet", geometry: { pageWidthMm: 210 }, blocks: [] };
    const { signal } = new AbortController();
    mock.method(globalThis, "fetch", async (path, init) => {
      assert.equal(path, printPath);
      assert.equal(init.method, "POST");
      assert.equal(init.headers.Authorization, "Bearer test-token");
      assert.equal(init.headers["Content-Type"], "application/json");
      assert.equal(init.headers.Accept, "application/pdf");
      assert.equal(init.signal, signal);
      assert.deepEqual(JSON.parse(init.body), draft);
      return new Response("%PDF-1.4", { headers: { "Content-Type": "application/pdf" } });
    });
    assert.equal(await (await api.postPdf(printPath, draft, signal)).text(), "%PDF-1.4");
    mock.restoreAll();
    mock.method(globalThis, "fetch", async () => Response.json({ detail: "Layout quality check failed" }, { status: 400 }));
    await assert.rejects(api.postPdf(printPath, draft), /Layout quality check failed/);
    mock.restoreAll();
    mock.method(globalThis, "fetch", async () => new Response("<html>App page</html>", { headers: { "Content-Type": "text/html" } }));
    await assert.rejects(api.postPdf(printPath, draft), /did not return a PDF/);
    mock.restoreAll();
    mock.method(globalThis, "fetch", async () => Response.json({ detail: "Not authenticated" }, { status: 401 }));
    await assert.rejects(api.get("/api/students"), /Not authenticated/);
    assert.equal(getToken(), "");
    assert.match(globalThis.document.cookie, /max-age=0/);
  } finally {
    mock.restoreAll();
    if (oldStorage === undefined) delete globalThis.localStorage;
    else globalThis.localStorage = oldStorage;
    if (oldDocument === undefined) delete globalThis.document;
    else globalThis.document = oldDocument;
  }
});

test("upload bars distinguish byte progress from server processing", () => {
  const render = (progress) => renderToStaticMarkup(createElement(UploadBar, {
    progress, label: "Uploading sheets", processing: "Reading sheets…",
  }));
  assert.equal(render(null), "");
  assert.match(render({ percent: 45, processing: false }), /45%.*value="45"/);
  assert.match(render({ processing: true }), /Reading sheets/);
  assert.doesNotMatch(render({ processing: true }), /value=/);
});

test("uploads report transfer progress, keep auth and multipart boundaries, and reject failures", async (t) => {
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const originalXhr = Object.getOwnPropertyDescriptor(globalThis, "XMLHttpRequest");
  let request;
  t.after(() => {
    if (originalStorage) Object.defineProperty(globalThis, "localStorage", originalStorage);
    else delete globalThis.localStorage;
    if (originalXhr) Object.defineProperty(globalThis, "XMLHttpRequest", originalXhr);
    else delete globalThis.XMLHttpRequest;
  });
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => "token" } });
  globalThis.XMLHttpRequest = class {
    upload = {};
    headers = {};
    open(method, path) { this.method = method; this.path = path; }
    setRequestHeader(name, value) { this.headers[name] = value; }
    send(body) { this.body = body; request = this; }
  };
  const progress = [];
  const form = new FormData();
  const result = api.upload("/api/layouts/1", form, (state) => progress.push(state), "PUT");
  assert.equal(request.method, "PUT");
  assert.equal(request.body, form);
  assert.deepEqual(request.headers, { Authorization: "Bearer token" });
  request.upload.onprogress({ lengthComputable: true, loaded: 200, total: 500 });
  request.upload.onload();
  request.status = 200;
  request.responseText = '{"id":1}';
  request.onload();
  assert.deepEqual(await result, { id: 1 });
  assert.deepEqual(progress, [{ processing: false }, { percent: 40, processing: false }, { processing: true }]);

  const invalid = api.upload("/api/layouts/pdf", { project: {} }, () => {});
  assert.equal(request.headers["Content-Type"], "application/json");
  request.status = 400;
  request.responseText = '{"detail":"Invalid file"}';
  request.onload();
  await assert.rejects(invalid, /Invalid file/);

  const disconnected = api.upload("/api/layouts/1", form, () => {});
  request.onerror();
  await assert.rejects(disconnected, /Check your connection/);
});

test("evaluation polls for completed sheets and stops when the scoring request resolves", { timeout: 3000 }, async (t) => {
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => "token" } });
  t.after(() => {
    if (originalStorage) Object.defineProperty(globalThis, "localStorage", originalStorage);
    else delete globalThis.localStorage;
  });
  let finish;
  const scoring = new Promise((resolve) => { finish = resolve; });
  let job;
  let pollingSignal;
  t.mock.method(globalThis, "fetch", async (path, init) => {
    assert.equal(init.headers.Authorization, "Bearer token");
    if (init.method === "POST") {
      job = new URL(path, "http://omr.local").searchParams.get("progress_id");
      assert.match(job, /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/);
      assert.deepEqual(JSON.parse(init.body), { ids: [7, 9] });
      return scoring;
    }
    assert.equal(path, `/api/exams/4/evaluate/progress/${job}`);
    assert.equal(init.cache, "no-store");
    pollingSignal = init.signal;
    return Response.json({ completed: 1, total: 2 });
  });
  const updates = [];
  const results = await api.evaluateSheets(4, [7, 9], (progress) => {
    updates.push(progress);
    finish(Response.json({ evaluated: 2, errors: [] }));
  });
  assert.deepEqual(updates, [{ completed: 1, total: 2 }]);
  assert.deepEqual(results, { evaluated: 2, errors: [] });
  assert.equal(pollingSignal.aborted, true);
});

test("date inputs use the local calendar day around midnight", () => {
  assert.equal(localDateISO(new Date(2026, 10, 28, 0, 15)), "2026-11-28");
  assert.equal(localDateISO(new Date(2026, 0, 2, 23, 59)), "2026-01-02");
});

test("stale 401 responses cannot log out a newer account", async () => {
  const oldStorage = globalThis.localStorage;
  const oldDocument = globalThis.document;
  const store = new Map([["omr_token", "old-token"]]);
  globalThis.localStorage = { getItem: key => store.get(key) || null, setItem: (key, value) => store.set(key, value), removeItem: key => store.delete(key) };
  globalThis.document = { cookie: "" };
  let loggedOut = 0;
  setUnauthorizedHandler(() => { loggedOut += 1; });
  let release;
  mock.method(globalThis, "fetch", () => new Promise(resolve => { release = resolve; }));
  const pending = api.get("/api/students");
  setToken("new-token");
  release(new Response(JSON.stringify({ detail: "old token" }), { status: 401 }));
  await assert.rejects(pending, /session changed/);
  assert.equal(getToken(), "new-token");
  assert.equal(loggedOut, 0);
  setUnauthorizedHandler(null);
  mock.restoreAll();
  globalThis.localStorage = oldStorage;
  globalThis.document = oldDocument;
});

test("branding cache URLs keep a stable base and add revision only when supplied", () => {
  assert.equal(brandingLogoUrl(), "/api/branding/logo");
  assert.equal(brandingLogoUrl("abc 123"), "/api/branding/logo?v=abc%20123");
});

test('branding metadata refresh deduplicates and server revision invalidates all readers',async()=>{
  const oldStorage=globalThis.localStorage,oldWindow=globalThis.window;
  const store=new Map();globalThis.localStorage={getItem:key=>store.get(key)||null,setItem:(key,value)=>store.set(key,value)};
  globalThis.window={dispatchEvent(){}};let calls=0,release;
  mock.method(globalThis,'fetch',()=>{calls++;return new Promise(resolve=>{release=resolve;});});
  try{
    const first=refreshBranding(),second=refreshBranding();assert.equal(calls,1);
    release(Response.json({logo_url:'/api/branding/logo?v=revision1'}));await Promise.all([first,second]);
    assert.equal(brandingLogoUrl(),'/api/branding/logo?v=revision1');
    await refreshBranding();assert.equal(calls,1);
    notifyLogoUpdated('/api/branding/logo?v=revision2');assert.equal(brandingLogoUrl(),'/api/branding/logo?v=revision2');
  }finally{mock.restoreAll();globalThis.localStorage=oldStorage;globalThis.window=oldWindow;}
});


test('Standard NEET resolves exact V2 layout and four non-overlapping subject ranges',async()=>{
 const {neetPreset,isNeetSyllabus}=await import('../src/neetPreset.ts');
 const subjects=['Physics','Chemistry','Botany','ZOOLOGY'].map((name,i)=>({id:i+11,name}));
 const layouts=[{id:1,name:'NEET 180Q OMR T2 V1',total_questions:180,is_finalized:true},{id:2,name:'NEET 180Q OMR T2 V2',total_questions:180,is_finalized:true}];
 const p=neetPreset(layouts,subjects);assert.equal(p.layout_id,2);assert.equal(p.duration_minutes,180);assert.deepEqual([p.correct_marks,p.wrong_marks,p.unattempted_marks],[4,-1,0]);assert.equal(p.marking_scheme,'standard');assert.deepEqual(p.subject_maps.map(m=>[m.subject_id,m.start_q,m.end_q]),[[11,1,45],[12,46,90],[13,91,135],[14,136,180]]);
 assert.ok(isNeetSyllabus('NEET 2026-2027'));assert.ok(!isNeetSyllabus('IIT-JEE'));
 assert.throws(()=>neetPreset(layouts.slice(0,1),subjects),/V2/);assert.throws(()=>neetPreset(layouts,subjects.slice(0,3)),/Zoology/);
});


test('Standard JEE Mains uses the 60-question V2 layout and three 20-question ranges',async()=>{
 const {jeeMainsPreset,isJeeSyllabus}=await import('../src/jeeMainsPreset.ts');
 const subjects=['Physics','Chemistry','Mathematics'].map((name,i)=>({id:i+1,name}));
 const layouts=[{id:10,name:'IIT JEE 60Q OMR T2 V2',total_questions:60,is_finalized:true}];
 const p=jeeMainsPreset(layouts,subjects);assert.equal(p.layout_id,10);assert.equal(p.duration_minutes,180);assert.deepEqual([p.correct_marks,p.wrong_marks,p.unattempted_marks],[4,-1,0]);assert.equal(p.marking_scheme,'standard');assert.deepEqual(p.subject_maps.map(m=>[m.subject_id,m.start_q,m.end_q]),[[1,1,20],[2,21,40],[3,41,60]]);
 assert.ok(isJeeSyllabus('IIT-JEE'));assert.ok(!isJeeSyllabus('NEET'));assert.throws(()=>jeeMainsPreset([],subjects),/V2/);assert.throws(()=>jeeMainsPreset(layouts,subjects.slice(0,2)),/Mathematics/);
});


test('syllabus filters inherit Class Unit and Branch from chapter ancestors',async()=>{
 const {withConceptContext}=await import('../src/syllabusFilters.ts');
 const nodes=[{id:1,parent_id:null,level:'chapter',class_name:'11',unit:'Unit 2',branch:'Mechanics'},{id:2,parent_id:1,level:'topic',class_name:'',unit:'',branch:''},{id:3,parent_id:2,level:'subtopic'},{id:4,parent_id:null,level:'chapter',class_name:'12',unit:'Unit 11',branch:'Electromagnetism'}];
 const result=withConceptContext(nodes);assert.deepEqual(result.filter(n=>n.class_name==='11'&&n.unit==='Unit 2'&&n.branch==='Mechanics').map(n=>n.id),[1,2,3]);assert.equal(nodes[1].class_name,'');
});


test('chapter trees keep parent context for matching subtopics without unrelated siblings',async()=>{
 const {conceptTree}=await import('../src/syllabusFilters.ts');
 const nodes=[{id:1,parent_id:null,name:'Chapter'},{id:2,parent_id:1,name:'Topic'},{id:3,parent_id:2,name:'Matching subtopic'},{id:4,parent_id:2,name:'Other subtopic'},{id:5,parent_id:null,name:'Other chapter'}];
 const roots=conceptTree(nodes,[3]);assert.equal(roots.length,1);assert.equal(roots[0].node.name,'Chapter');assert.equal(roots[0].children[0].node.name,'Topic');assert.deepEqual(roots[0].children[0].children.map(b=>b.node.id),[3]);assert.deepEqual(conceptTree(nodes,[]),[]);
});

test('syllabus chapters sort by subject, class, then numeric unit and keep nested topics',async()=>{
 const {conceptTree}=await import('../src/syllabusFilters.ts');
 const nodes=[
  {id:1,parent_id:null,subject_name:'Chemistry',class_name:'12',unit:'Unit 1'},
  {id:2,parent_id:null,subject_name:'Chemistry',class_name:'11',unit:'Unit 10'},
  {id:3,parent_id:null,subject_name:'Chemistry',class_name:'11',unit:'Unit 2'},
  {id:4,parent_id:null,subject_name:'Chemistry',class_name:'11',unit:'Unit 2'},
  {id:5,parent_id:3},
  {id:6,parent_id:null,subject_name:'Chemistry',class_name:'11'},
  {id:7,parent_id:null,subject_name:'Chemistry',unit:'Unit 1'},
  {id:8,parent_id:null,subject_name:'Physics',class_name:'11',unit:'Unit 1'},
  {id:9,parent_id:null,subject_name:'Botany',class_name:'12',unit:'Unit 10'},
 ];
 const roots=conceptTree(nodes,[1,2,5,4,6,7,8,9]);
 assert.deepEqual(roots.map(branch=>branch.node.id),[9,3,4,2,6,1,7,8]);
 assert.deepEqual(roots[1].children.map(branch=>branch.node.id),[5]);
});

test('NEET and IIT-JEE syllabuses each use their own subject sequence before class and unit',async()=>{
 const {conceptTree,syllabusSubjectComparator}=await import('../src/syllabusFilters.ts');
 const subjects=['Zoology','Chemistry','Mathematics','Physics','Botany','English'];
 const nodes=subjects.map((subject_name,i)=>({id:i+1,parent_id:null,subject_name,class_name:'11',unit:'Unit 1'}));
 nodes.push({id:7,parent_id:null,subject_name:'Physics',class_name:'11',unit:'Unit 10'});
 nodes.push({id:8,parent_id:null,subject_name:'Physics',class_name:'12',unit:'Unit 2'});
 const ids=nodes.map(n=>n.id);
 assert.deepEqual(conceptTree(nodes,ids,'NEET Final').map(({node})=>node.id),[4,7,8,2,5,1,6,3]);
 assert.deepEqual(conceptTree(nodes,ids,'IIT-JEE Final').map(({node})=>node.id),[4,7,8,2,3,5,6,1]);
 assert.deepEqual(['Maths','Chemistry','Physics'].sort(syllabusSubjectComparator('JEE Main')),['Physics','Chemistry','Maths']);
 assert.deepEqual([...subjects].sort(syllabusSubjectComparator('NEET and JEE')),['Botany','Chemistry','English','Mathematics','Physics','Zoology']);
});

test('syllabus chapter rows pair bold subject and class/unit above the branch',async()=>{
 const {default:SyllabusTree}=await import('../src/components/SyllabusTree.tsx');
 const nodes=[
  {id:1,parent_id:null,level:'chapter',name:'Living World',subject_name:'Botany',class_name:'11',unit:'Unit 1',branch:'Diversity in Living World',description:'Chapter description'},
  {id:2,parent_id:null,level:'chapter',name:'Plant Anatomy',subject_name:'Botany',class_name:'11',unit:'Unit 2'},
 ];
 const html=renderToStaticMarkup(createElement(SyllabusTree,{nodes,visible:nodes,search:'',editable:false}));
 assert.match(html,/<div class="syllabus-context-heading"><strong class="syllabus-context-subject" title="Botany">Botany<\/strong><strong class="syllabus-context-class-unit" title="11 · Unit 1">11 · Unit 1<\/strong><\/div><span title="Diversity in Living World">Diversity in Living World<\/span>/);
 assert.match(html,/<strong class="syllabus-context-class-unit" title="11 · Unit 2">11 · Unit 2<\/strong><\/div><\/div><\/td>/);
 assert.match(html,/<details><summary>.*?Living World<\/span><\/summary><p[^>]*>Chapter description<\/p><\/details>/);
});
