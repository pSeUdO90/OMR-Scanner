function parsePeriodAllocation(value,row,label){if(value===undefined||String(value).trim()==='')return null;let n=Number(value);if(!Number.isInteger(n)||n<0)throw Error(`Row ${row}: ${label} must be a whole number of periods, zero or more.`);return n}
function allocationValue(rows,key){return rows.find(r=>r[key]!==null&&r[key]!==undefined)?.[key]??null}
function validatePeriodAllocations(rows){
  const groups=new Map();
  for(const r of rows){let key=JSON.stringify([r.section,r.subject,r.chapter]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r)}
  for(const list of groups.values()){
    let chapter=allocationValue(list,'chapterPeriods');if(new Set(list.filter(r=>r.chapterPeriods!=null).map(r=>r.chapterPeriods)).size>1)throw Error(`Conflicting Chapter Periods for ${list[0].section}: ${list[0].chapter}.`);
    let total=0;for(const t of uniq(list.map(r=>r.topic))){const topicRows=list.filter(r=>r.topic===t);if(new Set(topicRows.filter(r=>r.topicPeriods!=null).map(r=>r.topicPeriods)).size>1)throw Error(`Conflicting Topic Periods for ${t}.`);total+=allocationValue(topicRows,'topicPeriods')??0}
    if(chapter!==null&&total>chapter)throw Error(`Topic periods exceed chapter allocation for ${list[0].chapter}.`);
  }
}
function allocationBalance(allotted,taken){return allotted===null?'Not allotted':taken>allotted?`${taken-allotted} over`:`${allotted-taken} remaining`}
template=function(){download('GV_Syllabus_Template.csv',csv([['Section','Subject','Chapter','Topic','Subtopic','Status','Chapter Periods','Topic Periods'],['12-A','Physics','Electric Charges and Fields','Electric Charge','Properties of Charge','Pending',10,3],['12-A','Physics','Electric Charges and Fields','Electric Charge','Conservation of Charge','Pending',10,3],['12-A','Physics','Electric Charges and Fields','Coulomb’s Law','Force Between Charges','Pending',10,7]]))};
const settingsBeforeAllocations=settings;
settings=function(){settingsBeforeAllocations();const p=document.createElement('div');p.className='notice';p.style.marginTop='15px';p.innerHTML='<b>Planned Teaching Periods</b><br>Add <b>Chapter Periods</b> and <b>Topic Periods</b> columns to the syllabus Excel/CSV. 1 period = 1 Hr. Repeat the same allocation on sub-topic rows, or enter it once and leave the others blank. Repeated values are counted once, not added. Blank means not allotted; 0 is a valid allocation. Topic totals cannot exceed their chapter allocation.';$('#syllabusFile').closest('.panel').append(p)};
function allocationChips(allotted,taken){return `<span>Allotted <b>${allotted===null?'Not set':allotted+' periods'}</b></span><span>Taken <b>${taken} Hr</b></span><span>${esc(allocationBalance(allotted,taken))}</span>`}
const renderBeforeAllocations=render;
render=function(){
  renderBeforeAllocations();if(view!=='detail'||!detailSelection)return;
  const sec=detailSelection.section,sub=detailSelection.subject;
  document.querySelectorAll('.detail-chapter').forEach(panel=>{
    const chapter=panel.querySelector('h2').textContent,rows=state.rows.filter(r=>r.section===sec&&r.subject===sub&&r.chapter===chapter),allotted=allocationValue(rows,'chapterPeriods'),taken=state.entries.filter(e=>e.section===sec&&e.subject===sub&&e.chapter===chapter).reduce((n,e)=>n+lessonHours(e),0);
    const summary=document.createElement('div');summary.className='allocation-summary';summary.innerHTML=allocationChips(allotted,taken);panel.querySelector('.detail-chapter-heading').after(summary);
    const table=panel.querySelector('table'),head=table.querySelector('thead tr');const hoursHeading=[...head.cells].find(c=>c.textContent==='Periods / Hours');if(hoursHeading)hoursHeading.textContent='Topic Taken';
    for(const label of ['Topic Allotted','Topic Balance']){const th=document.createElement('th');th.textContent=label;head.append(th)}
    let last=null,firstPlan=null,firstBalance=null,count=0;
    table.querySelectorAll('tbody tr').forEach((tr,i)=>{const r=rows[i],plan=allocationValue(rows.filter(x=>x.topic===r.topic),'topicPeriods'),used=topicHours(sec,sub,chapter,r.topic),td=document.createElement('td'),balance=document.createElement('td');td.className=balance.className='allocation-cell';tr.append(td,balance);if(last===r.topic){count++;firstPlan.rowSpan=firstBalance.rowSpan=count;td.remove();balance.remove()}else{last=r.topic;count=1;firstPlan=td;firstBalance=balance;td.textContent=plan===null?'Not allotted':`${plan} periods / ${plan} Hr`;balance.textContent=allocationBalance(plan,used);if(plan!==null&&used>plan)balance.style.color='#f2b17f'}});
  });
};
const allocationStyles=document.createElement('style');allocationStyles.textContent=`.allocation-summary{display:flex;gap:10px 22px;flex-wrap:wrap;margin-top:13px;font-size:12px;color:var(--muted)}.allocation-summary b{color:var(--ink);margin-left:5px;font-weight:500}.allocation-cell{vertical-align:top;white-space:nowrap;font-size:13px}.detail-chapter table{min-width:1120px}`;document.head.append(allocationStyles);
render();
