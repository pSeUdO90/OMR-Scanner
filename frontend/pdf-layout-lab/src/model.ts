export type BlockKind = 'mcq' | 'digit' | 'date' | 'name' | 'choice';
export const FONT_FAMILIES = {
  sans: 'Arial, "Liberation Sans", sans-serif',
  serif: '"Times New Roman", "Liberation Serif", serif',
  mono: '"Courier New", "Liberation Mono", monospace',
  switzerland: '"Switzerland Condensed", Switzerland, "Switzerland Family", "Switzerland Regular", Arial, "Liberation Sans", Helvetica, sans-serif',
  georgia: 'Georgia, "Times New Roman", "Liberation Serif", serif',
  verdana: 'Verdana, Arial, "Liberation Sans", sans-serif',
  calibri: 'Calibri, Carlito, Arial, "Liberation Sans", sans-serif',
} as const;
export type FontFamily = keyof typeof FONT_FAMILIES;
export const TEXT_STYLES = ['regular', 'bold', 'italic', 'bold-italic'] as const;
export type TextStyle = typeof TEXT_STYLES[number];
export interface Typography {
  questionFont?: FontFamily; questionSizeMm?: number; questionStyle?: TextStyle;
  labelFont?: FontFamily; labelSizeMm?: number; labelStyle?: TextStyle;
  questionNumberOffsetMm?: number;
  questionNumberDigits?: 2 | 3;
}
export const GRID_FONT_SIZE_MIN = .8;
export const GRID_FONT_SIZE_MAX = 8;
export const QUESTION_NUMBER_OFFSET_MIN = -2;
export const QUESTION_NUMBER_OFFSET_MAX = 8;
export const OPTION_WATERMARK_GRAY = 184;
export const OPTION_WATERMARK_FILL = "#b8b8b8";
export const optionWatermarkSize = (target: {width: number; height: number; value: string}) =>
  /^[A-Za-z0-9]{1,2}$/.test(target.value)
    ? Math.min(target.width, target.height) / (target.value.length === 1 ? 2 : 3)
    : 0;
export const ANSWER_OPTION_PRESETS = ['ABCD', '1234', 'ABCDE', 'ABCDEF'] as const;
export const isFontFamily = (font: unknown): font is FontFamily =>
  typeof font === 'string' && Object.hasOwn(FONT_FAMILIES, font);
export const isTextStyle = (style: unknown): style is TextStyle =>
  TEXT_STYLES.some(value => value === style);
export const isBoldStyle = (style: TextStyle) => style === 'bold' || style === 'bold-italic';
export const isItalicStyle = (style: TextStyle) => style === 'italic' || style === 'bold-italic';
export const fontWeight = (style: TextStyle) => isBoldStyle(style) ? 700 : 400;
export const fontStyle = (style: TextStyle) => isItalicStyle(style) ? 'italic' : 'normal';
export const isAnswerOptions = (options: string) =>
  options === '1234' || /^[A-F]{1,6}$/.test(options) && new Set(options).size === options.length;

export interface Point { x: number; y: number }
export interface Bubble extends Point { width: number; height: number }
export interface TextElement extends Point {
  id: string; text: string; size: number; width: number; bold?: boolean; font?: FontFamily; style?: TextStyle;
}
export interface Mark extends Point { id: string; width: number; height: number; kind: 'fiducial' | 'timing' }
export interface Rule { id: string; x1: number; y1: number; x2: number; y2: number; stroke: number }
export interface GridBlock extends Point {
  id: string; name: string; kind: BlockKind; rows: number; cols: number;
  pitchX: number; pitchY: number; bubbleWidth: number; bubbleHeight: number;
  rowOffsets: number[]; colOffsets: number[]; rowLabels: string[];
  options: string; firstQuestion: number; binding: string;
  evidence: 'labelled' | 'inferred' | 'manual'; enabled: boolean;
}
export interface LayoutProject {
  kind: 'omr-layout-lab'; version: 1; title: string;
  page: { width: number; height: number };
  source: { filename: string; page: number; pages: number; textLayer: boolean; importedAt: string };
  blocks: GridBlock[]; texts: TextElement[]; marks: Mark[]; rules: Rule[];
  notes: string[]; background?: string; typography?: Typography;
}
export function gridTypography(b: GridBlock, typography?: Typography) {
  const defaultSize = Math.max(1.5, Math.min(2.7, b.bubbleHeight * .7));
  const labels = { font: typography?.labelFont ?? 'sans', size: typography?.labelSizeMm ?? defaultSize } as const;
  // Without an explicit label style, old projects keep bold column headings and regular metadata rows.
  const rows = b.kind === 'mcq'
    ? { font: typography?.questionFont ?? 'sans', size: typography?.questionSizeMm ?? defaultSize,
        style: typography?.questionStyle ?? 'regular' } as const
    : { ...labels, style: typography?.labelStyle ?? 'regular' } as const;
  return { labels: { ...labels, style: typography?.labelStyle ?? 'bold' } as const, rows };
}
export function gridRowLabelX(b: GridBlock, typography?: Typography) {
  const offset = b.kind === 'mcq' ? typography?.questionNumberOffsetMm ?? 0 : 0;
  let gap = 2 + offset;
  if (offset < 0) {
    // Right-aligned italics can protrude past their advance, especially at larger sizes.
    const { rows } = gridTypography(b, typography);
    gap = Math.max(.35, isItalicStyle(rows.style) ? rows.size * .1 : 0, gap);
  }
  return b.x - b.bubbleWidth / 2 - gap;
}
export function gridRowLabel(b: GridBlock, row: number, typography?: Typography) {
  return b.kind === 'mcq'
    ? String(b.firstQuestion + row).padStart(typography?.questionNumberDigits ?? 1, '0')
    : b.rowLabels[row] ?? String(row % 10);
}
export const textFont = (text: TextElement, typography?: Typography) => text.font ?? typography?.labelFont ?? 'sans';
export const textStyle = (text: TextElement): TextStyle => text.style ?? (text.bold ? 'bold' : 'regular');
export interface DetectionSettings { threshold: number; minDiameter: number; maxDiameter: number; minRows: number }
export const DEFAULT_DETECTION: DetectionSettings = { threshold: 210, minDiameter: 1.8, maxDiameter: 7.5, minRows: 3 };
export const round = (n: number, digits = 3) => Number(n.toFixed(digits));
export const median = (v: number[]) => {
  if (!v.length) return 0;
  const a = [...v].sort((x, y) => x - y), m = Math.floor(a.length / 2);
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
};
export const uid = () => crypto.randomUUID();
export const rowOffset = (b: GridBlock, r: number) => b.rowOffsets[r] ?? r * b.pitchY;
export const colOffset = (b: GridBlock, c: number) => b.colOffsets[c] ?? c * b.pitchX;
export function blockPitch(b: GridBlock, axis: 'x'|'y') {
  const count=axis==='x'?b.cols:b.rows, offset=axis==='x'?colOffset:rowOffset;
  return round(count>1?Math.min(...Array.from({length:count-1},(_,i)=>offset(b,i+1)-offset(b,i))):(axis==='x'?b.pitchX:b.pitchY));
}
export function setBlockPitch(b: GridBlock, axis:'x'|'y', pitch:number): GridBlock {
  const previous=blockPitch(b,axis), count=axis==='x'?b.cols:b.rows, offset=axis==='x'?colOffset:rowOffset;
  // Add the same change to each interval, retaining larger section gaps.
  const offsets=Array.from({length:count},(_,i)=>round(offset(b,i)+i*(pitch-previous)));
  return axis==='x'?{...b,pitchX:round(pitch),colOffsets:offsets}:{...b,pitchY:round(pitch),rowOffsets:offsets};
}
export const blockGap=(b:GridBlock,axis:'x'|'y')=>round(blockPitch(b,axis)-(axis==='x'?b.bubbleWidth:b.bubbleHeight));
export const setBlockGap=(b:GridBlock,axis:'x'|'y',gap:number)=>setBlockPitch(b,axis,(axis==='x'?b.bubbleWidth:b.bubbleHeight)+gap);
export function setBubbleSize(b:GridBlock,width:number,height:number,keepGap=true):GridBlock {
  let next=b;
  if(keepGap){next=setBlockPitch(next,'x',blockPitch(b,'x')+width-b.bubbleWidth);next=setBlockPitch(next,'y',blockPitch(b,'y')+height-b.bubbleHeight);}
  return {...next,bubbleWidth:width,bubbleHeight:height};
}
export function blockBounds(b: GridBlock) {
  return { x: b.x - b.bubbleWidth / 2, y: b.y - b.bubbleHeight / 2,
    width: colOffset(b, b.cols - 1) + b.bubbleWidth,
    height: rowOffset(b, b.rows - 1) + b.bubbleHeight };
}
export function blockTargets(b: GridBlock) {
  const targets: Array<Bubble & { row: number; col: number; value: string; question?: number }> = [];
  for (let r = 0; r < b.rows; r++) for (let c = 0; c < b.cols; c++) {
    targets.push({ x: b.x + colOffset(b, c), y: b.y + rowOffset(b, r),
      width: b.bubbleWidth, height: b.bubbleHeight, row: r, col: c,
      value: b.kind === 'mcq' || b.kind === 'choice' ? (b.options[c] || String(c + 1)) : (b.rowLabels[r] ?? String(r % 10)),
      question: b.kind === 'mcq' ? b.firstQuestion + r : undefined });
  }
  return targets;
}
export function stats(p: LayoutProject) {
  const active = p.blocks.filter(b => b.enabled);
  return { questions: active.filter(b => b.kind === 'mcq').reduce((s,b) => s+b.rows,0),
    bubbles: active.reduce((s,b) => s+b.rows*b.cols,0), blocks: active.length,
    width: median(active.map(b=>b.bubbleWidth)), height: median(active.map(b=>b.bubbleHeight)) };
}
export function resizeBlock(b: GridBlock, rows: number, cols: number): GridBlock {
  rows = Math.max(1, Math.min(300, Math.round(rows)));
  cols = Math.max(1, Math.min(40, Math.round(cols)));
  const remaining = Array.from('ABCDEFGHIJKLMNOPQRSTUVWXYZ').filter(ch=>!b.options.includes(ch));
  return { ...b, rows, cols,
    rowOffsets: Array.from({length:rows},(_,i)=>b.rowOffsets[i] ?? ((b.rowOffsets.at(-1) ?? -b.pitchY)+(i-b.rowOffsets.length+1)*b.pitchY)),
    colOffsets: Array.from({length:cols},(_,i)=>b.colOffsets[i] ?? ((b.colOffsets.at(-1) ?? -b.pitchX)+(i-b.colOffsets.length+1)*b.pitchX)),
    rowLabels: Array.from({length:rows},(_,i)=>b.rowLabels[i] ?? (b.kind==='name' ? String.fromCharCode(65+i%26) : String(i%10))),
    options: b.kind==='mcq'
      ? b.options==='1234' ? b.options : (b.options+remaining.join('')).slice(0,cols)
      : Array.from({length:cols},(_,i)=>b.options[i] || String.fromCharCode(65+i)).join('') };
}
export function setBlockOptions(b: GridBlock, options: string): GridBlock {
  return { ...(options.length === b.cols ? b : resizeBlock(b, b.rows, options.length)), options };
}
export function omrAnswerOptionIssues(p: LayoutProject): string[] {
  const active = p.blocks.filter(b=>b.enabled && b.kind==='mcq');
  const errors = active.filter(b=>b.options.length!==b.cols || !isAnswerOptions(b.options))
    .map(b=>`${b.name}: use 1234 or distinct A–F letters, one per column.`);
  if (new Set(active.map(b=>b.options)).size > 1) errors.push('Use the same answer options in the same order in every answer block.');
  return errors;
}
export function issues(p: LayoutProject): string[] {
  const messages: string[] = [];
  const seenQuestions = new Set<number>();
  for (const b of p.blocks.filter(b=>b.enabled)) {
    const box = blockBounds(b);
    if (box.x < 0 || box.y < 0 || box.x+box.width > p.page.width || box.y+box.height > p.page.height) messages.push(`${b.name}: bubbles extend beyond the page.`);
    if (b.bubbleWidth >= blockPitch(b,'x') && b.cols>1 || b.bubbleHeight >= blockPitch(b,'y') && b.rows>1) messages.push(`${b.name}: neighbouring bubbles touch or overlap.`);
    if(blockTargets(b).some(t=>p.marks.some(m=>{
      const dx=t.x-Math.max(m.x,Math.min(t.x,m.x+m.width));
      const dy=t.y-Math.max(m.y,Math.min(t.y,m.y+m.height));
      return (dx/(t.width/2))**2+(dy/(t.height/2))**2<=1;
    }))) messages.push(`${b.name}: a bubble touches an alignment or timing mark.`);
    if(blockTargets(b).some(t=>p.rules.some(line=>{
      const rx=t.width/2+line.stroke/2,ry=t.height/2+line.stroke/2;
      const sx=(line.x1-t.x)/rx,sy=(line.y1-t.y)/ry;
      const dx=(line.x2-line.x1)/rx,dy=(line.y2-line.y1)/ry;
      const length=dx*dx+dy*dy;
      const nearest=length?Math.max(0,Math.min(1,-(sx*dx+sy*dy)/length)):0;
      return (sx+nearest*dx)**2+(sy+nearest*dy)**2<=1;
    }))) messages.push(`${b.name}: a bubble touches a printed line or frame.`);
    if (b.kind === 'mcq') for(let r=0;r<b.rows;r++) {
      const q=b.firstQuestion+r;
      if(seenQuestions.has(q)) messages.push(`Question ${q} is assigned more than once.`);
      seenQuestions.add(q);
    }
  }
  const all=p.blocks.filter(b=>b.enabled);
  for(let i=0;i<all.length;i++) for(let j=i+1;j<all.length;j++) {
    const a=blockBounds(all[i]),b=blockBounds(all[j]);
    if(a.x<b.x+b.width && a.x+a.width>b.x && a.y<b.y+b.height && a.y+a.height>b.y) messages.push(`${all[i].name} overlaps ${all[j].name}.`);
  }
  if(seenQuestions.size && Math.max(...seenQuestions)!==seenQuestions.size) messages.push('Question numbering has gaps. Review each answer block’s first question.');
  return [...new Set(messages)].slice(0,30);
}
