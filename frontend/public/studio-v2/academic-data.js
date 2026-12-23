// Preserve class names containing spaces, such as Dropper NEET.
classOf=function(value){const key=String(value).trim(),record=state.master.sections.find(s=>s.className+'-'+s.name===key);if(record)return record.className;return [...state.master.classes].sort((a,b)=>b.length-a.length).find(c=>key.startsWith(c+'-'))||key.split(/[-_\s]+/)[0]};
sectionOf=function(value){const key=String(value).trim(),record=state.master.sections.find(s=>s.className+'-'+s.name===key);if(record)return record.name;const cls=classOf(key);return key.startsWith(cls+'-')?key.slice(cls.length+1):key};
const renderBeforeAllottedSubjectFilter=render;
render=function(){renderBeforeAllottedSubjectFilter();if(view==='overview'){const field=$('#dashboardSubject');if(field)field.innerHTML=opts(['All Subjects',...uniq(Object.values(state.master.allocations).flat().map(a=>a.subject))],subject)}};
