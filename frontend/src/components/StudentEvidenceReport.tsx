import {useCallback,useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {api} from '../api';
import type {LearningTopic,ProfileAnalytics} from '../profile';
import PerformanceTrendChart from './PerformanceTrendChart';
import {TaskProgress} from './TaskProgress';
import './studentEvidenceReport.css';

type Category='strengths'|'practice'|'opportunities'|'watchouts';
type Item={id:string;category:Category;text:string;evidence:string;confidence:string;node_id:number|null};
type Edited={text:string;include:boolean};
type Timeline={id:string;name:string;exam_date:string;score:number;max_score:number;percentage:number;source:string;syllabus:string;exam_type:string};
export type Report={identity:{name:string;roll_no:string;class_name:string;section:string;session:string};coverage:{valid_answers:number;accepted_tests:number;mapped_percentage:number|null;confidence:string;excluded_grace:number;historical_tests:number};story:string[];items:Item[];timeline:Timeline[];
  historical_trends:{group:string;exam_type:string;max_score:number;syllabus:string;tests:number;change_points:number|null;history:(Omit<Timeline,'id'>&{id:number})[]}[];
  review:{current:boolean;items:Record<string,Edited>;teacher_summary:string;reviewed_by:string;reviewed_at:string}|null;
  since_review:{new_tests:number;changed_tests:number;completed_tasks:number}|null;fingerprint:string;next_actions:{node_id:number;path:string;reasons:string[]}[];explanation:string};
const labels:Record<Category,string>={strengths:'Strengths',practice:'Practice needs',opportunities:'Opportunities',watchouts:'Watch-outs'};
const pct=(v:number|null)=>v==null?'Not available':`${v.toFixed(1)}%`;

export default function StudentEvidenceReport({studentId,query,editable,topics,onConcept,onPlan,trend,initialReport,onChanged}:{studentId:number;query:string;editable:boolean;topics:LearningTopic[];trend:ProfileAnalytics['trends'][number]|undefined;initialReport?:Report;onChanged?:()=>Promise<void>;onConcept:(t:LearningTopic)=>void;onPlan:(t:LearningTopic)=>void}){
  const [data,setData]=useState<Report|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false);
  const [edits,setEdits]=useState<Record<string,Edited>>({}),[summary,setSummary]=useState('');
  const url=`/api/students/${studentId}/performance/report?${query}`;
  const accept=useCallback((result:Report)=>{setData(result);setEdits(Object.fromEntries(result.items.map(i=>[i.id,result.review?.current&&result.review.items[i.id]?result.review.items[i.id]:{text:i.text,include:true}])));setSummary(result.review?.teacher_summary||'');setDirty(false);},[]);
  useEffect(()=>{if(initialReport){accept(initialReport);return;}let cancelled=false;setData(null);setError('');api.get<Report>(url).then(r=>{if(!cancelled)accept(r);}).catch(e=>{if(!cancelled)setError(e.message);});return()=>{cancelled=true;};},[url,accept,initialReport]);
  useEffect(()=>{document.documentElement.classList.add('evidence-report-active');return()=>document.documentElement.classList.remove('evidence-report-active');},[]);
  if(!data)return error?<p role="alert" className="error">{error}</p>:<TaskProgress label="Building evidence-backed report…"/>;
  const latest=data.timeline[0],confidence=data.coverage;
  const mapTopics=topics.filter(t=>t.level==='chapter'&&!t.effective_archived).slice(0,12);
  const chart=data.historical_trends[0];
  function edit(id:string,value:Edited){setEdits(current=>({...current,[id]:value}));setDirty(true);}
  return <article className="evidence-report">
    <div className="card evidence-intro"><div className="row-actions"><div><h2>{data.identity.name} · Learning report</h2><p>Roll {data.identity.roll_no} · Class {data.identity.class_name}{data.identity.section?` / ${data.identity.section}`:''} · {data.identity.session}</p></div><button className="secondary no-print" disabled={dirty} onClick={()=>window.print()}>Print parent summary</button></div>
      <div className="performance-stats"><div><small>Latest recorded test</small><strong>{latest?`${latest.score}/${latest.max_score}`:'No marks yet'}</strong>{latest&&<small>{latest.name} · {latest.source}</small>}</div><div><small>Answer evidence</small><strong>{confidence.confidence}</strong><small>{confidence.valid_answers} valid responses · {confidence.accepted_tests} accepted OMR tests</small></div><div><small>Question mapping coverage</small><strong>{pct(confidence.mapped_percentage)}</strong><small>{confidence.excluded_grace} grace/cancelled questions excluded</small></div><div><small>Previous tests imported</small><strong>{confidence.historical_tests}</strong><small>Totals only; excluded from question-level accuracy</small></div></div>
      {data.story.map(s=><p key={s}>{s}</p>)}
      <p className="report-review-status">{dirty?'Unsaved teacher edits — save before printing.':data.review?.current?`Reviewed by ${data.review.reviewed_by} · ${new Date(data.review.reviewed_at).toLocaleString()}`:data.review?'Evidence has changed since the last review. Recheck the generated observations.':'Generated observations — awaiting teacher review.'}</p>
      {data.since_review&&<p>Since your last reviewed report: <strong>{data.since_review.new_tests} new tests</strong> · {data.since_review.changed_tests} changed results · <strong>{data.since_review.completed_tasks} newly completed revision tasks</strong>. Completion does not prove that revision caused a score change.</p>}
    </div>
    {error&&<p className="error no-print" role="alert">{error}</p>}
    {trend&&<div className="card report-trend"><PerformanceTrendChart history={trend.history}/><p className="muted">Comparable OMR group: {trend.exam_type} · {trend.total_questions} questions. Marking rules and syllabus version match; difficulty is not equated.</p></div>}
    <div className="report-swot">{(Object.keys(labels) as Category[]).map(category=><section className={`card swot-${category}`} key={category}><h3>{labels[category]}</h3>{data.items.filter(i=>i.category===category).map(item=>{
      const value=edits[item.id]||{text:item.text,include:true};const topic=topics.find(t=>t.id===item.node_id);
      return <div className={'report-observation'+(!value.include?' report-excluded':'')} key={item.id}>
        {editable&&<label className="inline-check no-print"><input type="checkbox" checked={value.include} onChange={e=>edit(item.id,{...value,include:e.target.checked})}/>Include in report</label>}
        <p className="report-statement">{value.text}</p><p className="report-evidence"><strong>{item.confidence}</strong> · {item.evidence}</p>
        {editable&&<details className="no-print"><summary>Edit observation</summary><textarea aria-label={`Teacher observation: ${item.id}`} maxLength={1500} value={value.text} onChange={e=>edit(item.id,{...value,text:e.target.value})}/></details>}
        {topic&&<button className="secondary no-print" onClick={()=>onConcept(topic)}>View supporting questions</button>}
      </div>;
    })}{!data.items.some(i=>i.category===category)&&<p className="muted">Not enough evidence for an observation. This does not imply a weakness.</p>}</section>)}</div>
    <div className="card"><h3>Teacher / parent note</h3>{editable?<textarea className="no-print" aria-label="Teacher summary" maxLength={4000} value={summary} placeholder="Recognise progress and agree on the next three steps." onChange={e=>{setSummary(e.target.value);setDirty(true);}}/>:null}<p className={editable?'report-print-note':'report-parent-note'}>{summary||'Teacher review has not yet been recorded.'}</p>
      {editable&&<div className="row-actions no-print"><button disabled={busy||Object.values(edits).some(v=>!v.text.trim())} onClick={async()=>{
        setBusy(true);setError('');try{await api.put(`/api/students/${studentId}/performance/report-review?${query}`,{fingerprint:data.fingerprint,items:edits,teacher_summary:summary});accept(await api.get<Report>(url));await onChanged?.();}
        catch(e){setError(e instanceof Error?e.message:'Could not save review');}finally{setBusy(false);}
      }}>Save teacher review & baseline</button><button className="secondary" disabled={busy} onClick={async()=>{try{accept(await api.get<Report>(url));setError('');}catch(e){setError(e instanceof Error?e.message:'Could not reload');}}}>Reload / discard edits</button></div>}
    </div>
    <div className="card"><h3>Syllabus evidence at a glance</h3><div className="report-heatmap">{mapTopics.map(t=><button key={t.id} className={`heat-${t.learning_status==='High direct accuracy'?'strong':t.learning_status==='Practice suggested'?'practice':'neutral'}`} onClick={()=>onConcept(t)}><strong>{t.name}</strong><span>{t.learning_status}</span><small>{t.direct.total} direct questions · {t.direct_tests} tests · {pct(t.valid_accuracy)}</small></button>)}</div>{!mapTopics.length&&<p>Map exam questions to a syllabus to show learning evidence. Imported syllabus notes alone do not identify strengths or weaknesses.</p>}</div>
    <div className="card"><h3>Next three actions</h3>{data.next_actions.length?data.next_actions.map(p=><div className="report-observation" key={p.node_id}><strong>{p.path}</strong><p>{p.reasons.join('; ')}</p>{editable&&<button className="secondary no-print" onClick={()=>{const t=topics.find(t=>t.id===p.node_id);if(t)onPlan(t);}}>Plan practice and retest</button>}</div>):<p>Review mapping and collect more direct evidence, then agree on practice and a retest date in Revision plan. No unsupported weakness is assigned.</p>}</div>
    <div className="card syllabus-table"><h3>Recorded test history</h3><p className="muted">This timeline identifies each source. Mixed test types are not treated as one comparable trend.</p><table><thead><tr><th>Test / date</th><th>Source</th><th>Marks / percentage</th><th>Syllabus supplied</th></tr></thead><tbody>{data.timeline.slice(0,12).map(t=><tr key={t.id}><td>{t.source==='OMR'?<Link to={`/exams/${t.id.slice(4)}/results`}>{t.name}</Link>:t.name}<small>{t.exam_date} · {t.exam_type}</small></td><td>{t.source}</td><td>{t.score}/{t.max_score} · {pct(t.percentage)}</td><td>{t.syllabus||(t.source==='OMR'?'See OMR question mapping':'Not supplied')}</td></tr>)}</tbody></table>{!data.timeline.length&&<p>No accepted or imported results yet.</p>}</div>
    {chart&&<div className="card no-print"><h3>Historical marks trend · {chart.group}</h3><p>{chart.tests} tests · {chart.exam_type} · maximum {chart.max_score}. {chart.change_points==null?'Six tests in the same supplied group are needed for a three-versus-three change.':`Recent three versus previous three: ${chart.change_points>0?'+':''}${chart.change_points.toFixed(2)} percentage points.`}</p><div className="historical-score-bars">{[...chart.history].reverse().map((t,i)=><div key={i}><small>{t.exam_date} · {t.name}</small><progress value={Math.max(0,t.percentage)} max={100} aria-label={`${t.name}: ${t.percentage}%`}/><strong>{pct(t.percentage)}</strong></div>)}</div><p className="muted">Grouping is supplied by the importer. Difficulty is not equated, and topic accuracy is unavailable.</p></div>}
    <section className="report-parent-onepage">
      <header><h1>Student learning summary</h1><h2>{data.identity.name} · Roll {data.identity.roll_no}</h2><p>Class {data.identity.class_name} / {data.identity.section} · {data.identity.session}</p></header>
      <p><strong>Latest recorded:</strong> {latest?`${latest.name}: ${latest.score}/${latest.max_score} (${latest.source})`:'No marks recorded'} · <strong>Evidence:</strong> {confidence.accepted_tests} OMR tests, {confidence.historical_tests} imported tests · <strong>Mapping:</strong> {pct(confidence.mapped_percentage)}</p>
      <p>{data.story[0]}</p>
      <div className="parent-swot">{(Object.keys(labels) as Category[]).map(category=>{const item=data.items.find(i=>i.category===category&&edits[i.id]?.include!==false);return <section key={category}><h3>{labels[category]}</h3><p>{item?(edits[item.id]?.text||item.text).slice(0,220):'More evidence needed; no weakness inferred.'}{item&&(edits[item.id]?.text||item.text).length>220?'… (details in app)':''}</p>{item&&<small>{item.confidence} · {item.evidence.slice(0,190)}{item.evidence.length>190?'…':''}</small>}</section>;})}</div>
      <h3>Teacher note</h3><p>{summary?summary.slice(0,400):'Awaiting teacher review.'}{summary.length>400?'… Full note is available in the app.':''}</p>
      <h3>Next steps</h3>{data.next_actions.length?<ol>{data.next_actions.map(p=><li key={p.node_id}>{p.path.slice(0,160)} — agree on practice and a retest date.</li>)}</ol>:<p>Complete question mapping, review the available answers, then agree on practice and a retest date.</p>}
      <h3>Recent recorded tests</h3><table><thead><tr><th>Test / date</th><th>Marks</th><th>Source</th></tr></thead><tbody>{data.timeline.slice(0,6).map(t=><tr key={t.id}><td>{t.name.slice(0,65)} · {t.exam_date}</td><td>{t.score}/{t.max_score} · {pct(t.percentage)}</td><td>{t.source}</td></tr>)}</tbody></table>
      {data.since_review&&<p>Since last review: {data.since_review.new_tests} new tests · {data.since_review.changed_tests} changed results · {data.since_review.completed_tasks} newly completed revision tasks.</p>}
      <footer><p>{!dirty&&data.review?.current?`Reviewed by ${data.review.reviewed_by} · ${new Date(data.review.reviewed_at).toLocaleDateString()}`:'Generated summary — teacher review pending or evidence changed.'}</p><small>Snapshot for the selected filters. Full evidence and notes are available in the app. Imported totals do not establish question accuracy or topic mastery. Grace questions are excluded from learning evidence. Comparisons are not national percentiles or score predictions.</small></footer>
    </section>
    <p className="muted report-method">{data.explanation}</p>
  </article>;
}
