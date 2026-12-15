import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { ANSWER_OPTION_PRESETS, DEFAULT_DETECTION, FONT_FAMILIES, GRID_FONT_SIZE_MAX, GRID_FONT_SIZE_MIN, OPTION_WATERMARK_FILL, optionWatermarkSize,
  QUESTION_NUMBER_OFFSET_MAX, QUESTION_NUMBER_OFFSET_MIN, TEXT_STYLES,
  blockBounds, blockTargets, colOffset, fontStyle, fontWeight, gridRowLabel, gridRowLabelX, gridTypography,
  isAnswerOptions, isBoldStyle, isFontFamily, isTextStyle, issues, omrAnswerOptionIssues,
  resizeBlock, round, rowOffset, setBlockOptions, stats, textFont, textStyle, uid,
  blockPitch, blockGap, setBlockPitch, setBlockGap, setBubbleSize,
  type DetectionSettings, type FontFamily, type GridBlock, type LayoutProject, type TextElement, type TextStyle, type Typography } from './model';
import { download, exportPdf, filename, legacyStudioDocument, mappingDocument, parseProject, svgText } from './export';
import { readPdf } from './pdf';
import { loadDraft, saveDraft } from './storage';

type Mode='original'|'overlay'|'regenerated';
type Selection={type:'block'|'text'|'mark'|'rule';id:string}|null;
const labels={mcq:'Answer block',digit:'Digit grid',date:'Date grid',name:'Name grid',choice:'Choice grid'};
const embedChannel=new URLSearchParams(location.search).get('channel')||'';
const embedded=window.parent!==window && new URLSearchParams(location.search).get('embedded')==='1' && !!embedChannel;
function Icon({name,size=20}:{name:string;size?:number}) {
  const paths:Record<string,React.ReactNode>={
    upload:<><path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/></>,
    download:<><path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/></>,
    grid:<><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
    file:<><path d="M14 2H5v20h14V7zm0 0v6h5M8 12h8M8 16h8"/></>,
    check:<path d="m5 12 4 4L19 6"/>,
    undo:<path d="m8 3-5 5 5 5M3 8h10a7 7 0 0 1 0 14"/>,
    redo:<path d="m16 3 5 5-5 5M21 8H11a7 7 0 0 0 0 14"/>,
    plus:<path d="M12 4v16M4 12h16"/>,
    close:<path d="m5 5 14 14M19 5 5 19"/>,
    trash:<><path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7"/></>,
    lock:<><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/></>,
    info:<><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v1"/></>,
    ruler:<><path d="m3 15 12-12 6 6L9 21zm4-4 3 3m1-7 3 3m1-7 3 3"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]||paths.grid}</svg>;
}
function NumberField({label,value,onChange,onClear,min=-100,max=1000,step=.1,unit='mm'}:{label:string;value?:number;onChange:(n:number)=>void;onClear?:()=>void;min?:number;max?:number;step?:number;unit?:string}) {
  const formatted=value===undefined?'':String(round(value));
  const [draft,setDraft]=useState(formatted);const focused=useRef(false);
  useEffect(()=>{if(!focused.current)setDraft(formatted);},[formatted]);
  return <label className="field"><span>{label}{unit && <em>{unit}</em>}</span><input type="number" aria-label={label} value={draft} min={min} max={max} step={step} placeholder={onClear?'Auto':undefined}
    onFocus={()=>{focused.current=true;}} onChange={e=>setDraft(e.target.value)} onBlur={()=>{
      focused.current=false;const n=Number(draft);
      if(draft.trim() && Number.isFinite(n)) {const next=Math.max(min,Math.min(max,n));setDraft(String(round(next)));if(next!==value)onChange(next);}
      else if(!draft.trim() && onClear && value!==undefined)onClear();
      else setDraft(formatted);
    }} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}}/></label>;
}

function FontField({label,value,onChange,defaultLabel='Default (sans-serif)'}:{label:string;value?:FontFamily;onChange:(font?:FontFamily)=>void;defaultLabel?:string}) {
  return <label className="field"><span>{label}</span><select value={value??''} onChange={e=>onChange(isFontFamily(e.target.value)?e.target.value:undefined)}>
    <option value="">{defaultLabel}</option><option value="sans">Sans-serif</option><option value="serif">Serif</option><option value="mono">Monospace</option>
    <option value="switzerland">Switzerland Family</option><option value="georgia">Georgia</option><option value="verdana">Verdana</option><option value="calibri">Calibri</option>
  </select></label>;
}

const styleLabels:Record<TextStyle,string>={regular:'Regular',bold:'Bold',italic:'Italic','bold-italic':'Bold Italic'};
function StyleField({label,value,onChange,defaultLabel}:{label:string;value?:TextStyle;onChange:(style?:TextStyle)=>void;defaultLabel?:string}) {
  return <label className="field"><span>{label}</span><select value={value??''} onChange={e=>onChange(isTextStyle(e.target.value)?e.target.value:undefined)}>
    {defaultLabel&&<option value="">{defaultLabel}</option>}
    {TEXT_STYLES.map(style=><option key={style} value={style}>{styleLabels[style]}</option>)}
  </select></label>;
}

function AnswerOptionField({value,onChange}:{value:string;onChange:(options:string)=>void}) {
  const [draft,setDraft]=useState(value);
  useEffect(()=>setDraft(value),[value]);
  return <label className="field"><span>Answer options</span><input aria-label="Answer options" value={draft} maxLength={40}
    onChange={e=>setDraft(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g,''))}
    onBlur={()=>{if(draft && draft!==value)onChange(draft);else setDraft(value);}}
    onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}}/></label>;
}

export default function App() {
  const [project,setProject]=useState<LayoutProject|null>(null);
  const [selection,setSelection]=useState<Selection>(null),[mode,setMode]=useState<Mode>('overlay');
  const [zoom,setZoom]=useState(75),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [draft,setDraft]=useState<LayoutProject|null>(null),[saveState,setSaveState]=useState('Saved on this device');
  const [tab,setTab]=useState<'blocks'|'text'|'lines'>('blocks'),[settings,setSettings]=useState(DEFAULT_DETECTION);
  const [file,setFile]=useState<File|null>(null),[page,setPage]=useState(1),[password,setPassword]=useState('');
  const [exportOpen,setExportOpen]=useState(false),[bridgeOpen,setBridgeOpen]=useState(false),[helpOpen,setHelpOpen]=useState(false),[addOpen,setAddOpen]=useState(false);
  const [drop,setDrop]=useState(false),[historyTick,setHistoryTick]=useState(0);
  const [keepBubbleGap,setKeepBubbleGap]=useState(true);
  const [hostReadOnly,setHostReadOnly]=useState(false),[hostSaving,setHostSaving]=useState(false);
  const [hostProgress,setHostProgress]=useState<{processing:boolean;percent?:number}>({processing:false});
  const hostSavedProject=useRef<LayoutProject|null>(null);
  const history=useRef<LayoutProject[]>([]),future=useRef<LayoutProject[]>([]),input=useRef<HTMLInputElement>(null),jsonInput=useRef<HTMLInputElement>(null);
  const stage=useRef<HTMLDivElement>(null),paper=useRef<SVGSVGElement>(null);
  const drag=useRef<{selection:NonNullable<Selection>;x:number;y:number;base:LayoutProject;moved:boolean}|null>(null);
  useEffect(()=>{if(!embedded)void loadDraft().then(p=>{if(p)setDraft(parseProject(p));}).catch(()=>{});},[]);
  useEffect(()=>{
    if(!project)return;if(embedded){setSaveState(project===hostSavedProject.current?'Saved to OMR':'Save to OMR to keep this layout');return;}setSaveState('Saving…');
    const timer=setTimeout(()=>{void saveDraft(project).then(()=>setSaveState('Saved on this device')).catch(()=>setSaveState('Download JSON to save this project'));},900);
    return()=>clearTimeout(timer);
  },[project]);
  useEffect(()=>{
    if(!embedded)return;
    const receive=(event:MessageEvent)=>{
      if(event.source!==window.parent || event.origin!==location.origin || event.data?.channel!==embedChannel)return;
      if(event.data.type==='omr:init'){
        setHostReadOnly(!!event.data.in_use);
        if(event.data.project)try{const saved=parseProject(event.data.project);hostSavedProject.current=saved;open(saved);setNotice(event.data.in_use?'This layout is used by an exam. Save a copy to keep the existing exam geometry unchanged.':'Edit the measured layout, then save it to OMR.');}catch(e){setError(e instanceof Error?e.message:'The saved layout could not be opened.');}
      }
      if(event.data.type==='omr:save-progress') setHostProgress({processing:event.data.processing,percent:event.data.percent});
      if(event.data.type==='omr:save-result'){
        setHostSaving(false);
        if(event.data.ok){setSaveState('Saved to OMR');setNotice('Saved to OMR layouts. You can now select this layout when creating an exam.');setProject(p=>{if(!p)return p;const saved=event.data.name&&event.data.name!==p.title?{...p,title:event.data.name}:p;hostSavedProject.current=saved;return saved;});}
        else setError(String(event.data.error||'The layout could not be saved.'));
      }
    };
    window.addEventListener('message',receive);
    window.parent.postMessage({type:'omr:ready',channel:embedChannel},location.origin);
    return()=>window.removeEventListener('message',receive);
  },[]);
  function saveToOmr(){
    if(!project||hostSaving)return;
    const problems=[...omrAnswerOptionIssues(project),...issues(project)];if(problems.length){setError(`Fix the layout checks before saving: ${problems[0]}`);return;}
    setError('');setHostProgress({processing:false});setHostSaving(true);
    window.parent.postMessage({type:'omr:save',channel:embedChannel,project},location.origin);
  }
  const fit=(p=project)=>{if(!p||!stage.current)return;const el=stage.current;setZoom(Math.max(20,Math.min(180,Math.floor(Math.min((el.clientWidth-64)/6,(el.clientHeight-65)/6*p.page.width/p.page.height)))));};
  function change(fn:(p:LayoutProject)=>LayoutProject) {
    if(!project)return;history.current=[...history.current.slice(-29),project];future.current=[];
    setProject(fn(project));setHistoryTick(n=>n+1);
  }
  function open(p:LayoutProject) {
    if(project)history.current=[...history.current.slice(-29),project];future.current=[];
    setProject(p);setSelection(null);setError('');setNotice('');setMode(p.background?'overlay':'regenerated');setTab('blocks');setHistoryTick(n=>n+1);
    requestAnimationFrame(()=>fit(p));
  }
  function undo() {if(!project||!history.current.length)return;const old=history.current.pop()!;future.current.push(project);setProject(old);setSelection(null);setHistoryTick(n=>n+1);}
  function redo() {if(!project||!future.current.length)return;const next=future.current.pop()!;history.current.push(project);setProject(next);setSelection(null);setHistoryTick(n=>n+1);}
  useEffect(()=>{
    const listener=(e:KeyboardEvent)=>{
      const target=e.target as HTMLElement;
      if(target.matches('input,textarea,select,[contenteditable=true]'))return;
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();if(e.shiftKey)redo();else undo();}
      if(e.key==='Escape'){setExportOpen(false);setAddOpen(false);setHelpOpen(false);setBridgeOpen(false);setSelection(null);}
    };
    window.addEventListener('keydown',listener);return()=>window.removeEventListener('keydown',listener);
  });
  async function importPdf(next:File,number=1) {
    setBusy('Opening PDF…');setError('');setNotice('');
    try {const imported=await readPdf(next,number,settings,password,setBusy);setFile(next);setPage(number);open(imported.project);
      setNotice(`${stats(imported.project).questions} questions reconstructed. Review block types and compare with the original before printing.`);
    } catch(e){setError(e instanceof Error?e.message:'Could not read this PDF.');} finally{setBusy('');}
  }
  async function openJson(next:File) {
    setBusy('Opening project…');setError('');
    try{if(next.size>15*1024*1024)throw new Error('Project JSON must be smaller than 15 MB.');const p=parseProject(JSON.parse(await next.text()));setFile(null);setPage(p.source.page);open(p);}
    catch(e){setError(e instanceof Error?e.message:'This project file could not be read.');}finally{setBusy('');}
  }
  async function demo() {setBusy('Loading the example…');setError('');try {const response=await fetch(new URL('demo.json',new URL(import.meta.env.BASE_URL,document.baseURI)));if(!response.ok)throw new Error('The example could not be loaded. Upload a PDF to begin.');open(parseProject(await response.json()));setFile(null);}catch(e){setError(String(e instanceof Error?e.message:e));}finally{setBusy('');}}
  function newBlank() {open({kind:'omr-layout-lab',version:1,title:'Untitled OMR layout',page:{width:210,height:297},source:{filename:'New layout',page:1,pages:1,textLayer:false,importedAt:new Date().toISOString()},blocks:[],texts:[],marks:[],rules:[],notes:[]});setMode('regenerated');}
  const selectedBlock=project?.blocks.find(b=>selection?.type==='block'&&b.id===selection.id);
  const selectedText=project?.texts.find(t=>selection?.type==='text'&&t.id===selection.id);
  const selectedMark=project?.marks.find(t=>selection?.type==='mark'&&t.id===selection.id);
  const selectedRule=project?.rules.find(t=>selection?.type==='rule'&&t.id===selection.id);
  const counts=project?stats(project):null,problems=project?[...(embedded?omrAnswerOptionIssues(project):[]),...issues(project)]:[];
  const answerBlocks=project?.blocks.filter(b=>b.kind==='mcq')??[];
  const currentOptions=answerBlocks.find(b=>b.enabled)?.options??answerBlocks[0]?.options;
  function patchBlock(patch:Partial<GridBlock>) {if(selectedBlock)change(p=>({...p,blocks:p.blocks.map(b=>b.id===selectedBlock.id?{...b,...patch}:b)}));}
  function patchText(patch:Partial<TextElement>) {
    if(selectedText)change(p=>({...p,texts:p.texts.map(t=>t.id===selectedText.id?{...t,...patch}:t)}));
  }
  function patchTypography(patch:Partial<Typography>) {
    change(p=>({...p,typography:{...p.typography,...patch}}));setMode('regenerated');
  }
  function removeSelection() {if(!selection)return;change(p=>({...p,blocks:selection.type==='block'?p.blocks.filter(b=>b.id!==selection.id):p.blocks,texts:selection.type==='text'?p.texts.filter(b=>b.id!==selection.id):p.texts,marks:selection.type==='mark'?p.marks.filter(b=>b.id!==selection.id):p.marks,rules:selection.type==='rule'?p.rules.filter(b=>b.id!==selection.id):p.rules}));setSelection(null);}
  function add(kind:'mcq'|'digit'|'text'|'line'|'frame'|'mark') {
    if(!project)return;setAddOpen(false);setMode('regenerated');
    const id=uid();
    if(kind==='mcq'||kind==='digit'){
      const first=Math.max(0,...project.blocks.filter(b=>b.kind==='mcq').map(b=>b.firstQuestion+b.rows-1))+1;
      const options=kind==='mcq' && currentOptions && isAnswerOptions(currentOptions)?currentOptions:'ABCD';
      const b:GridBlock={id,name:kind==='mcq'?`Questions ${first}–${first+9}`:'Roll number',kind,x:25,y:80,rows:10,cols:kind==='mcq'?options.length:8,pitchX:5,pitchY:5,bubbleWidth:3.5,bubbleHeight:3.5,rowOffsets:[],colOffsets:[],rowLabels:Array.from({length:10},(_,i)=>String(i)),options,firstQuestion:first,binding:kind==='digit'?'candidates.roll_number':'student_responses',evidence:'manual',enabled:true};
      change(p=>({...p,blocks:[...p.blocks,b]}));setSelection({type:'block',id});setTab('blocks');
    }else if(kind==='text') {change(p=>({...p,texts:[...p.texts,{id,text:'Your text here',x:25,y:25,size:4,width:0,bold:false}]}));setSelection({type:'text',id});setTab('text');}
    else if(kind==='mark'){change(p=>({...p,marks:[...p.marks,{id,x:6,y:6,width:3,height:3,kind:'fiducial'}]}));setSelection({type:'mark',id});setTab('lines');}
    else if(kind==='line'){change(p=>({...p,rules:[...p.rules,{id,x1:20,y1:60,x2:190,y2:60,stroke:.15}]}));setSelection({type:'rule',id});setTab('lines');}
    else {const w=project.page.width,h=project.page.height;change(p=>({...p,rules:[...p.rules,...[[10,10,w-10,10],[w-10,10,w-10,h-10],[w-10,h-10,10,h-10],[10,h-10,10,10]].map(([x1,y1,x2,y2])=>({id:uid(),x1,y1,x2,y2,stroke:.15}))]}));setTab('lines');}
  }
  function point(e:ReactPointerEvent):{x:number;y:number}|null {
    if(!paper.current)return null;const matrix=paper.current.getScreenCTM();if(!matrix)return null;
    return new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
  }
  function dragStart(e:ReactPointerEvent,selected:NonNullable<Selection>) {
    e.stopPropagation();setSelection(selected);if(!project||mode==='original')return;
    const p=point(e);if(!p)return;drag.current={selection:selected,x:p.x,y:p.y,base:project,moved:false};paper.current?.setPointerCapture(e.pointerId);
  }
  function dragMove(e:ReactPointerEvent) {
    const d=drag.current,p=point(e);if(!d||!p)return;const dx=p.x-d.x,dy=p.y-d.y;
    if(Math.abs(dx)+Math.abs(dy)<.15&&!d.moved)return;d.moved=true;
    const {base,selection:s}=d;
    setProject({...base,
      blocks:s.type==='block'?base.blocks.map(b=>b.id===s.id?{...b,x:round(b.x+dx),y:round(b.y+dy)}:b):base.blocks,
      texts:s.type==='text'?base.texts.map(t=>t.id===s.id?{...t,x:round(t.x+dx),y:round(t.y+dy)}:t):base.texts,
      marks:s.type==='mark'?base.marks.map(t=>t.id===s.id?{...t,x:round(Math.max(0,t.x+dx)),y:round(Math.max(0,t.y+dy))}:t):base.marks,
      rules:s.type==='rule'?base.rules.map(t=>t.id===s.id?{...t,x1:round(t.x1+dx),y1:round(t.y1+dy),x2:round(t.x2+dx),y2:round(t.y2+dy)}:t):base.rules});
  }
  function dragEnd() {if(drag.current?.moved){history.current=[...history.current.slice(-29),drag.current.base];future.current=[];setHistoryTick(n=>n+1);}drag.current=null;}
  async function exportAs(type:'json'|'pdf'|'svg'|'mapping'|'studio') {
    if(!project)return;setError('');setExportOpen(false);const name=filename(project.title);
    try {
      if(type==='json')download(JSON.stringify(project,null,2),'application/json',name+'.omr.json');
      if(type==='mapping')download(JSON.stringify(mappingDocument(project),null,2),'application/json',name+'.mapping.json');
      if(type==='svg')download(svgText(project),'image/svg+xml',name+'.svg');
      if(type==='pdf'){setBusy('Preparing your PDF…');const bytes=await exportPdf(project);download(bytes.slice().buffer as ArrayBuffer,'application/pdf',name+'.pdf');}
      if(type==='studio'){download(JSON.stringify(legacyStudioDocument(project),null,2),'application/json',name+'.studio-reflow.json');setBridgeOpen(false);}
    } catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy('');}
  }

  return <div className={'app-shell '+(embedded?'embedded':'')}>
    {project&&<style media="print">{`@page { size: ${project.page.width}mm ${project.page.height}mm; margin: 0; }`}</style>}
    <header className="app-header"><a className="brand" href="./" onClick={e=>e.preventDefault()}><span className="brand-symbol"><Icon name="grid" size={22}/></span><span>OMR <b>Layout Lab</b><small>PDF to editable layout</small></span></a>
      <div className="header-middle"><span className="privacy"><Icon name="lock" size={14}/> PDF analysis runs on your device</span></div>
      <button className="quiet" onClick={()=>setHelpOpen(true)}>How it works</button>
      {project && <>{embedded&&<button className="primary" disabled={!!busy||hostSaving} onClick={saveToOmr}><Icon name="check" size={17}/>{hostSaving?'Saving…':hostReadOnly?'Save a copy to OMR':'Save to OMR'}</button>}<button className="secondary open-project" disabled={!!busy} onClick={()=>jsonInput.current?.click()}>Open project</button><div className="menu-anchor"><button className="primary" disabled={!!busy} onClick={()=>setExportOpen(!exportOpen)}><Icon name="download" size={17}/> Export layout <span className="chevron"/></button>
        {exportOpen && <div className="menu export-menu"><strong>Keep editing</strong><button onClick={()=>void exportAs('json')}>Editable project JSON<small>Exact geometry, text and reference image</small></button><strong>Print & share</strong><button onClick={()=>void exportAs('pdf')}>Download regenerated PDF<small>Correct physical page size</small></button><button onClick={()=>void exportAs('svg')}>Editable vector SVG</button><button onClick={()=>{setExportOpen(false);setMode('regenerated');setTimeout(()=>window.print(),150);}}>Print / Save PDF</button><strong>Connect to your OMR app</strong><button onClick={()=>{setExportOpen(false);setBridgeOpen(true);}}>Existing Studio JSON<small>Reflows to the legacy square grid</small></button><button onClick={()=>void exportAs('mapping')}>Exact coordinate mapping JSON</button></div>}
      </div></>}
    </header>
    <input ref={input} hidden type="file" accept="application/pdf,.pdf" onChange={e=>{const f=e.target.files?.[0];if(f)void importPdf(f);e.target.value='';}}/>
    <input ref={jsonInput} hidden type="file" accept="application/json,.json" onChange={e=>{const f=e.target.files?.[0];if(f)void openJson(f);e.target.value='';}}/>
    {error && <div className="alert error" role="alert"><Icon name="info" size={18}/><span>{error}</span><button aria-label="Dismiss error" onClick={()=>setError('')}><Icon name="close" size={16}/></button></div>}
    {busy && <div className="progress-strip"><span role="status">{busy}</span><progress aria-label={busy} /></div>}
    {hostSaving && <div className="progress-strip">
      <span role="status">{hostProgress.processing ? 'Validating and saving layout…' : `Uploading layout…${hostProgress.percent === undefined ? '' : ` ${hostProgress.percent}%`}`}</span>
      <progress aria-label="Uploading and saving layout" max={100} value={hostProgress.processing ? undefined : hostProgress.percent} />
    </div>}
    {!project ? <main className="welcome">
      <div className="welcome-copy"><span className="eyebrow">FROM EXISTING SHEET TO EDITABLE DESIGN</span><h1>Your OMR PDF.<br/><span>A head start.</span></h1><p>Bring in a layout you already use. Recover its bubbles, grids and measurements, then make it your own.</p><div className="workflow"><span><b>01</b> Import PDF</span><i/><span><b>02</b> Review & edit</span><i/><span><b>03</b> {embedded?'Save to OMR':'Export'}</span></div>
        <div className="welcome-features"><div><Icon name="ruler"/><span>Real measurements<small>Bubble size, spacing and page dimensions</small></span></div><div><Icon name="grid"/><span>Editable blocks<small>Questions, roll numbers, text and markers</small></span></div><div><Icon name="lock"/><span>Works in your browser<small>{embedded?'Save layouts to your OMR library':'No account, API key or document upload server'}</small></span></div></div>
      </div>
      <div className="start-card"><div className={'drop-zone '+(drop?'dragging':'')} onDragOver={e=>{e.preventDefault();setDrop(true);}} onDragLeave={()=>setDrop(false)} onDrop={e=>{e.preventDefault();setDrop(false);const f=e.dataTransfer.files[0];if(f&&!busy)void importPdf(f);}}>
        <span className="upload-symbol"><Icon name="upload" size={34}/></span><h2>Start with your sheet</h2><p>Drop a blank OMR PDF here</p><button className="primary large" disabled={!!busy} onClick={()=>input.current?.click()}>Choose PDF</button><small>Digital or scanned PDF · up to 35 MB</small>
      </div><div className="start-secondary"><button onClick={()=>void demo()} disabled={!!busy}>Try the 180-question example</button><span>or</span><button onClick={()=>jsonInput.current?.click()} disabled={!!busy}>Open project JSON</button></div>
      {draft && <button className="resume" onClick={()=>{open(draft);setDraft(null);}}><Icon name="file"/><span>Resume your last layout<small>{draft.title}</small></span><b>Open</b></button>}
      <details className="import-settings"><summary>Import settings</summary><ImportSettings settings={settings} setSettings={setSettings} password={password} setPassword={setPassword}/></details>
      <button className="quiet blank-button" onClick={newBlank}>Start with a blank A4 page</button></div>
      <p className="welcome-footnote">Automatic reconstruction is a starting point. Always review the layout and test a printed sheet before using it for an exam.</p>
    </main> : <>
      <div className="document-bar"><div><span className="document-icon"><Icon name="file" size={18}/></span><input className="document-title" aria-label="Layout title" value={project.title} maxLength={250} onChange={e=>change(p=>({...p,title:e.target.value}))}/><span className="saved">{saveState}</span></div><div className="history" data-history={historyTick}><button title="Undo (Ctrl+Z)" aria-label="Undo" disabled={!history.current.length} onClick={undo}><Icon name="undo" size={17}/></button><button title="Redo" aria-label="Redo" disabled={!future.current.length} onClick={redo}><Icon name="redo" size={17}/></button><div className="separator"/><button className="secondary" disabled={!!busy} onClick={()=>input.current?.click()}><Icon name="upload" size={16}/> Change PDF</button></div></div>
      <main className="workspace">
        <aside className="left-panel"><div className="summary"><span className="eyebrow">LAYOUT RECONSTRUCTED</span><div className="summary-numbers"><div><strong data-testid="question-count">{counts!.questions}</strong><span>Questions</span></div><div><strong>{counts!.blocks}</strong><span>Blocks</span></div><div><strong>{counts!.bubbles}</strong><span>Bubbles</span></div></div><div className="page-measure"><span>{round(project.page.width,1)} × {round(project.page.height,1)} mm</span><span>{round(counts!.width,2)} × {round(counts!.height,2)} mm bubbles</span></div></div>
          <div className="object-tabs" role="tablist" aria-label="Object list"><button role="tab" aria-selected={tab==='blocks'} onClick={()=>setTab('blocks')}>Blocks</button><button role="tab" aria-selected={tab==='text'} onClick={()=>setTab('text')}>Text</button><button role="tab" aria-selected={tab==='lines'} onClick={()=>setTab('lines')}>Lines</button></div>
          <div className="object-list">
            {tab==='blocks' && project.blocks.map((b,i)=><button className={'block-row '+(selection?.id===b.id?'selected ':'')+(!b.enabled?'muted-block':'')} key={b.id} onClick={()=>{setSelection({type:'block',id:b.id});if(mode==='original')setMode('overlay');}}><span className={'block-number '+b.kind}>{b.kind==='mcq'?String(i+1).padStart(2,'0'):<Icon name="grid" size={16}/>}</span><span><b>{b.name}</b><small>{labels[b.kind]} · {b.rows} × {b.cols}</small>{b.evidence==='inferred'&&<em className="needs-review">Check type & labels</em>}</span></button>)}
            {tab==='text' && project.texts.map(t=><button className={'text-row '+(selection?.id===t.id?'selected':'')} key={t.id} onClick={()=>{setSelection({type:'text',id:t.id});setMode('regenerated');}}><span>T</span><b>{t.text}</b></button>)}
            {tab==='lines' && <>{project.marks.map((m,i)=><button className={'text-row '+(selection?.id===m.id?'selected':'')} key={m.id} onClick={()=>{setSelection({type:'mark',id:m.id});setMode('regenerated');}}><span>▪</span><b>{m.kind==='fiducial'?'Corner mark':'Timing mark'} {i+1}</b></button>)}{project.rules.map((r,i)=><button className={'text-row '+(selection?.id===r.id?'selected':'')} key={r.id} onClick={()=>{setSelection({type:'rule',id:r.id});setMode('regenerated');}}><span>／</span><b>Line {i+1}</b></button>)}</>}
            {tab==='blocks'&&!project.blocks.length&&<p className="panel-empty">No grids detected. Adjust the import settings or add your first block.</p>}
          </div>
          <div className="add-object menu-anchor"><button className="secondary full" onClick={()=>setAddOpen(!addOpen)}><Icon name="plus" size={17}/> Add element</button>{addOpen&&<div className="menu add-menu">{(['mcq','digit','text','line','frame','mark'] as const).map(k=><button key={k} onClick={()=>add(k)}>{({mcq:'Answer block',digit:'Digit grid',text:'Text label',line:'Line',frame:'Page frame',mark:'Alignment mark'})[k]}</button>)}</div>}</div>
          <div className="source-details"><span className="eyebrow">SOURCE PDF</span><b title={project.source.filename}>{project.source.filename}</b><span>Page {project.source.page} of {project.source.pages} · {project.source.textLayer?'PDF text available':'Geometry only'}</span>
            {file&&project.source.pages>1&&<label className="field"><span>Analyse page</span><select value={page} disabled={!!busy} onChange={e=>{const n=Number(e.target.value);setPage(n);void importPdf(file,n);}}>{Array.from({length:Math.min(500,project.source.pages)},(_,i)=><option key={i} value={i+1}>Page {i+1}</option>)}</select></label>}
            <details className="import-settings"><summary>Detection settings</summary><ImportSettings settings={settings} setSettings={setSettings} password={password} setPassword={setPassword}/><button className="secondary full" disabled={!file||!!busy} onClick={()=>file&&void importPdf(file,page)}>Analyse again</button>{!file&&<small>Choose the source PDF again to re-analyse.</small>}</details></div>
        </aside>
        <section className="canvas-panel"><div className="canvas-toolbar"><div className="view-switch" role="group" aria-label="Preview mode">{(['original','overlay','regenerated'] as Mode[]).map(m=><button key={m} aria-pressed={mode===m} disabled={m!=='regenerated'&&!project.background} onClick={()=>setMode(m)}>{m==='original'?'Original':m==='overlay'?'Overlay':'Regenerated'}</button>)}</div><div className="zoom-controls"><button aria-label="Zoom out" onClick={()=>setZoom(z=>Math.max(20,z-10))}>−</button><span>{zoom}%</span><button aria-label="Zoom in" onClick={()=>setZoom(z=>Math.min(220,z+10))}>+</button><button className="fit" onClick={()=>fit()}>Fit</button></div></div>
          {notice&&<div className="canvas-notice" role="status"><Icon name="check" size={15}/><span>{notice}</span><button aria-label="Dismiss notice" onClick={()=>setNotice('')}><Icon name="close" size={14}/></button></div>}
          <div className="paper-stage" ref={stage} onClick={()=>setSelection(null)}>
            <div className="paper-wrap" style={{width:zoom*6,minWidth:zoom*6}}><div className="paper-label">{round(project.page.width,1)} × {round(project.page.height,1)} mm <span>{mode==='original'?'SOURCE DOCUMENT':mode==='overlay'?'DETECTION OVERLAY':'EDITABLE RECONSTRUCTION'}</span></div>
              <svg ref={paper} className="paper" viewBox={`0 0 ${project.page.width} ${project.page.height}`} width="100%" xmlns="http://www.w3.org/2000/svg" aria-label="OMR layout canvas" onPointerMove={dragMove} onPointerUp={dragEnd} onPointerCancel={dragEnd} onClick={e=>e.stopPropagation()}>
                <rect width="100%" height="100%" fill="white"/>
                {mode!=='regenerated'&&project.background&&<image href={project.background} width={project.page.width} height={project.page.height} opacity={mode==='overlay'?.64:1}/>}
                {mode==='regenerated'&&<g fill="#111">{project.rules.map(r=><g key={r.id} onPointerDown={e=>dragStart(e,{type:'rule',id:r.id})} className="draggable"><line x1={r.x1} y1={r.y1} x2={r.x2} y2={r.y2} stroke={selection?.id===r.id?'#007a85':'#111'} strokeWidth={r.stroke}/><line className="selection-hit" x1={r.x1} y1={r.y1} x2={r.x2} y2={r.y2}/></g>)}{project.marks.map(m=><rect key={m.id} x={m.x} y={m.y} width={m.width} height={m.height} fill={selection?.id===m.id?'#007a85':'#111'} onPointerDown={e=>dragStart(e,{type:'mark',id:m.id})} className="draggable"/>)}{project.texts.map(t=><text key={t.id} x={t.x} y={t.y} fontFamily={FONT_FAMILIES[textFont(t,project.typography)]} fontSize={t.size} fontWeight={fontWeight(textStyle(t))} fontStyle={fontStyle(textStyle(t))} fill={selection?.id===t.id?'#007a85':'#111'} onPointerDown={e=>dragStart(e,{type:'text',id:t.id})} className="draggable">{t.text.split(/\r?\n/).map((line,row)=><tspan key={row} x={t.x} dy={row?t.size*1.2:0} textLength={t.width>0?t.width:undefined} lengthAdjust="spacingAndGlyphs">{line}</tspan>)}</text>)}</g>}
                {mode!=='original'&&project.blocks.filter(b=>b.enabled).map(b=>{
                  const selected=selection?.id===b.id,box=blockBounds(b),{labels,rows}=gridTypography(b,project.typography);
                  const color=mode==='regenerated'?'#111':b.evidence==='inferred'?'#be6a12':'#07817c';
                  const targets=blockTargets(b);
                  return <g key={b.id} className="grid-object draggable" role="button" tabIndex={0} aria-label={`Edit ${b.name}`} onKeyDown={e=>{if(e.key==='Enter')setSelection({type:'block',id:b.id});}} onPointerDown={e=>dragStart(e,{type:'block',id:b.id})}>
                    <rect className="block-outline" x={box.x-1} y={box.y-1} width={box.width+2} height={box.height+2} fill={selected?'#008c8312':'transparent'} stroke={selected?'#07817c':mode==='overlay'?color:'transparent'} strokeWidth={selected?.35:.16} strokeDasharray={selected?'':'1 1'}/>
                    {mode==='regenerated'&&<g fill="#111">
                      {(b.kind==='mcq'||b.kind==='choice')&&Array.from({length:b.cols},(_,c)=><text key={`h${c}`} x={b.x+colOffset(b,c)} y={b.y-b.bubbleHeight/2-1.8} textAnchor="middle" fontFamily={FONT_FAMILIES[labels.font]} fontSize={labels.size} fontWeight={fontWeight(labels.style)} fontStyle={fontStyle(labels.style)}>{b.options[c]||c+1}</text>)}
                      {Array.from({length:b.rows},(_,r)=><text key={`r${r}`} x={gridRowLabelX(b,project.typography)} y={b.y+rowOffset(b,r)+rows.size*.35} textAnchor="end" fontFamily={FONT_FAMILIES[rows.font]} fontSize={rows.size} fontWeight={fontWeight(rows.style)} fontStyle={fontStyle(rows.style)}>{gridRowLabel(b,r,project.typography)}</text>)}
                    </g>}
                    {targets.map((t,i)=><ellipse key={i} cx={t.x} cy={t.y} rx={Math.max(.1,(t.width-.15)/2)} ry={Math.max(.1,(t.height-.15)/2)} fill="none" stroke={color} strokeWidth={mode==='regenerated'?.15:.22}/>) }
                    {mode==='regenerated' && targets.map(t=>{
                      const size=optionWatermarkSize(t);
                      return size>=.5 && <text key={`wm-${t.row}-${t.col}`} x={t.x} y={t.y+size*.36}
                        textAnchor="middle" fontFamily={FONT_FAMILIES.sans} fontSize={size} fill={OPTION_WATERMARK_FILL}
                        aria-hidden="true" pointerEvents="none">{t.value}</text>;
                    })}
                  </g>;
                })}
              </svg><div className="paper-caption">{mode==='overlay'?'Teal: detected grids · Amber: review inferred labels':mode==='regenerated'?'Select an element to edit it. Drag to move.':'Reference only. Switch to Overlay or Regenerated to edit.'}</div>
            </div>
          </div><div className={'canvas-footer '+(problems.length?'has-issues':'')}><span><Icon name={problems.length?'info':'check'} size={15}/>{problems.length?`${problems.length} layout check${problems.length===1?'':'s'} need attention`:'Geometry checks passed'}</span><button onClick={()=>{setSelection(null);setHelpOpen(true);}}>Review guide</button></div>
        </section>
        <aside className="inspector"><div className="inspector-heading"><span className="eyebrow">INSPECTOR</span><h2>{selectedBlock?labels[selectedBlock.kind]:selectedText?'Text label':selectedMark?'Alignment mark':selectedRule?'Line':'Page & review'}</h2>{selection&&<button className="icon-button" aria-label="Clear selection" onClick={()=>setSelection(null)}><Icon name="close" size={16}/></button>}</div>
          <div className="inspector-content">
          {selectedBlock?<>
            <label className="field"><span>Block name</span><input value={selectedBlock.name} maxLength={120} onChange={e=>patchBlock({name:e.target.value})}/></label>
            <label className="field"><span>Block type</span><select value={selectedBlock.kind} onChange={e=>{const kind=e.target.value as GridBlock['kind'];let b:GridBlock={...selectedBlock,kind,evidence:'manual'};if(kind==='digit'||kind==='date')b=resizeBlock(b,10,b.cols);if(kind==='name')b=resizeBlock(b,26,b.cols);patchBlock(b);}}>{Object.entries(labels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
            <div className="field-pair"><NumberField label="Rows" value={selectedBlock.rows} min={1} max={300} step={1} unit="" onChange={n=>patchBlock(resizeBlock(selectedBlock,Math.round(n),selectedBlock.cols))}/><NumberField label="Columns" value={selectedBlock.cols} min={1} max={40} step={1} unit="" onChange={n=>patchBlock(resizeBlock(selectedBlock,selectedBlock.rows,Math.round(n)))}/></div>
            {(selectedBlock.kind==='mcq'||selectedBlock.kind==='choice')&&<AnswerOptionField key={selectedBlock.id} value={selectedBlock.options} onChange={s=>{patchBlock(setBlockOptions(selectedBlock,s));setMode('regenerated');}}/>}
            {selectedBlock.kind==='mcq'?<NumberField label="First question" value={selectedBlock.firstQuestion} min={1} max={10000} step={1} unit="" onChange={n=>patchBlock({firstQuestion:Math.round(n)})}/>:<label className="field"><span>Row labels, from top to bottom</span><input key={selectedBlock.id+selectedBlock.rowLabels.join(',')} defaultValue={selectedBlock.rowLabels.join(', ')} onBlur={e=>{const v=e.target.value.split(',').map(t=>t.trim());if(v.length===selectedBlock.rows)patchBlock({rowLabels:v});else setError(`Enter exactly ${selectedBlock.rows} comma-separated row labels.`);}}/><small>Preserve the printed order, e.g. 1, 2, …, 9, 0.</small></label>}
            <div className="inspector-section"><h3>Bubble geometry</h3><div className="field-pair"><NumberField label="Bubble width" value={selectedBlock.bubbleWidth} min={.5} max={20} onChange={n=>patchBlock(setBubbleSize(selectedBlock,n,selectedBlock.bubbleHeight,keepBubbleGap))}/><NumberField label="Bubble height" value={selectedBlock.bubbleHeight} min={.5} max={20} onChange={n=>patchBlock(setBubbleSize(selectedBlock,selectedBlock.bubbleWidth,n,keepBubbleGap))}/></div><button className="text-button" onClick={()=>patchBlock(setBubbleSize(selectedBlock,Math.min(selectedBlock.bubbleWidth,selectedBlock.bubbleHeight),Math.min(selectedBlock.bubbleWidth,selectedBlock.bubbleHeight),keepBubbleGap))}>Make bubbles round</button>
              <label className="checkbox"><input type="checkbox" checked={keepBubbleGap} onChange={e=>setKeepBubbleGap(e.target.checked)}/> Keep gaps when changing bubble size</label>
              <div className="field-pair"><NumberField label="Column width" value={blockPitch(selectedBlock,'x')} min={.5} max={40} onChange={n=>patchBlock(setBlockPitch(selectedBlock,'x',n))}/><NumberField label="Row height" value={blockPitch(selectedBlock,'y')} min={.5} max={40} onChange={n=>patchBlock(setBlockPitch(selectedBlock,'y',n))}/></div>
              <div className="field-pair"><NumberField label="Target horizontal gap" value={blockGap(selectedBlock,'x')} min={.1} max={30} onChange={n=>patchBlock(setBlockGap(selectedBlock,'x',n))}/><NumberField label="Target vertical gap" value={blockGap(selectedBlock,'y')} min={.1} max={30} onChange={n=>patchBlock(setBlockGap(selectedBlock,'y',n))}/></div>
              <p className="field-help">Column width and row height set centre-to-centre spacing. Gaps are measured edge to edge: {blockGap(selectedBlock,'x')} mm across, {blockGap(selectedBlock,'y')} mm down. Changing a target gap moves the bubbles immediately; larger section gaps stay intact.</p>
              {selectedBlock.rowOffsets.some((o,i)=>i>0&&Math.abs(o-selectedBlock.rowOffsets[i-1]-selectedBlock.pitchY)>.5)&&<div className="soft-note">Original section gaps are preserved.<button className="text-button" onClick={()=>patchBlock({rowOffsets:Array.from({length:selectedBlock.rows},(_,i)=>round(i*selectedBlock.pitchY))})}>Use uniform row spacing</button></div>}
            </div><div className="inspector-section"><h3>Position</h3><div className="field-pair"><NumberField label="Left centre" value={selectedBlock.x} onChange={n=>patchBlock({x:n})}/><NumberField label="Top centre" value={selectedBlock.y} onChange={n=>patchBlock({y:n})}/></div><label className="field"><span>Data binding</span><input value={selectedBlock.binding} maxLength={120} onChange={e=>patchBlock({binding:e.target.value})}/></label><label className="checkbox"><input type="checkbox" checked={selectedBlock.enabled} onChange={e=>patchBlock({enabled:e.target.checked})}/> Include in exports</label></div>
            <div className="evidence-note"><Icon name={selectedBlock.evidence==='inferred'?'info':'check'} size={16}/>{selectedBlock.evidence==='labelled'?'Type and numbering supported by PDF labels.':selectedBlock.evidence==='inferred'?'Type and labels are inferred. Please verify.':'Manually configured block.'}</div>
          </>:selectedText?<>
            <label className="field"><span>Text</span><textarea rows={5} value={selectedText.text} onChange={e=>patchText({text:e.target.value})}/></label>
            <div className="field-pair">{(['x','y'] as const).map(k=><NumberField key={k} label={k==='x'?'Text left':'Text baseline'} value={selectedText[k]} onChange={n=>patchText({[k]:n})}/>)}</div>
            <FontField label="Text font" value={selectedText.font} defaultLabel="Use layout label font" onChange={font=>patchText({font})}/>
            <NumberField label="Font size" value={selectedText.size} min={.5} max={100} onChange={size=>patchText({size})}/>
            <NumberField label="Text width" value={selectedText.width} min={0} max={500} onChange={width=>patchText({width})}/>
            <StyleField label="Text style" value={textStyle(selectedText)} onChange={style=>{if(style)patchText({style,bold:isBoldStyle(style)});}}/>
            <p className="field-help">Text fits the measured width. Set Text width to 0 for natural spacing. Uncommon source fonts and artwork may need manual adjustment.</p>
          </>:selectedMark?<><div className="field-pair">{(['x','y','width','height'] as const).map(k=><NumberField key={k} label={`Mark ${k}`} value={selectedMark[k]} min={k==='width'||k==='height'?.1:0} onChange={n=>change(p=>({...p,marks:p.marks.map(t=>t.id===selectedMark.id?{...t,[k]:n}:t)}))}/>)}</div><p className="field-help">Keep alignment marks clear of all bubbles. Re-test sheet alignment after moving them.</p></>:selectedRule?<><div className="field-pair">{(['x1','y1','x2','y2'] as const).map(k=><NumberField key={k} label={`Line ${k}`} value={selectedRule[k]} onChange={n=>change(p=>({...p,rules:p.rules.map(t=>t.id===selectedRule.id?{...t,[k]:n}:t)}))}/>)}</div><NumberField label="Line thickness" value={selectedRule.stroke} min={.05} max={5} step={.05} onChange={n=>change(p=>({...p,rules:p.rules.map(t=>t.id===selectedRule.id?{...t,stroke:n}:t)}))}/></>:<>
            <p className="inspector-intro">Choose a block on the sheet or in the list to change its size, spacing, numbering and position.</p><div className="field-pair"><NumberField label="Page width" value={project.page.width} min={40} max={1000} onChange={n=>change(p=>({...p,page:{...p.page,width:n}}))}/><NumberField label="Page height" value={project.page.height} min={40} max={1000} onChange={n=>change(p=>({...p,page:{...p.page,height:n}}))}/></div><p className="field-help">Changing the page size keeps all element measurements in millimetres. Check the edges afterwards.</p>
          </>}
          {selection&&<div className="object-actions">{selectedBlock&&<button className="secondary" onClick={()=>{const b={...selectedBlock,id:uid(),name:selectedBlock.name+' copy',x:selectedBlock.x+8,y:selectedBlock.y+8};change(p=>({...p,blocks:[...p.blocks,b]}));setSelection({type:'block',id:b.id});}}>Duplicate</button>}<button className="danger" onClick={removeSelection}><Icon name="trash" size={16}/> Remove</button></div>}
          {!selection&&<>
            {answerBlocks.length>0&&<div className="inspector-section"><h3>Answer options</h3>
              <label className="field"><span>Preset for all answer blocks</span><select
                value={ANSWER_OPTION_PRESETS.find(s=>answerBlocks.every(b=>b.options===s&&b.cols===s.length))??''}
                onChange={e=>{const options=e.target.value;if(options){change(p=>({...p,blocks:p.blocks.map(b=>b.kind==='mcq'?setBlockOptions(b,options):b)}));setMode('regenerated');}}}>
                <option value="" disabled>Custom or mixed</option>{ANSWER_OPTION_PRESETS.map(s=><option key={s}>{s}</option>)}
              </select></label>
              <p className="field-help">Select an answer block to enter custom labels or reorder its options.</p>
            </div>}
            <div className="inspector-section"><h3>Typography</h3>
              <FontField label="Question number font" value={project.typography?.questionFont} onChange={questionFont=>patchTypography({questionFont})}/>
              <StyleField label="Question number style" value={project.typography?.questionStyle} defaultLabel="Default (regular)" onChange={questionStyle=>patchTypography({questionStyle})}/>
              <NumberField label="Question number size" value={project.typography?.questionSizeMm} min={GRID_FONT_SIZE_MIN} max={GRID_FONT_SIZE_MAX} onChange={questionSizeMm=>patchTypography({questionSizeMm})} onClear={()=>patchTypography({questionSizeMm:undefined})}/>
              <NumberField label="Question number offset" value={project.typography?.questionNumberOffsetMm??0} min={QUESTION_NUMBER_OFFSET_MIN} max={QUESTION_NUMBER_OFFSET_MAX} onChange={questionNumberOffsetMm=>patchTypography({questionNumberOffsetMm})}/>
              <p className="field-help">Positive moves question numbers left; negative moves them toward the first bubble, keeping a small gap. Bubble positions stay fixed.</p>
              <label className="field"><span>Question number digits</span>
                <select value={project.typography?.questionNumberDigits??''} onChange={e=>patchTypography({questionNumberDigits:e.target.value==='3'?3:e.target.value==='2'?2:undefined})}>
                  <option value="">No padding (1)</option><option value="2">2 digits (01)</option><option value="3">3 digits (001)</option>
                </select>
              </label>
              <FontField label="Label font" value={project.typography?.labelFont} onChange={labelFont=>patchTypography({labelFont})}/>
              <StyleField label="Grid label style" value={project.typography?.labelStyle} defaultLabel="Default (bold headings, regular rows)" onChange={labelStyle=>patchTypography({labelStyle})}/>
              <NumberField label="Grid label size" value={project.typography?.labelSizeMm} min={GRID_FONT_SIZE_MIN} max={GRID_FONT_SIZE_MAX} onChange={labelSizeMm=>patchTypography({labelSizeMm})} onClear={()=>patchTypography({labelSizeMm:undefined})}/>
              <p className="field-help">Leave sizes blank for automatic sizing. Grid labels include answer options and digit labels. Print / Save PDF uses the preview fonts; Download regenerated PDF uses standard PDF substitutes.</p>
            </div>
            <div className="inspector-section"><h3>Review before export</h3><ul className="review-list"><li>Compare Overlay with the original.</li><li>Confirm block types and question ranges.</li><li>Check roll digit order and data bindings.</li><li>Print at 100% and test a filled sheet.</li></ul></div>
          </>}
          {problems.length>0&&<div className="checks warning"><h3>Layout checks</h3><ul>{problems.map(m=><li key={m}>{m}</li>)}</ul></div>}
          {project.notes.length>0&&<details className="analysis-notes"><summary>Analysis notes ({project.notes.length})</summary><ul>{project.notes.map((n,i)=><li key={i}>{n}</li>)}</ul></details>}
          <div className="inspector-footnote">Measurements come from the PDF’s physical page size and rendered outlines. A calibrated print test is still essential.</div>
          </div>
        </aside>
      </main>
    </>}
    {bridgeOpen&&<div className="modal-backdrop" onClick={()=>setBridgeOpen(false)}><section className="modal" role="dialog" aria-modal="true" aria-labelledby="bridge-title" onClick={e=>e.stopPropagation()}><button className="modal-close icon-button" aria-label="Close Studio export" onClick={()=>setBridgeOpen(false)}><Icon name="close"/></button><span className="eyebrow">EXISTING LAYOUT EDITOR</span><h2 id="bridge-title">Export for the original Studio</h2><p>Your existing Studio uses one square grid for the entire page. This export <b>reflows</b> the detected questions and digit grids onto that grid.</p><p>Oval shapes, original positions and section gaps stay exact in the <b>Editable project JSON</b> and <b>coordinate mapping JSON</b>. They are not preserved in the Studio reflow.</p><ol><li>Download this Studio JSON.</li><li>In your OMR app, open Layouts and import the JSON.</li><li>Review the new layout and print a fresh sheet. Do not use old printed sheets with a reflowed layout.</li></ol><div className="modal-actions"><button className="secondary" onClick={()=>setBridgeOpen(false)}>Keep editing</button><button className="primary" onClick={()=>void exportAs('studio')}>Download Studio reflow</button></div></section></div>}
    {helpOpen&&<div className="modal-backdrop" onClick={()=>setHelpOpen(false)}><section className="modal help-modal" role="dialog" aria-modal="true" aria-labelledby="help-title" onClick={e=>e.stopPropagation()}><button className="modal-close icon-button" aria-label="Close guide" onClick={()=>setHelpOpen(false)}><Icon name="close"/></button><span className="eyebrow">A SHORT GUIDE</span><h2 id="help-title">From PDF to a reusable layout</h2><ol><li><b>Import a blank PDF.</b> Choose one page. The app measures repeated bubble outlines and looks for row and column patterns.</li><li><b>Check the reconstruction.</b> Use Original and Overlay. Select any block to change its type, dimensions, pitch or numbering. Amber blocks need label review.</li><li><b>Finish the design.</b> Use Regenerated to edit text, lines and markers. Drag elements or enter precise millimetre values. Undo is available.</li><li><b>Save your master.</b> Download Editable project JSON. Open it here whenever you need to edit again. Browser autosave is a convenience, not a backup.</li><li><b>Export and test.</b> Download PDF or SVG. Print at 100% / Actual size. Evaluate a small filled sample before a real exam.</li></ol><div className="soft-note"><b>What needs a human check?</b><p>Scanned PDFs may have no readable text layer. The app still finds repeated grids, but you must confirm labels, question numbers and digit order. Decorative artwork and unusual fonts are not reproduced exactly. Low-resolution, broken or filled outlines can be missed.</p></div><p className="field-help">{embedded?'PDF analysis runs in your browser. Save to OMR stores the editable project and reference image on your OMR server.':'All PDF processing and draft storage happen in your browser. This standalone app does not send documents to an analysis service or share projects across devices.'}</p><a className="text-button" href="./INSTALLATION.html" target="_blank" rel="noreferrer">Hosting & installation guide</a></section></div>}
  </div>;
}

function ImportSettings({settings,setSettings,password,setPassword}:{settings:DetectionSettings;setSettings:(s:DetectionSettings)=>void;password:string;setPassword:(s:string)=>void}) {
  return <div className="settings-fields"><NumberField label="Ink threshold" value={settings.threshold} min={80} max={245} step={5} unit="0–255" onChange={n=>setSettings({...settings,threshold:n})}/><div className="field-pair"><NumberField label="Smallest bubble" value={settings.minDiameter} min={1} max={6} onChange={n=>setSettings({...settings,minDiameter:n})}/><NumberField label="Largest bubble" value={settings.maxDiameter} min={2} max={15} onChange={n=>setSettings({...settings,maxDiameter:n})}/></div><label className="field"><span>PDF password, if needed</span><input type="password" autoComplete="off" value={password} onChange={e=>setPassword(e.target.value)}/></label><small>Increase the ink threshold for faint outlines. Re-analyse to apply changes.</small></div>;
}
