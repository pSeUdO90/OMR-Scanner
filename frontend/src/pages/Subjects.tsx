import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, Subject } from "../api";
import { DeleteButton, EditButton } from "../components/ActionButtons";
import { useAuth } from "../auth";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "../components/BulkSelect";
import { useConfirm } from "../components/ConfirmProvider";
import PageTitle from "../components/PageTitle";
import RecordViewToggle, {type RecordView} from "../components/RecordView";
import {Icon,iconPaths} from "../components/Icons";

export default function Subjects() {
  const { user } = useAuth();
  const canEdit = Boolean(user?.permissions?.subjects?.includes("edit"));
  const canDelete = Boolean(user?.permissions?.subjects?.includes("delete"));
  const [view,setView]=useState<RecordView>('cards');
  const [rows, setRows] = useState<Subject[]>([]);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const confirm = useConfirm();
  const nameInput = useRef<HTMLInputElement>(null);
  const load = () => api.get<Subject[]>("/api/subjects").then(setRows);
  useEffect(() => { load().catch((error) => setErr(error.message)); }, []);

  const clearForm = () => {
    setEditingId(null);
    setName("");
    setCode("");
  };
  const startEdit = (subject: Subject) => {
    setEditingId(subject.id);
    setName(subject.name);
    setCode(subject.code);
    setErr("");
    nameInput.current?.focus();
  };
  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canEdit || busy) return;
    setErr("");
    setBusy(true);
    try {
      if (editingId === null) await api.post("/api/subjects", { name, code });
      else await api.put(`/api/subjects/${editingId}`, { name, code });
      clearForm();
      await load();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not save subject");
    } finally {
      setBusy(false);
    }
  };
  const deleteSubject = async (subject: Subject) => {
    const ok = await confirm({ title: "Delete subject", message: `Delete “${subject.name}”? This cannot be undone.` });
    if (!ok) return;
    setErr("");
    try {
      await api.del(`/api/subjects/${subject.id}`);
      if (editingId === subject.id) clearForm();
      setSelected((previous) => toggleId(previous, subject.id, false));
      await load();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not delete subject");
    }
  };
  const subjectActions = (subject: Subject) => <>
    {canEdit && <EditButton disabled={busy} onClick={() => startEdit(subject)} aria-label={`Edit ${subject.name}`} />}
    {canDelete && <DeleteButton disabled={busy} onClick={() => void deleteSubject(subject)} aria-label={`Delete ${subject.name}`} />}
  </>;
  return (
    <>
      <PageTitle icon="subjects" subtitle="Map each subject to a question range when you create an exam. A subject used by an exam cannot be deleted.">
        Subjects
      </PageTitle>
      <p><Link to="/syllabus">Open syllabus library: chapters, topics and subtopics</Link></p>
      {canEdit && <form className="card row" onSubmit={onSubmit} aria-label={editingId === null ? "Add subject" : "Edit subject"}>
        <label>Name<input ref={nameInput} value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required disabled={busy} /></label>
        <label>Subject Code<input placeholder="e.g. PHY, CHEM, BOT, ZOO" value={code} onChange={(e) => setCode(e.target.value)} maxLength={20} disabled={busy} /></label>
        <button disabled={busy}>{editingId === null ? "Add subject" : "Save changes"}</button>
        {editingId !== null && <button className="secondary" type="button" disabled={busy} onClick={() => {
          clearForm();
          setErr("");
        }}>Cancel</button>}
      </form>}
      {err && <p className="error" role="alert">{err}</p>}
      <div className="card">
        {canDelete && <BulkBar
          count={selected.size}
          onDelete={async () => {
            const ok = await confirm({
              title: "Delete subjects",
              message: `Delete ${selected.size} subject(s)? Subjects used by an exam cannot be deleted.`,
            });
            if (!ok) return;
            setErr("");
            try {
              for (const id of selected) await api.del(`/api/subjects/${id}`);
              if (editingId !== null && selected.has(editingId)) clearForm();
              setSelected(new Set());
              await load();
            } catch (error) {
              setErr(error instanceof Error ? error.message : "Could not delete subject");
            }
          }}
        />}
        <div className="collection-heading">
          <h3>Subject library <span className="collection-count">{rows.length} subjects</span></h3>
          <RecordViewToggle view={view} onChange={setView}/>
        </div>
        {view === "cards" ? <div className="record-grid">
          {rows.map((s) => <article className={`record-card tone-${['coral','mint','blue','yellow'][s.id%4]}${selected.has(s.id)?' is-selected':''}`} key={s.id}>
            <span className="record-icon"><Icon path={iconPaths.subjects} size={22}/></span>
            {canDelete && <label className="record-select"><input type="checkbox" aria-label={`Select ${s.name}`} checked={selected.has(s.id)} onChange={(event) => setSelected(toggleId(selected,s.id,event.target.checked))}/></label>}
            <h3>{s.name}</h3>
            <p className="record-kind">Subject Code: {s.code || 'Not set'}</p>
            <p className="muted">Manage chapters, topics and linked concepts in the syllabus library.</p>
            <div className="record-card-actions"><Link className="btn secondary" to="/syllabus">Open syllabus</Link>{subjectActions(s)}</div>
          </article>)}
        </div> : <div className="table-scroll"><table>
          <thead>
            <tr>
              {canDelete && <SelectAllCell
                checked={rows.length > 0 && rows.every((s) => selected.has(s.id))}
                indeterminate={rows.some((s) => selected.has(s.id))}
                onChange={(on) => setSelected(setAll(rows.map((s) => s.id), on))}
              />}
              <th>Name</th><th>Subject Code</th>{(canEdit || canDelete) && <th>Actions</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                {canDelete && <SelectCell checked={selected.has(s.id)} onChange={(on) => setSelected(toggleId(selected, s.id, on))} label={`Select ${s.name}`} />}
                <td>{s.name}</td>
                <td>{s.code}</td>
                {(canEdit || canDelete) && <td><div className="row-actions">{subjectActions(s)}</div></td>}
              </tr>
            ))}
          </tbody>
        </table></div>}
        {rows.length === 0 && <p className="muted">{canEdit ? "Create your first subject above." : "No subjects yet."}</p>}
      </div>
    </>
  );
}
