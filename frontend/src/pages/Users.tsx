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
  teacher_subject_id?: number | null;
  teacher_subject_name?: string | null;
};

export default function Users() {
  const [rows, setRows] = useState<AppUserRow[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("user");
  const [subjectId, setSubjectId] = useState(0);
  const [subjects, setSubjects] = useState<{ id: number; name: string }[]>([]);
  const [subjectError, setSubjectError] = useState("");
  const [editing, setEditing] = useState<AppUserRow | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [issued, setIssued] = useState<{ username: string; password: string } | null>(null);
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
  }, []);

  function resetForm(row: AppUserRow | null = null) {
    setEditing(row);
    setUsername(row?.username ?? "");
    setDisplayName(row?.display_name ?? "");
    setPassword("");
    setRole(row?.role ?? "user");
    setSubjectId(row?.teacher_subject_id ?? 0);
  }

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
        Users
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
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
            <option value="teacher">Teacher — question tagging</option>
          </select>
        </label>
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
      <div className="card">
        <table>
          <thead>
            <tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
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
