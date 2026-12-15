import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {blockGap,blockPitch,setBlockGap,setBlockPitch,setBubbleSize,blockTargets,issues,type LayoutProject} from '../src/model';
const source=()=>JSON.parse(readFileSync(new URL('./fixtures/project.json',import.meta.url),'utf8')) as LayoutProject;
test('target gaps move actual PDF coordinates and preserve larger section intervals',()=>{
  const b=source().blocks.find(b=>b.kind==='mcq')!;
  const next=setBlockGap(setBlockGap(b,'x',1.3),'y',1.1);
  assert.equal(blockGap(next,'x'),1.3);assert.equal(blockGap(next,'y'),1.1);
  const extra=(value:typeof b,i:number)=>value.rowOffsets[i]-value.rowOffsets[i-1]-blockPitch(value,'y');
  assert.ok(Math.abs(extra(next,15)-extra(b,15))<.002);
  const points=blockTargets(next);
  const gaps=points.slice(1,4).map((p,i)=>p.x-points[i].x-next.bubbleWidth);
  assert.ok(gaps.every(g=>g>=1.3-.002));assert.ok(Math.abs(Math.min(...gaps)-1.3)<.002);
});

test('printed frames cannot touch or cross enlarged bubbles',()=>{
  const p=source(),b=p.blocks.find(b=>b.kind==='mcq')!;
  const line={id:'test-frame',x1:b.x+b.bubbleWidth/2,y1:b.y-5,x2:b.x+b.bubbleWidth/2,y2:b.y+5,stroke:.2};
  p.rules.push(line);
  assert.ok(issues(p).some(message=>message.includes('printed line or frame')));
  line.x1+=1;line.x2+=1;
  assert.ok(!issues(p).some(message=>message.includes('printed line or frame')));
});
test('larger PDF bubbles keep both gaps and independent column width/row height settings',()=>{
  const b=setBlockGap(setBlockGap(source().blocks.find(b=>b.kind==='mcq')!,'x',1.2),'y',.8);
  const larger=setBubbleSize(b,4.5,3.9);
  assert.equal(blockGap(larger,'x'),1.2);assert.equal(blockGap(larger,'y'),.8);
  const resized=setBlockPitch(setBlockPitch(larger,'x',7),'y',6);
  assert.equal(blockPitch(resized,'x'),7);assert.equal(blockPitch(resized,'y'),6);
  const unlocked=setBubbleSize(b,4.5,3.9,false);
  assert.deepEqual(unlocked.rowOffsets,b.rowOffsets);assert.deepEqual(unlocked.colOffsets,b.colOffsets);
});
