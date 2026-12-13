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
import { api, getToken, setToken } from "../src/api.ts";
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

test("date inputs use the local calendar day around midnight", () => {
  assert.equal(localDateISO(new Date(2026, 10, 28, 0, 15)), "2026-11-28");
  assert.equal(localDateISO(new Date(2026, 0, 2, 23, 59)), "2026-01-02");
});
