import { getDocument, GlobalWorkerOptions, Util } from 'pdfjs-dist';
import type { TextItem } from 'pdfjs-dist/types/src/display/api';
import workerURL from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { numericHeaderTexts, type DetectionResult } from './detect';
import { colOffset, type DetectionSettings, type LayoutProject, type TextElement } from './model';

GlobalWorkerOptions.workerSrc=workerURL;
export interface PdfImport { project:LayoutProject; pixels:Uint8ClampedArray; width:number; height:number; result:DetectionResult }

export async function readPdf(file:File,pageNumber:number,settings:DetectionSettings,password:string,onProgress:(message:string)=>void):Promise<PdfImport> {
  if(file.size>35*1024*1024) throw new Error('Choose a PDF smaller than 35 MB.');
  const header=new TextDecoder().decode(await file.slice(0,1024).arrayBuffer());
  if(!header.includes('%PDF-')) throw new Error('This file is not a PDF. Choose a PDF or open an exported project JSON.');
  onProgress('Reading the PDF…');
  const base=new URL(import.meta.env.BASE_URL,document.baseURI);
  const task=getDocument({data:new Uint8Array(await file.arrayBuffer()),password:password||undefined,
    enableXfa:false,standardFontDataUrl:new URL('pdf-assets/standard_fonts/',base).href,
    cMapUrl:new URL('pdf-assets/cmaps/',base).href,cMapPacked:true,wasmUrl:new URL('pdf-assets/wasm/',base).href,
    iccUrl:new URL('pdf-assets/iccs/',base).href});
  let pdf;
  try { pdf=await task.promise; } catch(error) {
    if(error && typeof error==='object' && 'name' in error && String(error.name).includes('Password')) throw new Error('This PDF is password protected. Enter its password in Import settings, then try again.');
    throw error;
  }
  try {
    if(pageNumber<1 || pageNumber>pdf.numPages) throw new Error(`This PDF has ${pdf.numPages} page(s). Choose a page within that range.`);
    const page=await pdf.getPage(pageNumber);
    const unscaled=page.getViewport({scale:1});
    const pageWidth=unscaled.width*25.4/72,pageHeight=unscaled.height*25.4/72;
    if(pageWidth>1000 || pageHeight>1000 || pageWidth<40 || pageHeight<40) throw new Error('Supported page dimensions are between 40 mm and 1 metre. Check the PDF page size.');
    const scale=Math.min(3,Math.sqrt(6_000_000/(unscaled.width*unscaled.height)));
    const viewport=page.getViewport({scale});
    onProgress(`Rendering page ${pageNumber} of ${pdf.numPages}…`);
    const canvas=document.createElement('canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
    const context=canvas.getContext('2d',{willReadFrequently:true});
    if(!context) throw new Error('Your browser could not create a canvas. Try a current desktop browser.');
    await page.render({canvas,canvasContext:context,viewport,background:'white'}).promise;
    const content=await page.getTextContent();
    const texts:TextElement[]=[];
    for(const token of content.items) {
      if(!('str' in token) || !token.str.trim()) continue;
      const item=token as TextItem,tx=Util.transform(unscaled.transform,item.transform);
      const mm=25.4/72;
      const sourceFace=page.commonObjs.has(item.fontName)?page.commonObjs.get(item.fontName):undefined;
      const sourceName=sourceFace?.systemFontInfo?.baseFontName||content.styles[item.fontName]?.fontFamily||'';
      const bold=!!(sourceFace?.bold||sourceFace?.black||/bold|black|heavy/i.test(sourceName));
      const italic=!!(sourceFace?.italic||/italic|oblique/i.test(sourceName));
      texts.push({id:`text-${texts.length}`,text:item.str.trim(),x:tx[4]*mm,y:tx[5]*mm,
        size:Math.max(.8,Math.hypot(tx[2],tx[3])*mm),width:item.width*mm,
        bold,style:italic?(bold?'bold-italic':'italic'):(bold?'bold':'regular')});
    }
    const raw=context.getImageData(0,0,canvas.width,canvas.height).data;
    onProgress('Measuring bubbles and grouping the blocks…');
    const result=await analyseInWorker(raw,canvas.width,canvas.height,pageWidth,pageHeight,texts,settings);
    // Retain a modest reference image; exports regenerate the editable objects,
    // so moving a block never leaves baked-in bubbles under its old position.
    const preview=document.createElement('canvas');
    preview.width=Math.min(1500,canvas.width);preview.height=Math.round(canvas.height*preview.width/canvas.width);
    preview.getContext('2d')!.drawImage(canvas,0,0,preview.width,preview.height);
    const project:LayoutProject={kind:'omr-layout-lab',version:1,title:file.name.replace(/\.pdf$/i,''),page:{width:pageWidth,height:pageHeight},
      source:{filename:file.name,page:pageNumber,pages:pdf.numPages,textLayer:!!texts.length,importedAt:new Date().toISOString()},
      blocks:result.blocks,texts:removeGeneratedLabels(texts,result),marks:result.marks,rules:result.rules,notes:result.notes,background:preview.toDataURL('image/png')};
    return {project,pixels:raw,width:canvas.width,height:canvas.height,result};
  } finally {await task.destroy();}
}

function removeGeneratedLabels(texts:TextElement[],result:DetectionResult) {
  const numericHeaders=new Set(result.blocks.filter(b=>b.kind==='mcq' && b.options==='1234')
    .flatMap(b=>numericHeaderTexts(texts,Array.from({length:b.cols},(_,c)=>b.x+colOffset(b,c)),b.y,b.bubbleHeight)));
  return texts.filter(t=>!numericHeaders.has(t.id) && !result.blocks.some(b=>{
    const middle=t.x+t.width/2,cy=t.y-t.size*.35;
    const lastX=b.x+(b.colOffsets.at(-1)||0),lastY=b.y+(b.rowOffsets.at(-1)||0);
    const short=/^[A-Z0-9 .]+$/.test(t.text) && t.text.length<=24;
    const rowLabel=/^\d{1,4}[.)]?$/.test(t.text) && t.x+t.width<b.x-1 && t.x+t.width>b.x-11 && cy>=b.y-2 && cy<=lastY+2;
    const topLabel=short && cy<b.y-1 && cy>b.y-9 && middle>=b.x-2 && middle<=lastX+2 && /^[A-Z ]+$/.test(t.text);
    const inside=short && middle>=b.x-b.bubbleWidth/2 && middle<=lastX+b.bubbleWidth/2 && cy>=b.y-b.bubbleHeight/2 && cy<=lastY+b.bubbleHeight/2;
    return rowLabel || topLabel || inside;
  }));
}

function analyseInWorker(pixels:Uint8ClampedArray,width:number,height:number,pageWidth:number,pageHeight:number,texts:TextElement[],settings:DetectionSettings):Promise<DetectionResult> {
  return new Promise((resolve,reject)=>{
    const worker=new Worker(new URL('./analysis.worker.ts',import.meta.url),{type:'module'});
    const copy=pixels.slice();
    const timer=setTimeout(()=>{worker.terminate();reject(new Error('Analysis took too long. Try a smaller or clearer PDF.'));},45000);
    const finish=()=>{clearTimeout(timer);worker.terminate();};
    worker.onmessage=e=>{finish();if(e.data.ok) resolve(e.data.result);else reject(new Error(e.data.error));};
    worker.onerror=e=>{finish();reject(new Error(e.message||'The analysis worker could not start. Reload the page and try again.'));};
    worker.postMessage({width,height,pageWidth,pageHeight,buffer:copy.buffer,texts,settings},[copy.buffer]);
  });
}
