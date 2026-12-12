import { PDFDocument, StandardFonts, rgb, pushGraphicsState, popGraphicsState, translate, scale } from 'pdf-lib';
import { FONT_FAMILIES, GRID_FONT_SIZE_MAX, GRID_FONT_SIZE_MIN, OPTION_WATERMARK_FILL, OPTION_WATERMARK_GRAY,
  QUESTION_NUMBER_OFFSET_MAX, QUESTION_NUMBER_OFFSET_MIN, blockBounds, blockTargets, optionWatermarkSize,
  colOffset, fontStyle, fontWeight, gridRowLabel, gridRowLabelX, gridTypography, isAnswerOptions, isFontFamily, isTextStyle,
  issues, round, rowOffset, stats, textFont, textStyle, type FontFamily, type LayoutProject, type TextStyle } from './model';

export function filename(title:string) {return title.replace(/[^a-z0-9_-]+/gi,'-').replace(/^-|-$/g,'').slice(0,80)||'omr-layout';}
export function download(data:BlobPart,type:string,name:string) {
  const url=URL.createObjectURL(new Blob([data],{type})),a=document.createElement('a');
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
const escape=(s:string)=>s.replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[ch]!));
export function svgText(p:LayoutProject) {
  const {width,height}=p.page;
  const lines=[`<svg xmlns="http://www.w3.org/2000/svg" width="${width}mm" height="${height}mm" viewBox="0 0 ${width} ${height}">`,
    `<title>${escape(p.title)}</title><rect width="100%" height="100%" fill="white"/>`, '<g fill="none" stroke="#111" stroke-width="0.15">'];
  for(const r of p.rules) lines.push(`<line x1="${r.x1}" y1="${r.y1}" x2="${r.x2}" y2="${r.y2}" stroke-width="${r.stroke}"/>`);
  lines.push('</g><g fill="#111">');
  for(const m of p.marks) lines.push(`<rect x="${m.x}" y="${m.y}" width="${m.width}" height="${m.height}"/>`);
  lines.push('</g><g fill="#111">');
  const family=(font:FontFamily)=>escape(FONT_FAMILIES[font]);
  const face=(style:TextStyle)=>`font-weight="${fontWeight(style)}" font-style="${fontStyle(style)}"`;
  for(const t of p.texts) for(const [row,line] of t.text.split(/\r?\n/).entries()) lines.push(`<text x="${t.x}" y="${t.y+row*t.size*1.2}" font-family="${family(textFont(t,p.typography))}" font-size="${t.size}" ${face(textStyle(t))}${t.width>0?` textLength="${t.width}" lengthAdjust="spacingAndGlyphs"`:''}>${escape(line)}</text>`);
  for(const b of p.blocks.filter(b=>b.enabled)) {
    const {labels,rows}=gridTypography(b,p.typography);
    if(b.kind==='mcq' || b.kind==='choice') for(let c=0;c<b.cols;c++) lines.push(`<text x="${b.x+colOffset(b,c)}" y="${b.y-b.bubbleHeight/2-1.8}" text-anchor="middle" font-family="${family(labels.font)}" font-size="${labels.size}" ${face(labels.style)}>${escape(b.options[c]||String(c+1))}</text>`);
    for(let r=0;r<b.rows;r++) {
      const label=gridRowLabel(b,r,p.typography);
      lines.push(`<text x="${gridRowLabelX(b,p.typography)}" y="${b.y+rowOffset(b,r)+rows.size*.35}" text-anchor="end" font-family="${family(rows.font)}" font-size="${rows.size}" ${face(rows.style)}>${escape(label)}</text>`);
    }
    for (const t of blockTargets(b)) {
      lines.push(`<ellipse cx="${t.x}" cy="${t.y}" rx="${Math.max(.1,(t.width-.15)/2)}" ry="${Math.max(.1,(t.height-.15)/2)}" fill="none" stroke="#111" stroke-width="0.15"/>`);
      const size = optionWatermarkSize(t);
      if (size >= .5) lines.push(`<text x="${t.x}" y="${t.y+size*.36}" text-anchor="middle" font-family="${family('sans')}" font-size="${size}" fill="${OPTION_WATERMARK_FILL}">${escape(t.value)}</text>`);
    }
  }
  lines.push('</g></svg>');return lines.join('\n');
}

// PDF-lib can only embed its standard fonts here. Keep the requested style and
// use the corresponding serif/sans/mono family rather than bundling desktop fonts.
const pdfSans = {regular:StandardFonts.Helvetica,bold:StandardFonts.HelveticaBold,
  italic:StandardFonts.HelveticaOblique,'bold-italic':StandardFonts.HelveticaBoldOblique};
const pdfSerif = {regular:StandardFonts.TimesRoman,bold:StandardFonts.TimesRomanBold,
  italic:StandardFonts.TimesRomanItalic,'bold-italic':StandardFonts.TimesRomanBoldItalic};
const pdfMono = {regular:StandardFonts.Courier,bold:StandardFonts.CourierBold,
  italic:StandardFonts.CourierOblique,'bold-italic':StandardFonts.CourierBoldOblique};
const standardFonts:Record<FontFamily,Record<TextStyle,StandardFonts>> = {
  sans:pdfSans,serif:pdfSerif,mono:pdfMono,switzerland:pdfSans,georgia:pdfSerif,verdana:pdfSans,calibri:pdfSans,
};

export async function exportPdf(p:LayoutProject) {
  const errors=issues(p);if(errors.length) throw new Error(`Fix the layout checks before printing: ${errors[0]}`);
  const doc=await PDFDocument.create();
  const fonts=new Map<StandardFonts,Awaited<ReturnType<PDFDocument['embedFont']>>>();
  const needed = new Set([StandardFonts.Helvetica]);
  for (const t of p.texts) needed.add(standardFonts[textFont(t,p.typography)][textStyle(t)]);
  for (const b of p.blocks.filter(b=>b.enabled)) {
    const {labels,rows}=gridTypography(b,p.typography);
    if(b.kind==='mcq'||b.kind==='choice') needed.add(standardFonts[labels.font][labels.style]);
    needed.add(standardFonts[rows.font][rows.style]);
  }
  for(const name of needed) fonts.set(name,await doc.embedFont(name));
  const mm=72/25.4;
  const page=doc.addPage([p.page.width*mm,p.page.height*mm]);
  const y=(n:number)=>(p.page.height-n)*mm;
  function text(s:string,x:number,baseline:number,size:number,style:TextStyle='regular',align:'start'|'middle'|'end'='start',width=0,font:FontFamily='sans',color=rgb(0,0,0)) {
    if(s.includes('\n')){s.split(/\r?\n/).forEach((line,row)=>text(line,x,baseline+row*size*1.2,size,style,align,width,font,color));return;}
    const selected=fonts.get(standardFonts[font][style])!;
    // Standard PDF fonts cover the supplied Latin template. Use the browser's
    // Print option for other scripts; never silently discard unsupported text.
    let advance:number;
    try {advance=selected.widthOfTextAtSize(s,size*mm);} catch {throw new Error('A text field contains characters outside the PDF font. Use Print / Save PDF for that layout, or export SVG.');}
    if(width>0 && advance>0){
      page.pushOperators(pushGraphicsState(),translate(x*mm,y(baseline)),scale(width*mm/advance,1));
      page.drawText(s,{x:0,y:0,size:size*mm,lineHeight:size*mm*1.2,font:selected,color});
      page.pushOperators(popGraphicsState());
    }else page.drawText(s,{x:x*mm-(align==='middle'?advance/2:align==='end'?advance:0),y:y(baseline),size:size*mm,lineHeight:size*mm*1.2,font:selected,color});
  }
  for(const r of p.rules) page.drawLine({start:{x:r.x1*mm,y:y(r.y1)},end:{x:r.x2*mm,y:y(r.y2)},thickness:r.stroke*mm});
  for(const m of p.marks) page.drawRectangle({x:m.x*mm,y:y(m.y+m.height),width:m.width*mm,height:m.height*mm,color:rgb(0,0,0)});
  for(const t of p.texts) text(t.text,t.x,t.y,t.size,textStyle(t),'start',t.width,textFont(t,p.typography));
  for(const b of p.blocks.filter(b=>b.enabled)) {
    const {labels,rows}=gridTypography(b,p.typography);
    if(b.kind==='mcq' || b.kind==='choice') for(let c=0;c<b.cols;c++) text(b.options[c]||String(c+1),b.x+colOffset(b,c),b.y-b.bubbleHeight/2-1.8,labels.size,labels.style,'middle',0,labels.font);
    for(let r=0;r<b.rows;r++) text(gridRowLabel(b,r,p.typography),gridRowLabelX(b,p.typography),b.y+rowOffset(b,r)+rows.size*.35,rows.size,rows.style,'end',0,rows.font);
    for (const t of blockTargets(b)) {
      page.drawEllipse({x:t.x*mm,y:y(t.y),xScale:Math.max(.1,(t.width-.15)/2)*mm,yScale:Math.max(.1,(t.height-.15)/2)*mm,borderWidth:.15*mm,borderColor:rgb(0,0,0)});
      const size = optionWatermarkSize(t);
      if (size >= .5) {
        const gray = OPTION_WATERMARK_GRAY / 255;
        text(t.value,t.x,t.y+size*.36,size,'regular','middle',0,'sans',rgb(gray,gray,gray));
      }
    }
  }
  doc.setTitle(p.title);doc.setProducer('OMR Layout Lab');
  return await doc.save();
}

export function mappingDocument(p:LayoutProject) {
  return {documentMetadata:{schema:'omr-layout-lab-mapping',version:1,units:'mm',pageSize:{widthMm:p.page.width,heightMm:p.page.height},
    totalQuestions:stats(p).questions,coordinateOrigin:'top-left',source:p.source},
    dataBlocks:p.blocks.filter(b=>b.enabled).map(b=>({blockId:b.id,label:b.name,dbColumnBinding:b.binding,
      blockType:({mcq:'GRID_MCQ',digit:'GRID_DIGIT',date:'GRID_DATE',name:'GRID_NAME',choice:'GRID_CHOICE'} as const)[b.kind],
      dimensions:{rows:b.rows,cols:b.cols,isColumnMajor:b.kind!=='mcq'},firstQuestion:b.kind==='mcq'?b.firstQuestion:undefined,
      bubble:{widthMm:b.bubbleWidth,heightMm:b.bubbleHeight},spacing:{horizontalPitchMm:b.pitchX,verticalPitchMm:b.pitchY,rowOffsetsMm:b.rowOffsets,columnOffsetsMm:b.colOffsets},
      boundsMm:blockBounds(b),targets:blockTargets(b).map((t,i)=>({targetId:i+1,gridPosition:{row:t.row+1,col:t.col+1},value:t.value,question:t.question,
        centerMm:{x:t.x,y:t.y},centerRelative:{xPct:round(t.x/p.page.width*100,6),yPct:round(t.y/p.page.height*100,6)}}))})),
    alignmentMarks:p.marks};
}

// The old Studio only supports a shared square-cell grid. This bridge explicitly
// reflows blocks; it must never be presented as a faithful coordinate export.
export function legacyStudioDocument(p:LayoutProject) {
  const enabled=p.blocks.filter(b=>b.enabled),answers=enabled.filter(b=>b.kind==='mcq');
  const total=answers.reduce((s,b)=>s+b.rows,0);
  if(!total || total>300) throw new Error('The Studio bridge supports 1–300 questions. Use the editable project for this layout.');
  const sets=[...new Set(answers.map(b=>b.options))];
  if(sets.length!==1 || !isAnswerOptions(sets[0]) || sets[0].length<2 || answers.some(b=>b.cols!==b.options.length))
    throw new Error('Studio needs the same 1234 or distinct A–F answer options in every question block.');
  const cell=Math.min(4.2,(p.page.height-105)/Math.min(50,total));
  if(cell<3.4) throw new Error('This page is too small for the Studio bridge. Use the editable project instead.');
  const gridCols=Math.floor(p.page.width/cell),gridRows=Math.floor(p.page.height/cell);
  const bubble=Math.min(cell-.8,stats(p).height||3);
  const maxRows=Math.floor((p.page.height-100)/cell);
  const columns=Math.max(1,Math.ceil(total/maxRows));
  if(columns>6) throw new Error('The reflow would need more than six question columns.');
  const optionSet=sets[0],unit=optionSet.length+1;
  const safe=5,available=gridCols-safe*2,gap=Math.floor((available-columns*unit)/Math.max(1,columns-1));
  if(gap<0) throw new Error('Too many option columns for this page.');
  const questionRow=Math.ceil(78/cell),blocks:Record<string,unknown>[]=[];
  let q=1;
  const rowsPerColumn=Math.ceil(total/columns);
  for(let c=0;c<columns;c++) {
    const rows=Math.min(rowsPerColumn,total-q+1);if(rows<1) break;
    blocks.push({id:`questions-${c+1}`,blockId:`questions_${c+1}`,dbColumnBinding:`student_responses.q_${q}_to_${q+rows-1}`,blockType:'GRID_MCQ',label:`Questions ${q}–${q+rows-1}`,
      col0:safe+c*(unit+gap),row0:questionRow,cols:unit,rows,options:optionSet,startQ:q,endQ:q+rows-1});q+=rows;
  }
  let metaCol=safe;
  for(const [i,b] of enabled.filter(b=>b.kind!=='mcq' && b.kind!=='choice').entries()) {
    const dateGrouped=b.kind==='date' && b.cols===6;
    const width=b.cols+(dateGrouped?2:0);
    if(b.rows!==10 || metaCol+width>gridCols-safe) throw new Error('The Studio bridge cannot fit all metadata grids. Use the editable project.');
    blocks.push({id:`metadata-${i+1}`,blockId:i===0?'roll_number_grid':`metadata_${i+1}`,dbColumnBinding:b.binding||`metadata.field_${i+1}`,
      blockType:b.kind==='date'?'GRID_DATE':'GRID_DIGIT',label:b.name,col0:metaCol,row0:5,cols:b.cols,rows:10,
      ...(dateGrouped?{dateGrouped}:{} )});metaCol+=width+2;
  }
  const geometry={pageWidthMm:p.page.width,pageHeightMm:p.page.height,cellMm:cell,gridCols,gridRows,bubbleDiameterMm:bubble,bubbleGapMm:cell-bubble,
    fiducialMm:6,fiducialInsetMm:5,fiducialKeepoutMm:4,timingWidthMm:3,timingHeightMm:2,syncTimingToBubbleRows:false,extraTimingRows:0,
    marginLeftMm:0,marginRightMm:0,marginTopMm:0,marginBottomMm:0,contentCol0:safe,contentCol1:gridCols-safe,contentRow0:5,contentRow1:gridRows-5};
  const {questionFont,questionSizeMm,questionStyle,labelFont,labelSizeMm,labelStyle,questionNumberOffsetMm,questionNumberDigits}=p.typography??{};
  return {kind:'gyana-omr-studio',version:1,config:{title:p.title+' (Studio reflow)',questionCount:total,questionColumns:columns,optionSet,rollCols:enabled.find(b=>b.kind==='digit')?.cols||8,subjectCols:3,seriesCols:3,
      ...(p.typography ? {typography:{questionFont,questionSizeMm,questionStyle,labelFont,labelSizeMm,labelStyle,questionNumberOffsetMm,questionNumberDigits}} : {})},
    geometry,blocks,mapping:{documentMetadata:{pageSize:{widthMm:p.page.width,heightMm:p.page.height},referenceAnchorTopLeft:{xPct:5/p.page.width*100,yPct:5/p.page.height*100},grid:{cellMm:cell,columns:gridCols,rows:gridRows,bubbleDiameterMm:bubble}},dataBlocks:[]},
    importNote:'Reflowed for the legacy square-grid editor. Original coordinates, oval shapes and irregular row gaps are preserved in the OMR Layout Lab project, not this bridge export.'};
}

function finite(value:unknown,min:number,max:number,label:string) {
  if(typeof value!=='number' || !Number.isFinite(value) || value<min || value>max) throw new Error(`Invalid ${label}.`);
  return value;
}
export function parseProject(raw:unknown):LayoutProject {
  if(!raw || typeof raw!=='object' || Array.isArray(raw)) throw new Error('This JSON is not an OMR Layout Lab project.');
  const p=raw as LayoutProject;
  if(p.kind!=='omr-layout-lab' || p.version!==1 || !p.page || !Array.isArray(p.blocks) || !Array.isArray(p.texts) || !Array.isArray(p.marks) || !Array.isArray(p.rules)) throw new Error('Open an OMR Layout Lab project JSON (version 1).');
  finite(p.page.width,40,1000,'page width');finite(p.page.height,40,1000,'page height');
  if(typeof p.title!=='string' || p.title.length>250 || p.blocks.length>100 || p.texts.length>1800 || p.marks.length>200 || p.rules.length>200) throw new Error('This project exceeds the supported size.');
  if(p.typography!==undefined) {
    if(!p.typography || typeof p.typography!=='object' || Array.isArray(p.typography)) throw new Error('Invalid typography settings.');
    for(const font of [p.typography.questionFont,p.typography.labelFont])
      if(font!==undefined && !isFontFamily(font)) throw new Error('Invalid grid font family.');
    for(const size of [p.typography.questionSizeMm,p.typography.labelSizeMm])
      if(size!==undefined) finite(size,GRID_FONT_SIZE_MIN,GRID_FONT_SIZE_MAX,'grid font size');
    for(const style of [p.typography.questionStyle,p.typography.labelStyle])
      if(style!==undefined && !isTextStyle(style)) throw new Error('Invalid grid font style.');
    if(p.typography.questionNumberOffsetMm!==undefined)
      finite(p.typography.questionNumberOffsetMm,QUESTION_NUMBER_OFFSET_MIN,QUESTION_NUMBER_OFFSET_MAX,'question number offset');
    const digits=p.typography.questionNumberDigits;
    if(digits!==undefined && digits!==2 && digits!==3) throw new Error('Question numbers must use two or three digits.');
  }
  const ids=new Set<string>();
  for(const b of p.blocks) {
    if(!b || typeof b.id!=='string' || ids.has(b.id) || typeof b.name!=='string' || !['mcq','digit','date','name','choice'].includes(b.kind) || typeof b.options!=='string' || typeof b.binding!=='string' || typeof b.enabled!=='boolean') throw new Error('Invalid or duplicate block.');
    ids.add(b.id);finite(b.rows,1,300,'row count');finite(b.cols,1,40,'column count');
    if(!Number.isInteger(b.rows)||!Number.isInteger(b.cols)) throw new Error('Block dimensions must be whole numbers.');
    finite(b.x,-100,1500,'block position');finite(b.y,-100,1500,'block position');
    for(const v of [b.pitchX,b.pitchY,b.bubbleWidth,b.bubbleHeight]) finite(v,.1,100,'bubble geometry');
    finite(b.firstQuestion,1,10000,'first question');
    if(!Number.isInteger(b.firstQuestion)) throw new Error('Question numbers must be whole numbers.');
    for(const offsets of [b.rowOffsets,b.colOffsets]) if(!Array.isArray(offsets) || offsets.length>300 || offsets.some((n,i)=>typeof n!=='number' || !Number.isFinite(n) || n<0 || n>1500 || i>0 && n<=offsets[i-1])) throw new Error('Invalid grid offsets.');
    if(!Array.isArray(b.rowLabels) || b.rowLabels.length>300 || b.rowLabels.some(v=>typeof v!=='string'||v.length>50)) throw new Error('Invalid row labels.');
  }
  for(const t of p.texts) {
    if(!t||typeof t.id!=='string'||typeof t.text!=='string'||t.text.length>2000) throw new Error('Invalid text element.');
    if(t.font!==undefined&&!isFontFamily(t.font)) throw new Error('Invalid text font family.');
    if(t.style!==undefined&&!isTextStyle(t.style)) throw new Error('Invalid text font style.');
    if((t.style===undefined||t.bold!==undefined)&&typeof t.bold!=='boolean') throw new Error('Invalid text font weight.');
    finite(t.x,-100,1500,'text position');finite(t.y,-100,1500,'text position');finite(t.width,0,2000,'text width');finite(t.size,.5,100,'font size');
  }
  for(const m of p.marks) {
    if(typeof m.id!=='string'||!['timing','fiducial'].includes(m.kind)) throw new Error('Invalid alignment mark.');
    finite(m.x,0,1500,'mark position');finite(m.y,0,1500,'mark position');finite(m.width,.1,100,'mark width');finite(m.height,.1,100,'mark height');
  }
  for(const r of p.rules) {for(const v of [r.x1,r.y1,r.x2,r.y2]) finite(v,-100,1500,'line position');finite(r.stroke,.05,5,'line weight');}
  if(p.background && (typeof p.background!=='string' || p.background.length>12_000_000 || !/^data:image\/(?:png|jpeg);base64,[a-z0-9+/=]+$/i.test(p.background))) throw new Error('Invalid project reference image.');
  if(!p.source || typeof p.source.filename!=='string' || !Array.isArray(p.notes) || p.notes.some(n=>typeof n!=='string')) throw new Error('Project metadata is missing.');
  finite(p.source.page,1,5000,'source page');finite(p.source.pages,1,5000,'source page count');
  if(!Number.isInteger(p.source.page)||!Number.isInteger(p.source.pages)||p.source.page>p.source.pages) throw new Error('Invalid source page range.');
  return structuredClone(p);
}
