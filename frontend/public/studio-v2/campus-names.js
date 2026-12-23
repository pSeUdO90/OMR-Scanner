// Migrate saved campus references without resetting section assignments or timings.
for(const [oldName,newName] of [['Campus 1','GOV'],['Campus 2','HP']]){
  if(state.campusTimings?.[oldName]){state.campusTimings[newName]=state.campusTimings[oldName];delete state.campusTimings[oldName]}
  if(state.sectionCampuses)for(const key of Object.keys(state.sectionCampuses))if(state.sectionCampuses[key]===oldName)state.sectionCampuses[key]=newName;
  state.entries.forEach(entry=>{if(entry.campus===oldName)entry.campus=newName});
}
state.campusTimings??={};state.campusTimings.GOV??={start:'08:00',end:'16:00'};state.campusTimings.HP??={start:'08:00',end:'16:00'};
const oneAccountCollectorStyle=document.createElement('style');oneAccountCollectorStyle.textContent='#collectorSignout,.native-collector [data-omr-id="logout"],.native-collector [data-omr-id="teacher"]{display:none!important}';document.head.append(oneAccountCollectorStyle);
save();render();
