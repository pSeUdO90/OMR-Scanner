const renderBeforeChapterLayout=render;
render=function(){
  renderBeforeChapterLayout();if(view!=='detail'||!detailSelection)return;
  document.querySelectorAll('.detail-chapter').forEach(panel=>{
    const heading=panel.querySelector('.detail-chapter-heading'),summary=panel.querySelector('.allocation-summary');
    if(summary){const spans=[...summary.children];summary.classList.add('chapter-hour-summary');spans.forEach((span,i)=>{if(i<2){const b=span.querySelector('b');if(b){const text=b.textContent.replace(' periods',' Hrs.').replace(' Hr',' Hrs.').replace('Hrs.s.','Hrs.');b.textContent=text;span.firstChild.textContent=i===0?'Allotted: ':'Taken: '}}else{span.classList.add('chapter-balance');span.title=span.textContent}});heading.insertBefore(summary,heading.lastElementChild)}
    const table=panel.querySelector('table'),header=table.querySelector('thead tr'),heads=[...header.cells],takenIndex=heads.findIndex(c=>c.textContent==='Topic Taken'),planIndex=heads.findIndex(c=>c.textContent==='Topic Allotted'),balanceIndex=heads.findIndex(c=>c.textContent==='Topic Balance');
    if(takenIndex<0)return;
    heads[takenIndex].textContent='Periods / Hours';
    table.querySelectorAll('tbody tr').forEach(row=>{
      const taken=row.querySelector('.topic-hours'),allocations=[...row.querySelectorAll('.allocation-cell')];if(!taken)return;
      const [plan,balance]=allocations;
      if(plan){const label=document.createElement('small');label.className='compact-allocation';label.textContent='Allotted: '+plan.textContent.replace(/ periods \/ \d+ Hr/,' Hr');taken.append(label);plan.remove()}
      if(balance){const label=document.createElement('small');label.className='compact-allocation';label.textContent=balance.textContent;if(balance.style.color)label.style.color=balance.style.color;taken.append(label);balance.remove()}
    });
    if(planIndex>=0)heads[planIndex].remove();if(balanceIndex>=0)heads[balanceIndex].remove();
  });
};
const chapterLayoutStyles=document.createElement('style');chapterLayoutStyles.textContent=`
.detail-chapter{padding:20px 22px}.detail-chapter-heading{display:grid;grid-template-columns:minmax(220px,1.15fr) minmax(250px,1.8fr) auto;align-items:center;gap:16px}.detail-chapter-heading h2{font-size:18px;line-height:1.35;margin:0 0 6px}.detail-chapter-heading p{font-size:13px;margin:0;line-height:1.35}.chapter-hour-summary{margin:0;display:flex;gap:10px 28px;align-items:center;flex-wrap:wrap;font-size:17px;color:var(--ink)}.chapter-hour-summary b{color:var(--green);font-weight:500;margin-left:0}.chapter-hour-summary .chapter-balance{font-size:11px;color:var(--muted);flex-basis:100%;line-height:1.2}.detail-chapter-heading>.badge{align-self:start;padding:5px 9px}.detail-chapter>.progress{margin:16px 0 12px!important}.detail-chapter table{min-width:850px;table-layout:fixed}.detail-chapter th,.detail-chapter td{padding:10px 12px!important;line-height:1.4}.detail-chapter th{font-size:11px}.detail-chapter th:nth-child(1){width:18%}.detail-chapter th:nth-child(2){width:24%}.detail-chapter th:nth-child(3){width:11%}.detail-chapter th:nth-child(4){width:20%}.detail-chapter th:nth-child(5){width:12%}.detail-chapter th:nth-child(6){width:15%}.detail-chapter table td:first-child,.detail-chapter table td:nth-child(2){min-width:0}.topic-hours{white-space:normal}.topic-hours small{margin-top:3px!important;font-size:11px}.topic-hours .compact-allocation{color:var(--muted)}.detail-chapters{gap:16px}
@media(max-width:1150px){.detail-chapter-heading{grid-template-columns:minmax(0,1fr) auto}.chapter-hour-summary{grid-column:1/-1;grid-row:2;font-size:15px;gap:6px 22px}.chapter-hour-summary .chapter-balance{flex-basis:auto}.detail-chapter-heading>.badge{grid-column:2;grid-row:1}.detail-chapter-heading{gap:10px}}
@media(max-width:600px){.detail-chapter{padding:16px}.detail-chapter-heading h2{font-size:16px}.chapter-hour-summary{font-size:14px}.detail-chapter th,.detail-chapter td{padding:9px 10px!important}}
`;document.head.append(chapterLayoutStyles);
render();
