const subjectPalette=['#8fcaff','#ffbf75','#c4a1ff','#77dfb2','#f3a6c8','#86dce5'];
function subjectColour(name){return state.master.subjects.find(s=>s.name===name)?.colour||subjectPalette[0]}
function ensureSubjectColours(){let changed=false;state.master.subjects.forEach((s,i)=>{if(!/^#[0-9a-f]{6}$/i.test(s.colour||'')){s.colour=subjectPalette[i%subjectPalette.length];changed=true}});if(changed)save()}
function paintSubjectColours(){
  ensureSubjectColours();
  document.querySelectorAll('[data-section-subject]').forEach(row=>{let colour=subjectColour(row.dataset.sectionSubject);row.style.setProperty('--subject-colour',colour);row.querySelector('strong')?.style.setProperty('color',colour);row.querySelectorAll('.running-topic').forEach(t=>t.style.color=colour)});
  if(view==='detail'&&detailSelection){let colour=subjectColour(detailSelection.subject);$('#app h1')?.style.setProperty('color',colour);document.querySelectorAll('.detail-coverage b,.detail-chapter .progress>div,.detail-coverage .progress>div').forEach(el=>el.style.setProperty(el.tagName==='B'?'color':'background',colour))}
  document.querySelectorAll('.section-subject-detail').forEach(panel=>{const heading=panel.querySelector('h2'),colour=subjectColour(heading.textContent);heading.style.color=colour;panel.style.borderLeft=`3px solid ${colour}`;panel.querySelectorAll('.running-topic').forEach(t=>t.style.color=colour)});
}
const masterBeforeColours=renderMaster;
renderMaster=function(){
  masterBeforeColours();ensureSubjectColours();
  const form=$('#masterSubject'),panel=form.closest('.panel');
  const hint=document.createElement('p');hint.className='sub';hint.style.cssText='font-size:12px;margin:12px 0';hint.textContent='Choose a colour beside each subject. Colours apply immediately across the dashboard and subject details.';form.after(hint);
  panel.querySelectorAll('.master-item').forEach((item,i)=>{let s=state.master.subjects[i];if(!s)return;let input=document.createElement('input');input.type='color';input.value=s.colour;input.className='subject-colour-picker';input.setAttribute('aria-label',`Colour for ${s.name}`);input.title=`Colour for ${s.name}`;item.querySelector('b').style.color=s.colour;item.append(input);input.oninput=()=>{s.colour=input.value;item.querySelector('b').style.color=s.colour;save()}});
};
const renderBeforeSubjectColours=render;
render=function(){renderBeforeSubjectColours();paintSubjectColours()};
const subjectColourStyles=document.createElement('style');subjectColourStyles.textContent=`.subject-colour-picker{width:38px!important;height:30px!important;padding:2px!important;flex-shrink:0;cursor:pointer}.master-item:has(.subject-colour-picker) b{flex:1}.subject-row{border-left:2px solid var(--subject-colour,transparent)!important;padding-left:6px!important}.subject-row:focus-visible{outline-color:var(--subject-colour,var(--green))}`;document.head.append(subjectColourStyles);
render();
