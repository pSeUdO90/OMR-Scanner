import {percentage} from '../performance';

export default function PerformanceTrendChart({history}:{history:{exam_id:number;exam_name:string;exam_date:string;percentage:number}[]}){
  if(!history.length)return <p>No accepted results in this group yet.</p>;
  const min=Math.min(0,...history.map(h=>h.percentage)),max=Math.max(100,...history.map(h=>h.percentage));
  const position=(i:number,value:number)=>({x:history.length===1?170:36+i*480/(history.length-1),y:155-(value-min)/(max-min)*135});
  return <figure className="profile-chart"><figcaption>Official score percentage by comparable test</figcaption><svg viewBox="0 0 560 195" role="img" aria-label="Score trend for comparable tests"><path d="M35 15V157H530" fill="none" stroke="currentColor" opacity=".3"/><text x="0" y="24">{max}%</text><text x="0" y="159">{min}%</text><polyline fill="none" stroke="#16b6c5" strokeWidth="3" points={history.map((h,i)=>{const p=position(i,h.percentage);return `${p.x},${p.y}`;}).join(' ')}/>{history.map((h,i)=>{const p=position(i,h.percentage);return <a key={h.exam_id} href={`/exams/${h.exam_id}/results`}><circle cx={p.x} cy={p.y} r="5" fill="#16b6c5"><title>{h.exam_name} · {h.exam_date} · {percentage(h.percentage)}</title></circle></a>;})}<text x="36" y="184">{history[0].exam_date}</text><text x="520" y="184" textAnchor="end">{history[history.length-1].exam_date}</text></svg></figure>;
}
