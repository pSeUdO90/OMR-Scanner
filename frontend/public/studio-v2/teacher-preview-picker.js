const setRoleBeforeTeacherPicker=setWorkspaceRole;
setWorkspaceRole=function(role){
  if(role!=='teacher'||accountRole!=='admin'){setRoleBeforeTeacherPicker(role);return}
  const teachers=state.teachers.filter(t=>t.sourceTeacherId!=='studio-admin');
  const dialog=$('#modal');dialog.innerHTML=`<button class="close" type="button" id="cancelTeacherPreview" aria-label="Close">×</button><div class="eyebrow">ADMINISTRATOR PREVIEW</div><h2>Switch to Teacher View</h2><p class="sub" style="margin:10px 0 22px">Choose the teacher whose dashboard and assigned sections you want to view.</p><form id="teacherPreviewForm"><label>Teacher<select id="teacherPreviewChoice" required><option value="">Select Teacher</option>${teachers.map(t=>`<option value="${t.id}">${esc(t.name)} · ${esc(t.subject)}</option>`).join('')}</select></label><div class="actions" style="margin-top:22px"><button type="button" id="cancelTeacherPreviewButton">Cancel</button><button class="primary" ${!teachers.length?'disabled':''}>Open Teacher View</button></div></form>`;
  dialog.showModal();$('#cancelTeacherPreview').onclick=$('#cancelTeacherPreviewButton').onclick=()=>dialog.close();
  $('#teacherPreviewForm').onsubmit=e=>{e.preventDefault();const teacher=teachers.find(t=>String(t.id)===$('#teacherPreviewChoice').value);if(!teacher)return;session=teacher;adminEntryTeacherId=teacher.id;workspaceRole='teacher';document.body.classList.add('teacher-workspace');dialog.close();go('teacherdashboard')};
};
