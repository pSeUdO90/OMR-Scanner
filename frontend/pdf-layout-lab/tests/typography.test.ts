import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { decodePDFRawStream, PDFArray, PDFDict, PDFDocument, PDFName, PDFRawStream } from 'pdf-lib';
import { groupBubbles } from '../src/detect';
import { exportPdf, legacyStudioDocument, mappingDocument, parseProject, svgText } from '../src/export';
import { gridRowLabelX, gridTypography, omrAnswerOptionIssues, setBlockOptions, textFont, textStyle, type TextElement } from '../src/model';

const load=()=>parseProject(JSON.parse(readFileSync(new URL('./fixtures/project.json',import.meta.url),'utf8')));

test('native formatting survives save/reopen without changing the exact mapping', async()=>{
  const p=load();
  const original=mappingDocument(p);
  const b=p.blocks.find(b=>b.kind==='mcq')!;
  assert.deepEqual(gridTypography(b),{labels:{font:'sans',size:b.bubbleHeight*.7,style:'bold'},rows:{font:'sans',size:b.bubbleHeight*.7,style:'regular'}});
  const digit=p.blocks.find(b=>b.kind==='digit')!;
  assert.equal(gridTypography(digit).rows.style,'regular');
  p.typography={questionFont:'georgia',questionSizeMm:3.1,questionStyle:'italic',labelFont:'mono',labelSizeMm:2.4,labelStyle:'bold-italic'};
  p.texts=[
    {id:'custom',text:'My instructions\ncontinued',x:10,y:15,width:20,size:4,bold:true,font:'serif'}, // legacy bold
    {id:'inherited',text:'Candidate',x:10,y:30,width:0,size:2.8,bold:false},
    {id:'explicit',text:'Other',x:10,y:40,width:0,size:4,bold:true,font:'switzerland',style:'italic'},
    {id:'style-only',text:'Style only',x:10,y:50,width:0,size:4,font:'verdana',style:'regular'},
    {id:'calibri',text:'Calibri',x:10,y:60,width:0,size:4,font:'calibri',style:'bold-italic'},
  ];
  assert.equal(textFont(p.texts[0],p.typography),'serif');
  assert.equal(textFont(p.texts[1],p.typography),'mono');
  assert.equal(textStyle(p.texts[0]),'bold');
  assert.equal(textStyle(p.texts[2]),'italic');
  assert.deepEqual(parseProject(JSON.parse(JSON.stringify(p))),p);
  assert.deepEqual(mappingDocument(p),original);
  const svg=svgText(p);
  assert.match(svg,/text-anchor="end" font-family="Georgia,[^"]*" font-size="3.1" font-weight="400" font-style="italic">1<\/text>/);
  assert.match(svg,/text-anchor="middle" font-family="&quot;Courier New&quot;[^"]*" font-size="2.4" font-weight="700" font-style="italic">A<\/text>/);
  assert.match(svg,/text-anchor="end" font-family="&quot;Courier New&quot;[^"]*" font-size="2.4" font-weight="700" font-style="italic">\d<\/text>/);
  assert.match(svg,/font-size="4" font-weight="700" font-style="normal" textLength="20" lengthAdjust="spacingAndGlyphs">continued<\/text>/);
  assert.match(svg,/font-family="&quot;Courier New&quot;[^"]*" font-size="2.8" font-weight="400" font-style="normal">Candidate<\/text>/);
  assert.match(svg,/font-family="&quot;Switzerland Condensed&quot;[^"]*" font-size="4" font-weight="400" font-style="italic">Other<\/text>/);
  const pdf=await PDFDocument.load(await exportPdf(p));
  const fontNames=pdf.context.enumerateIndirectObjects()
    .map(([,object])=>object instanceof PDFDict?object.get(PDFName.of('BaseFont'))?.toString():undefined);
  for(const name of ['/Times-Italic','/Times-Bold','/Courier-BoldOblique','/Courier','/Helvetica','/Helvetica-Oblique','/Helvetica-BoldOblique'])
    assert.ok(fontNames.includes(name),name);
});

test('signed question offsets shift only row numbers in exported SVG and PDF',async()=>{
  const p=load();
  const b=p.blocks.find(b=>b.kind==='mcq')!,digit=p.blocks.find(b=>b.kind==='digit')!;
  const mapping=mappingDocument(p);
  const original=svgText(p).split('\n');
  async function numberXs() {
    const pdf=await PDFDocument.load(await exportPdf(p));
    const contents=pdf.getPage(0).node.Contents();
    const streams=contents instanceof PDFArray?contents.asArray().map(ref=>pdf.context.lookup(ref)): [contents];
    const operators=streams.filter(stream=>stream instanceof PDFRawStream)
      .map(stream=>new TextDecoder().decode(decodePDFRawStream(stream).decode())).join('\n');
    return [...operators.matchAll(/1 0 0 1 ([\d.]+) [\d.]+ Tm\n<31> Tj/g)].map(([,x])=>Number(x));
  }
  const originalXs=await numberXs();
  const originalX=gridRowLabelX(b);
  for (const offset of [-1,0,3.8]) {
    p.typography={questionNumberOffsetMm:offset};
    assert.ok(Math.abs(gridRowLabelX(b,p.typography)-originalX+offset)<1e-8);
    assert.equal(gridRowLabelX(digit,p.typography),gridRowLabelX(digit));
    assert.deepEqual(mappingDocument(p),mapping);
    const shifted=svgText(p).split('\n');
    let rows=0;
    for (const [i,line] of shifted.entries()) if(line!==original[i]) {
      rows++;
      assert.match(line,/text-anchor="end"[^>]+>\d+<\/text>$/);
      assert.equal(line.replace(/ x="[^"]+"/, ''),original[i].replace(/ x="[^"]+"/, ''));
    }
    assert.equal(rows,offset===0?0:180);
    const shiftedXs=await numberXs();
    assert.equal(shiftedXs.length, originalXs.length);
    assert.equal(shiftedXs.filter((x,i)=>Math.abs(x-originalXs[i])>.0001).length, offset===0?0:1);
    assert.ok(shiftedXs.some((x,i)=>Math.abs(x-originalXs[i]+offset*72/25.4)<.0001));
  }
  assert.ok(gridRowLabelX(b,{questionNumberOffsetMm:-2}) < b.x-b.bubbleWidth/2);
  assert.ok(gridRowLabelX(b,{questionNumberOffsetMm:-2,questionSizeMm:8,questionStyle:'italic'}) <
    gridRowLabelX(b,{questionNumberOffsetMm:-2,questionSizeMm:8,questionStyle:'regular'}));
});

test('numbered options preserve irregular geometry and Studio gets the shared typography',()=>{
  const p=load();
  p.typography={questionSizeMm:3.2,questionFont:'switzerland',questionStyle:'italic',labelFont:'calibri',labelStyle:'bold',questionNumberOffsetMm:4,questionNumberDigits:3};
  const omitted=p.blocks.find(b=>b.kind!=='mcq');
  const old=legacyStudioDocument(p);
  p.blocks=p.blocks.map(b=>b.kind==='mcq'?setBlockOptions(b,'1234'):b);
  assert.ok(p.blocks.includes(omitted!));
  assert.equal(omrAnswerOptionIssues(p).length,0);
  const mapped=mappingDocument(p).dataBlocks.find(b=>b.blockType==='GRID_MCQ')!;
  assert.deepEqual(mapped.targets.slice(0,4).map(b=>b.value),['1','2','3','4']);
  const watermarks = [...svgText(p).matchAll(/fill="#b8b8b8">([^<]+)<\/text>/g)].map(([,label])=>label);
  assert.deepEqual(watermarks, mappingDocument(p).dataBlocks.flatMap(b=>b.targets.map(t=>t.value)));
  const bridge=JSON.parse(JSON.stringify(legacyStudioDocument(p)));
  assert.deepEqual(bridge.geometry,old.geometry);
  assert.deepEqual(bridge.config.typography,p.typography);
  assert.equal(bridge.config.optionSet,'1234');
  assert.ok(bridge.blocks.filter((b:{blockType:string})=>b.blockType==='GRID_MCQ')
    .every((b:{options:string})=>b.options==='1234'));
  p.blocks=p.blocks.map(b=>b.kind==='mcq'?setBlockOptions(b,'FDBA'):b);
  assert.equal(legacyStudioDocument(p).config.optionSet,'FDBA');
});

test('question numbers are padded in SVG and downloaded PDF without changing mapping',async()=>{
  const project=load(), mapping=mappingDocument(project);
  for(const [digits,label,hex] of [[2,'01','3031'],[3,'001','303031']] as const) {
    project.typography={questionNumberDigits:digits};
    assert.deepEqual(mappingDocument(project),mapping);
    assert.ok(svgText(project).split('\n').some(line=>line.includes('text-anchor="end"')&&line.endsWith(`>${label}</text>`)));
    const pdf=await PDFDocument.load(await exportPdf(project));
    const contents=pdf.getPage(0).node.Contents();
    const streams=contents instanceof PDFArray?contents.asArray().map(ref=>pdf.context.lookup(ref)):[contents];
    assert.ok(streams.some(stream=>stream instanceof PDFRawStream&&
      new TextDecoder().decode(decodePDFRawStream(stream).decode()).includes(`<${hex}> Tj`)));
  }
  assert.throws(()=>parseProject({...project,typography:{questionNumberDigits:4}}),/two or three digits/);
});

test('Studio reflow leaves two gaps in a six-digit date without changing the source project',()=>{
  const p=load();
  const digit=p.blocks.find(b=>b.kind==='digit')!;
  const date={...digit,id:'date',kind:'date' as const,cols:6,binding:'exams.exam_date'};
  const following={...digit,id:'following',binding:'exams.test_id'};
  p.blocks=[...p.blocks.filter(b=>b.kind==='mcq'),date,following];
  const [converted,next]=legacyStudioDocument(p).blocks.filter(b=>b.blockType!=='GRID_MCQ');
  assert.equal(converted.dateGrouped,true);
  assert.equal(converted.cols,6);
  assert.equal(Number(next.col0)-Number(converted.col0),10);
  assert.equal(date.cols,6);
  assert.equal(p.blocks.at(-2),date);
});

test('untrusted font settings are rejected during project import',()=>{
  const p=load();
  for (const typography of [{labelFont:'url(unknown)'},{questionSizeMm:false},{labelSizeMm:25},
    {questionStyle:'oblique'},{labelStyle:['bold']},{questionNumberOffsetMm:-2.1},
    {questionNumberOffsetMm:8.1},{questionNumberOffsetMm:NaN},{questionNumberOffsetMm:true},null,[]]) {
    assert.throws(()=>parseProject({...p,typography}),/typography|font|offset/);
  }
  assert.throws(()=>parseProject({...p,texts:[{...p.texts[0],font:'../fonts/a.ttf'}]}),/font family/);
  assert.throws(()=>parseProject({...p,texts:[{...p.texts[0],style:'oblique'}]}),/font style/);
  assert.throws(()=>parseProject({...p,texts:[{...p.texts[0],bold:undefined}]}),/font weight/);
});

test('detects an aligned 1–4 header in the input PDF text layer',()=>{
  const bubbles=Array.from({length:5},(_,r)=>Array.from({length:4},(_,c)=>({
    x:25+c*5,y:80+r*5,width:3,height:3,
  }))).flat();
  const headers:TextElement[]=bubbles.slice(0,4).map(({x,y},c)=>({
    id:`header-${c}`,x:x-.7,y:y-3.3,text:String(c+1),size:2.2,bold:true,width:1.4,
  }));
  assert.equal(groupBubbles(bubbles,headers)[0].options,'1234');
  assert.equal(groupBubbles(bubbles,headers.slice(0,3))[0].options,'ABCD');
  assert.equal(groupBubbles(bubbles,headers.map((t,i)=>i===1?{...t,y:t.y+2}:t))[0].options,'ABCD');
});
