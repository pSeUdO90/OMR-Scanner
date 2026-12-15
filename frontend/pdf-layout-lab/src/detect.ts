import { DEFAULT_DETECTION, median, round, type Bubble, type DetectionSettings, type GridBlock, type Mark, type TextElement, type Rule } from './model';

export interface RasterInput { width: number; height: number; pixels: Uint8ClampedArray; pageWidth: number; pageHeight: number }
export interface DetectionResult { blocks: GridBlock[]; marks: Mark[]; rules: Rule[]; candidates: number; grouped: number; notes: string[] }

// Eight-connected components find closed bubble outlines without depending on
// PDF drawing order, font names, or a particular sheet's template coordinates.
export function detectBubbles(input: RasterInput, settings: DetectionSettings = DEFAULT_DETECTION) {
  const { width:w, height:h, pixels, pageWidth, pageHeight } = input;
  if(w*h>7_000_000 || pixels.length!==w*h*4) throw new Error('The rendered page is too large or incomplete.');
  const mask=new Uint8Array(w*h), queue=new Int32Array(w*h);
  const sx=pageWidth/w, sy=pageHeight/h;
  for(let i=0;i<mask.length;i++) {
    const j=i*4;
    if(pixels[j+3]>80 && (pixels[j]*77+pixels[j+1]*150+pixels[j+2]*29)/256<settings.threshold) mask[i]=1;
  }
  const candidates: Bubble[]=[];
  const marks: Mark[]=[];
  for(let seed=0;seed<mask.length;seed++) {
    if(mask[seed]!==1) continue;
    let head=0,tail=1,minX=w,minY=h,maxX=0,maxY=0,area=0;
    queue[0]=seed;mask[seed]=2;
    while(head<tail) {
      const pos=queue[head++], y=Math.floor(pos/w),x=pos-y*w;
      area++; minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
      for(let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
        const xx=x+dx,yy=y+dy;
        if(xx<0 || xx>=w || yy<0 || yy>=h) continue;
        const n=yy*w+xx;
        if(mask[n]===1) { mask[n]=2;queue[tail++]=n; }
      }
    }
    const bw=maxX-minX+1,bh=maxY-minY+1,mmW=bw*sx,mmH=bh*sy,density=area/(bw*bh);
    const cx=(minX+maxX+1)/2*sx,cy=(minY+maxY+1)/2*sy;
    const nearEdge=cx<pageWidth*.065 || cx>pageWidth*.935;
    if(nearEdge && density>.72 && mmW>=.5 && mmW<=12 && mmH>=.4 && mmH<=12) {
      marks.push({id:`mark-${marks.length}`,x:round(minX*sx),y:round(minY*sy),width:round(mmW),height:round(mmH),kind:'timing'});
    }
    if(mmW<settings.minDiameter || mmH<settings.minDiameter*.78 || mmW>settings.maxDiameter || mmH>settings.maxDiameter || mmW/mmH<.5 || mmW/mmH>1.9 || density<.04 || density>.64) continue;
    // A ring touches each of its four extremes. Rectangular text groups and
    // line fragments generally do not follow an ellipse around the perimeter.
    let hits=0;
    for(let a=0;a<24;a++) {
      const angle=a*Math.PI/12;
      const xx=Math.round((minX+maxX)/2+Math.cos(angle)*(bw-1)/2);
      const yy=Math.round((minY+maxY)/2+Math.sin(angle)*(bh-1)/2);
      let hit=false;
      for(let dy=-1;dy<=1;dy++) for(let dx=-1;dx<=1;dx++) {
        const tx=xx+dx,ty=yy+dy;
        if(tx>=0 && tx<w && ty>=0 && ty<h && mask[ty*w+tx]) hit=true;
      }
      if(hit) hits++;
    }
    if(hits<17) continue;
    candidates.push({x:round(cx),y:round(cy),width:round(mmW),height:round(mmH)});
  }
  const rules:Rule[]=[];
  const addLine=(x1:number,y1:number,x2:number,y2:number)=>{
    if(rules.some(r=>Math.abs(r.x1-x1)<.5 && Math.abs(r.y1-y1)<.5 && Math.abs(r.x2-x2)<.5 && Math.abs(r.y2-y2)<.5)) return;
    if(rules.length<200) rules.push({id:`rule-${rules.length}`,x1:round(x1),y1:round(y1),x2:round(x2),y2:round(y2),stroke:.15});
  };
  for(let y=0;y<h;y++) {
    let start=-1;
    for(let x=0;x<=w;x++) {
      if(x<w && mask[y*w+x]) {if(start<0) start=x;}
      else if(start>=0) {if((x-start)*sx>25) addLine(start*sx,y*sy,x*sx,y*sy);start=-1;}
    }
  }
  for(let x=0;x<w;x++) {
    let start=-1;
    for(let y=0;y<=h;y++) {
      if(y<h && mask[y*w+x]) {if(start<0) start=y;}
      else if(start>=0) {if((y-start)*sy>10) addLine(x*sx,start*sy,x*sx,y*sy);start=-1;}
    }
  }
  if(!candidates.length) return {bubbles:[],marks:[],rules,notes:['No repeated bubble outlines were found. Try a higher contrast setting or a clearer blank PDF.']};
  const frequencies=new Map<string,number>();
  for(const b of candidates) { const k=`${Math.round(b.width*2)}:${Math.round(b.height*2)}`;frequencies.set(k,(frequencies.get(k)||0)+1); }
  const ranked=[...frequencies].sort((a,b)=>b[1]-a[1]);
  const strong=ranked.filter(([,n])=>n>=Math.max(9,ranked[0][1]*.12)).map(([key])=>key.split(':').map(n=>Number(n)/2));
  const bubbles=candidates.filter(b=>strong.some(([ww,hh])=>Math.abs(b.width-ww)<.51 && Math.abs(b.height-hh)<.51));
  // Only repeated tracks or distinct corner squares are alignment marks.
  const kept=marks.filter(m=>{
    const atCorner=(m.y<pageHeight*.1 || m.y>pageHeight*.9) && m.width/m.height>.7 && m.width/m.height<1.4;
    if(atCorner) {m.kind='fiducial';return true;}
    return marks.filter(o=>Math.abs(o.x-m.x)<1.5 && Math.abs(o.width-m.width)<1 && Math.abs(o.height-m.height)<1).length>=6;
  });
  return { bubbles,marks:kept,rules,notes:[] };
}

interface HorizontalRun { points: Bubble[]; y: number }
export function numericHeaderTexts(texts: TextElement[], centers: readonly number[], top: number, height: number) {
  if(centers.length!==4) return [];
  const baseline=top-height/2;
  const nearby=texts.filter(t=>t.y<=baseline-.2 && t.y>=baseline-7 && /^[1-4]$/.test(t.text.trim()));
  const matches=centers.map((x,c)=>nearby.find(t=>t.text.trim()===String(c+1) && Math.abs(t.x+t.width/2-x)<=1.4));
  if(matches.some(t=>!t) || Math.max(...matches.map(t=>t!.y))-Math.min(...matches.map(t=>t!.y))>1) return [];
  return matches.map(t=>t!.id);
}
function closestLabel(texts: TextElement[], x: number, y: number) {
  return texts.filter(t=>/^(?:\d{1,4}|[A-Z])[.)]?$/.test(t.text.trim()) && t.x+t.width<x-1 && x-(t.x+t.width)<11 && Math.abs(t.y-t.size*.35-y)<1.8)
    .sort((a,b)=>Math.abs(a.y-a.size*.35-y)-Math.abs(b.y-b.size*.35-y) || (x-b.x)-(x-a.x))[0]?.text.trim().replace(/[.)]$/,'');
}

export function groupBubbles(bubbles: Bubble[], texts: TextElement[], settings: DetectionSettings = DEFAULT_DETECTION) {
  const lines: Bubble[][]=[];
  const tolerance=Math.max(.6,median(bubbles.map(b=>b.height))*.27);
  for(const b of [...bubbles].sort((a,b)=>a.y-b.y || a.x-b.x)) {
    const last=lines.at(-1);
    if(last && Math.abs(median(last.map(p=>p.y))-b.y)<tolerance) last.push(b);
    else lines.push([b]);
  }
  const runs: HorizontalRun[]=[];
  for(const line of lines) {
    const sorted=line.sort((a,b)=>a.x-b.x);let run:Bubble[]=[];
    for(const b of sorted) {
      if(run.length && b.x-run.at(-1)!.x > Math.max(b.width,run.at(-1)!.width)*2.5) {
        if(run.length>=2) runs.push({points:run,y:median(run.map(p=>p.y))});run=[];
      }
      run.push(b);
    }
    if(run.length>=2) runs.push({points:run,y:median(run.map(p=>p.y))});
  }
  const signatures: HorizontalRun[][]=[];
  for(const run of runs) {
    const found=signatures.find(group=>group[0].points.length===run.points.length && group[0].points.every((p,i)=>Math.abs(p.x-run.points[i].x)<Math.max(.7,p.width*.32)));
    if(found) found.push(run);else signatures.push([run]);
  }
  const grids: HorizontalRun[][]=[];
  for(const sig of signatures) {
    sig.sort((a,b)=>a.y-b.y);
    const pitch=median(sig.slice(1).map((r,i)=>r.y-sig[i].y));let group:HorizontalRun[]=[];
    for(const run of sig) {
      if(group.length && run.y-group.at(-1)!.y>Math.max(12,pitch*3.3)) { if(group.length>=settings.minRows) grids.push(group);group=[]; }
      group.push(run);
    }
    if(group.length>=settings.minRows) grids.push(group);
  }
  const blocks:GridBlock[]=grids.map((grid,i)=>{
    const rows=grid.length,cols=grid[0].points.length;
    const x=median(grid.map(r=>r.points[0].x)),y=grid[0].y;
    const rowLabels=grid.map(r=>closestLabel(texts,x,r.y)||'');
    const numbered=rowLabels.filter(v=>/^\d+$/.test(v)).map(Number);
    const isDigits=rows===10 && (rowLabels.includes('0') || cols>6 || numbered.length<5);
    const isName=rows===26 && rowLabels.filter(v=>/^[A-Z]$/.test(v)).length>18;
    const sequential=numbered.length===rows && numbered.every((n,i)=>n===numbered[0]+i);
    const kind:GridBlock['kind']=isDigits?'digit':isName?'name':cols<=6?'mcq':'choice';
    const right=grid[0].points.at(-1)!.x+grid[0].points[0].width/2;
    const above=texts.filter(t=>t.y<y-2 && t.y>y-17 && t.x>=x-8 && t.x+t.width<right+1 && t.text.trim().length>1 && !/^\d/.test(t.text));
    const headingY=Math.max(...above.map(t=>t.y));
    const heading=above.filter(t=>Math.abs(t.y-headingY)<1.5).sort((a,b)=>a.x-b.x).map(t=>t.text.trim()).join(' ');
    const bubbleHeight=round(median(grid.flatMap(r=>r.points.map(b=>b.height))));
    const numeric=kind==='mcq' && numericHeaderTexts(texts,grid[0].points.map(b=>b.x),y,bubbleHeight).length===4;
    const id=`block-${i+1}`;
    const firstQuestion=kind==='mcq' && sequential?numbered[0]:1;
    return {id,name:kind==='mcq'?`Questions ${firstQuestion}–${firstQuestion+rows-1}`:heading?.slice(0,48)|| (kind==='digit'?'Roll / ID grid':kind==='name'?'Name grid':'Choice grid'),
      kind: kind==='digit' && /date|dob/i.test(heading||'')?'date':kind,
      x:round(x),y:round(y),rows,cols,
      pitchX:round(median(grid.flatMap(r=>r.points.slice(1).map((b,c)=>b.x-r.points[c].x)))),
      pitchY:round(median(grid.slice(1).map((r,k)=>r.y-grid[k].y))),
      bubbleWidth:round(median(grid.flatMap(r=>r.points.map(b=>b.width)))),bubbleHeight,
      rowOffsets:grid.map(r=>round(r.y-y)),colOffsets:grid[0].points.map(b=>round(b.x-x)),
      rowLabels:rowLabels.map((v,r)=>v || (isDigits?String(r%10):isName?String.fromCharCode(65+r):String(r+1))),
      options:numeric?'1234':'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.slice(0,cols), firstQuestion,
      binding:kind==='digit'?'candidates.roll_number':kind==='mcq'?'student_responses':'',
      evidence:sequential || (isDigits && rowLabels.includes('0')) || isName?'labelled':'inferred',enabled:true};
  });
  blocks.sort((a,b)=>a.kind==='mcq' && b.kind==='mcq'?a.x-b.x || a.y-b.y:a.y-b.y || a.x-b.x);
  let next=1;
  for(const b of blocks.filter(b=>b.kind==='mcq')) {
    if(b.evidence==='inferred') {b.firstQuestion=next;b.name=`Questions ${next}–${next+b.rows-1}`;}
    next=Math.max(next,b.firstQuestion+b.rows);
  }
  return blocks;
}

export function analyseRaster(input:RasterInput,texts:TextElement[],settings=DEFAULT_DETECTION):DetectionResult {
  const result=detectBubbles(input,settings);
  const blocks=groupBubbles(result.bubbles,texts,settings);
  const grouped=blocks.reduce((s,b)=>s+b.rows*b.cols,0);
  const notes=[...result.notes];
  if(!texts.length) notes.push('This page has no PDF text layer. Block labels, digit order and question numbering are inferred; verify them before exporting.');
  if(result.bubbles.length>grouped) notes.push(`${result.bubbles.length-grouped} isolated shapes were excluded from grids. These may be instructional examples or incomplete blocks.`);
  if(blocks.some(b=>b.evidence==='inferred')) notes.push('Some block types or labels are inferred from their geometry. Check the highlighted blocks in the editor.');
  if(!blocks.length) notes.push('No complete grids were found. Adjust detection settings, use a clearer blank sheet, or add a block manually.');
  return {blocks,marks:result.marks,rules:result.rules,candidates:result.bubbles.length,grouped,notes};
}
