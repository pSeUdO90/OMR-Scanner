import { readFile, writeFile } from 'node:fs/promises';
import { inflateSync } from 'node:zlib';
import { analyseRaster } from '../src/detect';
import type { LayoutProject, TextElement } from '../src/model';
import { blockBounds } from '../src/model';
const fixture=JSON.parse(await readFile(new URL('../tests/fixtures/sample.json',import.meta.url),'utf8'));
const rgba=inflateSync(await readFile(new URL('../tests/fixtures/sample.rgba.z',import.meta.url)));
const result=analyseRaster({...fixture,pixels:new Uint8ClampedArray(rgba)},fixture.texts);
const {blocks,marks,rules}=result;
const texts=fixture.texts.filter((t:TextElement)=>!blocks.some(b=>{
  const rect=blockBounds(b),y=t.y-t.size*.35;
  return /^\d+$/.test(t.text) && t.x+t.width<b.x-1 && t.x+t.width>b.x-11 && y>rect.y-2 && y<rect.y+rect.height+2
    || /^[A-D]$/.test(t.text) && t.x>b.x-3 && t.x<b.x+rect.width+2 && y<b.y-1 && y>b.y-10;
})).map((t:TextElement)=>({...t,size:Math.max(.8,t.size)}));
const project:LayoutProject={kind:'omr-layout-lab',version:1,title:'NEET · 180 questions',page:{width:fixture.pageWidth,height:fixture.pageHeight},
  source:{filename:'Example NEET 180',page:1,pages:1,textLayer:true,importedAt:'2026-12-06T00:00:00.000Z'},blocks,marks,rules,texts,
  notes:[...result.notes,'Example reconstructed from the supplied blank NEET sheet. Upload your PDF to measure your own layout.'],
  background:'data:image/png;base64,'+(await readFile(new URL('../tests/fixtures/reference.png',import.meta.url))).toString('base64')};
await writeFile(new URL('../public/demo.json',import.meta.url),JSON.stringify(project));
await writeFile(new URL('../tests/fixtures/project.json',import.meta.url),JSON.stringify({...project,background:undefined}));
console.log('Example prepared:',blocks.length,'blocks,',marks.length,'alignment marks,',rules.length,'lines,',texts.length,'text elements.');
