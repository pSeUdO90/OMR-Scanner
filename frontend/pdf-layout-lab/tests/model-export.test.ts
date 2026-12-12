import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PDFDocument } from 'pdf-lib';
import { blockTargets, issues, resizeBlock, stats, type LayoutProject } from '../src/model';
import { exportPdf, legacyStudioDocument, mappingDocument, parseProject, svgText } from '../src/export';

const load=()=>parseProject(JSON.parse(readFileSync(new URL('./fixtures/project.json',import.meta.url),'utf8')));

test('exact project round-trip preserves measured oval geometry and digit order',()=>{
  const p=load();assert.equal(stats(p).bubbles,800);assert.equal(stats(p).questions,180);
  assert.deepEqual(parseProject(JSON.parse(JSON.stringify(p))),p);
  const roll=p.blocks.find(b=>b.kind==='digit')!;
  assert.equal(blockTargets(roll).find(t=>t.row===9)?.value,'0');
  assert.notEqual(roll.bubbleWidth,roll.bubbleHeight);
  assert.equal(issues(p).length,0);
  assert.equal(p.marks.filter(m=>m.kind==='fiducial').length,4);
});
test('exported PDF is A4 with all 800 ellipse targets mapped',async()=>{
  const p=load(),bytes=await exportPdf(p),doc=await PDFDocument.load(bytes);
  const page=doc.getPage(0);assert.equal(doc.getPageCount(),1);
  assert.ok(Math.abs(page.getWidth()*25.4/72-210)<.01);
  assert.ok(Math.abs(page.getHeight()*25.4/72-297)<.01);
  assert.equal(mappingDocument(p).dataBlocks.reduce((s,b)=>s+b.targets.length,0),800);
  assert.equal((svgText(p).match(/<ellipse /g)||[]).length,800);
});
test('PDF export refuses overlapping or duplicate question ranges',async()=>{
  const p=load(),mcq=p.blocks.filter(b=>b.kind==='mcq');mcq[1].firstQuestion=1;
  assert.ok(issues(p).some(v=>v.includes('assigned more than once')));
  await assert.rejects(()=>exportPdf(p),/Fix the layout checks/);
});
test('Studio bridge declares its reflow and carries all questions and metadata',()=>{
  const d=legacyStudioDocument(load());
  assert.equal(d.kind,'gyana-omr-studio');assert.equal(d.config.questionCount,180);
  assert.match(d.importNote,/Reflowed/);
  assert.equal(d.blocks.filter(b=>b.blockType==='GRID_MCQ').reduce((s,b)=>s+Number(b.rows),0),180);
  assert.equal(d.blocks.find(b=>b.blockType==='GRID_DIGIT')?.cols,8);
});
test('hostile project values and external image URLs are rejected',()=>{
  const p=load();p.background='https://example.test/tracker.png';assert.throws(()=>parseProject(p),/reference image/);
  delete p.background;p.blocks[0].rows=1e9;assert.throws(()=>parseProject(p),/row count/);
  const q=load();q.blocks[0].x=NaN;assert.throws(()=>parseProject(q),/block position/);
});
test('exported SVG escapes all user text instead of creating markup',()=>{
  const p=load();p.texts=[{id:'unsafe',text:'<script>alert("x")</script>',x:10,y:10,width:40,size:3,bold:false}];
  const svg=svgText(p);assert.ok(!svg.includes('<script>'));assert.ok(svg.includes('&lt;script&gt;'));
});
test('resizing a block preserves existing section gaps and extends its final row',()=>{
  const b=load().blocks.find(b=>b.kind==='mcq')!;
  const next=resizeBlock(b,46,5);assert.deepEqual(next.rowOffsets.slice(0,45),b.rowOffsets);
  assert.ok(Math.abs(next.rowOffsets[45]-b.rowOffsets[44]-b.pitchY)<.01);
  assert.equal(next.cols,5);assert.equal(next.options.length,5);
});
