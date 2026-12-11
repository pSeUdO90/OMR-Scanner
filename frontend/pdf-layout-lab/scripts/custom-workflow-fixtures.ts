import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {setBubbleSize,setBlockPitch,blockGap,blockBounds,issues} from '../src/model';
import {parseProject,exportPdf} from '../src/export';

async function main(){
  const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
  const source=parseProject(JSON.parse(readFileSync(path.join(root,'backend/tests/fixtures/pdf_project.json'),'utf8')));
  const fixtures=path.join(root,'backend/tests/fixtures/custom_pdf');mkdirSync(fixtures,{recursive:true});
  const profiles=[{name:'large-oval',width:4.3,height:3.6,gapX:1.2,gapY:.9},{name:'wide-oval',width:6,height:3.8,gapX:.8,gapY:.7},{name:'close-round',width:4.2,height:4.2,gapX:.3,gapY:.1}];
  for(const profile of profiles){
    const p=structuredClone(source);p.title=`PDF workflow - ${profile.name}`;delete p.background;
    let index=0;
    p.blocks=p.blocks.map(b=>{
      if(b.kind==='mcq'){
        const i=index++;let next=setBubbleSize(b,profile.width,profile.height);
        if(profile.width===6 && i===3) next={...next,x:next.x-1.5};
        next=setBlockPitch(next,'x',profile.width+profile.gapX+i*.05);
        return setBlockPitch(next,'y',profile.height+profile.gapY-(profile.gapY>.1?i*.05:0));
      }
      let next=setBubbleSize(b,4,3.5);next=setBlockPitch(next,'x',5);return setBlockPitch(next,'y',4);
    });
    const problems=issues(p);if(problems.length)throw new Error(profile.name+': '+problems.join('; '));
    writeFileSync(path.join(fixtures,profile.name+'.json'),JSON.stringify(p,null,2));
    writeFileSync(path.join(fixtures,profile.name+'.pdf'),await exportPdf(p));
    console.log(profile.name,p.blocks.filter(b=>b.kind==='mcq').map(b=>({width:b.bubbleWidth,height:b.bubbleHeight,gapX:blockGap(b,'x'),gapY:blockGap(b,'y'),bottom:blockBounds(b).y+blockBounds(b).height})));
  }
}
void main();
