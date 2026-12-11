import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { inflateSync } from 'node:zlib';
import { analyseRaster } from '../src/detect';
import { DEFAULT_DETECTION } from '../src/model';

test('the supplied NEET PDF reconstructs all 180 questions and the 8-digit grid',()=>{
  const fixture=JSON.parse(readFileSync(new URL('./fixtures/sample.json',import.meta.url),'utf8'));
  const rgba=inflateSync(readFileSync(new URL('./fixtures/sample.rgba.z',import.meta.url)));
  const result=analyseRaster({...fixture,pixels:new Uint8ClampedArray(rgba)},fixture.texts);
  console.log('Detected',result.blocks.map(b=>({name:b.name,kind:b.kind,rows:b.rows,cols:b.cols,first:b.firstQuestion,evidence:b.evidence,width:b.bubbleWidth,height:b.bubbleHeight,pitchX:b.pitchX,pitchY:b.pitchY})),result.candidates,result.grouped);
  const answers=result.blocks.filter(b=>b.kind==='mcq');
  assert.equal(answers.length,4);
  assert.equal(answers.reduce((s,b)=>s+b.rows,0),180);
  assert.deepEqual(answers.map(b=>b.firstQuestion),[1,46,91,136]);
  assert.ok(answers.every(b=>b.cols===4 && b.rows===45));
  const roll=result.blocks.find(b=>b.kind==='digit');
  assert.equal(roll?.cols,8);assert.equal(roll.rows,10);
  assert.deepEqual(roll.rowLabels,['1','2','3','4','5','6','7','8','9','0']);
  assert.equal(result.grouped,800);
  assert.ok(answers[0].rowOffsets[15]-answers[0].rowOffsets[14]>answers[0].pitchY*1.5,'preserves 15-question section gaps');
});

test('a blank page returns actionable guidance and no phantom blocks',()=>{
  const pixels=new Uint8ClampedArray(100*140*4).fill(255);
  const result=analyseRaster({width:100,height:140,pageWidth:210,pageHeight:297,pixels},[],DEFAULT_DETECTION);
  assert.equal(result.blocks.length,0);assert.ok(result.notes.some(n=>n.includes('No complete grids')));
});
