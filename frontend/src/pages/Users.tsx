import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { DeleteButton } from "../components/ActionButtons";
import { useConfirm } from "../components/ConfirmProvider";
import PageTitle from "../components/PageTitle";

type AppUserRow = {
  id: number;
  username: string;
  display_name: string;
  role: string;
  is_active: boolean;
  student_id?: number | null;
  teacher_subject_id?: number | null;
  teacher_subject_name?: string | null;
};

export default function Users({accountRole}:{accountRole?:"student"|"teacher"}) {
  const [rows, setRows] = useState<AppUserRow[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState(accountRole??"user");
  const [subjectId, setSubjectId] = useState(0);
  const [studentId,setStudentId]=useState(0);
  const [students,setStudents]=useState<{id:number;name:string;roll_no:string}[]>([]);
  const [subjects, setSubjects] = useState<{ id: number; name: string }[]>([]);
  const [subjectError, setSubjectError] = useState("");
  const [editing, setEditing] = useState<AppUserRow | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [issued, setIssued] = useState<{ username: string; password: string } | null>(null);
  const [selected,setSelected]=useState<number[]>([]);
  const [deletionNotice,setDeletionNotice]=useState('');
  const confirm = useConfirm();
  const load = () => api.get<AppUserRow[]>("/api/users").then(setRows);
  function loadSubjects() {
    setSubjectError("");
    return api.get<{ id: number; name: string }[]>("/api/users/teaching-subjects")
      .then(setSubjects).catch(error => setSubjectError(error instanceof Error ? error.message : "Could not load subjects."));
  }
  useEffect(() => {
    void load().catch(error => setErr(error.message));
    void loadSubjects();
    void api.get<{id:number;name:string;roll_no:string}[]>("/api/students").then(setStudents).catch(e=>setErr(e.message));
  }, []);

  function resetForm(row: AppUserRow | null = null) {
    setEditing(row);
    setUsername(row?.username ?? "");
    setDisplayName(row?.display_name ?? "");
    setPassword("");
    setRole(row?.role ?? accountRole ?? "user");
    setSubjectId(row?.teacher_subject_id ?? 0);
    setStudentId(row?.student_id??0);
  }

  useEffect(()=>{resetForm();setSelected([]);},[accountRole]);
  const visibleRows=rows.filter(row=>accountRole?row.role===accountRole:!["student","teacher"].includes(row.role));
  const selectedVisible=selected.filter(id=>visibleRows.some(row=>row.id===id));
  const bulkDelete=async()=>{
    const ids=[...selectedVisible];if(!ids.length||saving)return;
    const ok=await confirm({title:`Delete ${ids.length} student login account${ids.length===1?'':'s'}?`,message:`This revokes login access and removes the selected account links. Student master records, exams and results are retained. A private backup is saved before deletion. Selected usernames: ${visibleRows.filter(row=>ids.includes(row.id)).map(row=>row.username).slice(0,12).join(', ')}${ids.length>12?'…':''}`,confirmLabel:`Delete ${ids.length} accounts`});
    if(!ok)return;setSaving(true);setErr('');setDeletionNotice('');
    try{const result=await api.post<{deleted:number}>('/api/users/bulk-delete-students',{user_ids:ids});setSelected([]);if(editing&&ids.includes(editing.id))resetForm();await load();setDeletionNotice(`${result.deleted} login accounts deleted. Student records, exams and results were retained.`);}catch(error){setErr(error instanceof Error?error.message:'Could not delete selected accounts.');}finally{setSaving(false);}
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    setSaving(true);
    try {
      const body = {
        username,
        password,
        display_name: displayName,
        role,
        teacher_subject_id: role === "teacher" ? subjectId : null,
        student_id: role === "student" ? studentId : null,
        is_active: editing?.is_active ?? true,
      };
      if (editing) await api.put(`/api/users/${editing.id}`, body);
      else await api.post("/api/users", body);
      resetForm();
      await load();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not save user");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageTitle icon="users" subtitle="Create logins for GV OMR App - Designed by SID.">
        {accountRole==="student"?"Student accounts":accountRole==="teacher"?"Teacher accounts":"Staff and administrator accounts"}
      </PageTitle>
      {issued && (
        <div className="card">
          <p>
            One-time password for <strong>{issued.username}</strong>: <code>{issued.password}</code>
          </p>
          <p className="muted">
            Give it to them now — it is shown only once, and they must set their own password before they can use the
            app.
          </p>
          <div className="row-actions">
            <button type="button" className="secondary" onClick={() => setIssued(null)}>Dismiss</button>
          </div>
        </div>
      )}
      <form id="user-account-form" className="card row" onSubmit={onSubmit} aria-label={editing ? "Edit user" : "Create user"}>
        <label>Username<input value={username} onChange={(e) => setUsername(e.target.value)} required /></label>
        <label>{editing ? "New password (optional)" : "Password"}<input type="password" autoComplete="new-password" value={password}
          onChange={(e) => setPassword(e.target.value)} required={!editing} minLength={role === "teacher" ? 6 : undefined} /></label>
        <label>Display Name<input value={displayName} onChange={(e) => setDisplayName(e.target.value)} /></label>
        <label>
          Role
          <select value={role} disabled={!!accountRole} onChange={(e) => setRole(e.target.value)}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
            <option value="teacher">Teacher — question tagging and syllabus progress</option>
            <option value="student">Student — own exams and reports</option>
          </select>
        </label>
        {role === "student" && <label>Student record<select required value={studentId||""} onChange={e=>setStudentId(Number(e.target.value))}><option value="">Choose a student</option>{students.map(s=><option value={s.id} key={s.id}>{s.roll_no} · {s.name}</option>)}</select></label>}
        {role === "teacher" && <label>Teaching subject
          <select value={subjectId || ""} onChange={e => setSubjectId(Number(e.target.value))} required>
            <option value="">Choose a subject</option>
            {subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
          </select>
        </label>}
        {role === "teacher" && subjectError && <p className="error">{subjectError} <button type="button" className="secondary" onClick={() => void loadSubjects()}>Retry</button></p>}
        {role === "teacher" && !subjectError && !subjects.length && <p className="muted">Add a subject on the Subjects page if none are listed.</p>}
        <button type="submit" disabled={saving || (role === "teacher" && !subjectId)}>{saving ? "Saving…" : editing ? "Save changes" : "Create User"}</button>
        {editing && <button type="button" className="secondary" disabled={saving} onClick={() => resetForm()}>Cancel</button>}
      </form>
      {err && <p className="error">{err}</p>}
      {deletionNotice&&<p role="status">{deletionNotice}</p>}
      <div className="card">
        {accountRole==='student'&&<div className="row-actions" style={{marginBottom:16}}><label className="inline-check"><input type="checkbox" aria-label="Select all student accounts" disabled={saving||!visibleRows.length} checked={!!visibleRows.length&&selectedVisible.length===visibleRows.length} onChange={e=>setSelected(e.target.checked?visibleRows.map(row=>row.id):[])}/>Select all</label><span>{selectedVisible.length} selected</span><button type="button" className="danger" disabled={saving||!selectedVisible.length} onClick={()=>void bulkDelete()}>Delete selected accounts</button><button type="button" className="secondary" disabled={saving||!selectedVisible.length} onClick={()=>setSelected([])}>Clear selection</button></div>}
        <table>
          <thead>
            <tr>{accountRole==='student'&&<th>Select</th>}<th>Username</th><th>Name</th><th>Role</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            {visibleRows.map((row) => (
              <tr key={row.id}>
                {accountRole==='student'&&<td><input type="checkbox" aria-label={`Select account ${row.username}`} disabled={saving} checked={selectedVisible.includes(row.id)} onChange={e=>setSelected(e.target.checked?[...selected,row.id]:selected.filter(id=>id!==row.id))}/></td>}
                <td>{row.username}</td>
                <td>{row.display_name}</td>
                <td>{row.role === "teacher" ? `Teacher · ${row.teacher_subject_name ?? "No subject assigned"}` : row.role}</td>
                <td>{row.is_active ? "Active" : "Disabled"}</td>
                <td className="row-actions">
                  <button type="button" className="secondary" disabled={saving} onClick={() => {
                    setErr("");
                    resetForm(row);
                    document.getElementById("user-account-form")?.scrollIntoView({ block: "start" });
                  }}>Edit</button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={async () => {
                      const ok = await confirm({
                        title: "Reset password",
                        message: `Reset the password for “${row.username}”? They will be signed out and given a one-time password to change at next sign-in.`,
                        confirmLabel: "Reset",
                      });
                      if (!ok) return;
                      setErr("");
                      try {
                        const res = (await api.post(`/api/users/${row.id}/reset-password`)) as {
                          username?: string;
                          password?: string;
                        };
                        if (res?.password) {
                          setIssued({ username: res.username || row.username, password: res.password });
                        }
                        load();
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not reset password");
                      }
                    }}
                  >
                    Reset Password
                  </button>
                  <DeleteButton
                    onClick={async () => {
                      const ok = await confirm({
                        title: "Delete user",
                        message: `Delete “${row.username}”? They will no longer be able to sign in.`,
                      });
                      if (!ok) return;
                      setErr("");
                      try {
                        await api.del(`/api/users/${row.id}`);
                        load();
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not delete user");
                      }
                    }}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
