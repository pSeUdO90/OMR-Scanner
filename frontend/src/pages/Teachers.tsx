import {useConfirm} from '../components/ConfirmProvider';
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { RegisteredClass } from "../academics";
import { api } from "../api";
import { useAuth } from "../auth";
import { Icon, iconPaths } from "../components/Icons";
import PageTitle from "../components/PageTitle";
import StatusBadge from "../components/StatusBadge";

type Assignment = {
  class_id: number;
  section_id: number | null;
};

type Teacher = {
  id: number;
  name: string;
  staff_code: string | null;
  is_active: boolean;
  subject_id:number|null;subject_name:string;phone:string;email:string;user_id:number|null;username:string;login_active:boolean;must_change_password:boolean;
  assignments: (Assignment & { class_name: string; section_name: string | null })[];
};

type TeacherInput = {
  name: string;
  staff_code: string | null;
  assignments: Assignment[];
  subject_id:number|null;phone:string;email:string;
};

type DraftAssignment = {
  rowId: number;
  class_id: number | null;
  section_id: number | null;
};

function message(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function TeacherEditor({
  teacher, classes, busy, onSave, onCancel,
}: {
  teacher: Teacher | null;
  classes: RegisteredClass[] | null;
  busy: boolean;
  onSave: (input: TeacherInput) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(teacher?.name ?? "");
  const [phone,setPhone]=useState(teacher?.phone??''),[email,setEmail]=useState(teacher?.email??''),[subjectId,setSubjectId]=useState(teacher?.subject_id??0);
  const [subjects,setSubjects]=useState<{id:number;name:string;code:string}[]>([]),[subjectError,setSubjectError]=useState('');
  useEffect(()=>{let cancelled=false;api.get<{id:number;name:string;code:string}[]>('/api/teachers/teaching-subjects').then(v=>{if(!cancelled)setSubjects(v);}).catch(e=>{if(!cancelled)setSubjectError(e.message);});return()=>{cancelled=true;};},[]);
  const [staffCode, setStaffCode] = useState(teacher?.staff_code ?? "");
  const [assignments, setAssignments] = useState<DraftAssignment[]>(() =>
    (teacher?.assignments ?? []).map(({ class_id, section_id }, rowId) => ({ class_id, section_id, rowId })),
  );
  const nextRowId = useRef(assignments.length);
  const nameInput = useRef<HTMLInputElement>(null);
  const scopes = assignments.filter(({ class_id }) => class_id !== null)
    .map(({ class_id, section_id }) => `${class_id}:${section_id ?? ""}`);
  const duplicate = new Set(scopes).size !== scopes.length;

  useEffect(() => { nameInput.current?.focus(); }, []);

  function changeAssignment(rowId: number, patch: Partial<Omit<DraftAssignment, "rowId">>) {
    setAssignments((current) => current.map((row) => row.rowId === rowId ? { ...row, ...patch } : row));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || duplicate || !name.trim()) return;
    const selected = assignments.flatMap(({ class_id, section_id }) =>
      class_id === null ? [] : [{ class_id, section_id }],
    );
    if (selected.length !== assignments.length) return;
    onSave({ name, staff_code: staffCode.trim() || null, assignments: selected,subject_id:subjectId||null,phone,email });
  }

  return (
    <form className="card" onSubmit={submit} aria-labelledby="teacher-editor-heading">
      <h3 id="teacher-editor-heading">{teacher ? `Edit ${teacher.name}` : "Add teacher"}</h3>
      <div className="row">
        <label>Full Name
          <input ref={nameInput} value={name} onChange={(event) => setName(event.target.value)} maxLength={160} required disabled={busy} />
        </label>
        <label>Staff code (optional)
          <input value={staffCode} onChange={(event) => setStaffCode(event.target.value)} maxLength={40} disabled={busy} />
        </label>
      </div>
      {subjectError&&<p className="error">{subjectError}</p>}
      <div className="row"><label>Subject<select value={subjectId} disabled={busy} onChange={e=>setSubjectId(Number(e.target.value))}><option value={0}>Choose subject</option>{subjects.map(s=><option key={s.id} value={s.id}>{s.name}{s.code?` (${s.code})`:''}</option>)}</select></label><label>Phone No.<input type="tel" required minLength={7} maxLength={40} value={phone} disabled={busy} onChange={e=>setPhone(e.target.value)}/></label><label>Mail ID<input type="email" required maxLength={80} value={email} disabled={busy} onChange={e=>setEmail(e.target.value)}/></label></div>
      <p className="muted">Mail ID is the login username. The phone number, exactly as entered, is the mandatory initial password. The teacher must change it at first login.</p>
      <h4>Class and section assignments</h4>
      <p className="muted">Choose an entire class or one of its sections. A teacher can have multiple assignments.</p>
      {classes?.length === 0 && <p className="muted">To add assignments, first register a class in <Link to="/classes">Classes &amp; Sections</Link>.</p>}
      {assignments.map((row, index) => {
        const registered = classes?.find((item) => item.id === row.class_id);
        const saved = teacher?.assignments.find(({ class_id, section_id }) =>
          class_id === row.class_id && section_id === row.section_id,
        );
        return (
          <div className="row" key={row.rowId}>
            <label>Class {index + 1}
              <select value={row.class_id ?? ""} required disabled={busy || !classes}
                onChange={(event) => changeAssignment(row.rowId, {
                  class_id: Number(event.target.value) || null,
                  section_id: null,
                })}>
                <option value="">Choose a class</option>
                {!registered && saved && <option value={saved.class_id}>{saved.class_name}</option>}
                {classes?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <label>Section {index + 1}
              <select value={row.section_id ?? ""} disabled={busy || !registered}
                onChange={(event) => changeAssignment(row.rowId, { section_id: Number(event.target.value) || null })}>
                <option value="">Entire class</option>
                {saved?.section_id && !registered?.sections.some(({ id }) => id === saved.section_id) &&
                  <option value={saved.section_id}>{saved.section_name}</option>}
                {registered?.sections.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <button type="button" className="secondary" disabled={busy} aria-label={`Remove assignment ${index + 1}`}
              onClick={() => setAssignments((current) => current.filter((entry) => entry.rowId !== row.rowId))}>
              Remove
            </button>
          </div>
        );
      })}
      <p>
        <button type="button" className="secondary" disabled={busy || !classes?.length}
          onClick={() => {
            const rowId = nextRowId.current++;
            setAssignments((current) => [...current, { rowId, class_id: null, section_id: null }]);
          }}>
          Add assignment
        </button>
      </p>
      {duplicate && <p className="error" role="alert">Remove duplicate assignments before saving.</p>}
      <div className="row-actions">
        <button type="submit" disabled={busy || duplicate || !name.trim() || !email.trim() || !phone.trim()}>{busy ? "Saving…" : "Save teacher"}</button>
        <button type="button" className="secondary" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}

export default function Teachers() {
  const { user } = useAuth();
  const editable = (user?.permissions?.settings ?? []).includes("edit");
  const [rows, setRows] = useState<Teacher[] | null>(null);
  const [classes, setClasses] = useState<RegisteredClass[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [classError, setClassError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [classAttempt, setClassAttempt] = useState(0);
  const [editor, setEditor] = useState<Teacher | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");

  useEffect(() => {
    let active = true;
    api.get<Teacher[]>("/api/teachers").then(
      (data) => { if (active) setRows(data); },
      (error) => { if (active) setLoadError(message(error, "Could not load the teacher directory")); },
    );
    return () => { active = false; };
  }, [loadAttempt]);

  useEffect(() => {
    if (!editable) return;
    let active = true;
    api.get<RegisteredClass[]>("/api/classes").then(
      (data) => { if (active) setClasses(data); },
      (error) => { if (active) setClassError(message(error, "Could not load classes and sections")); },
    );
    return () => { active = false; };
  }, [editable, classAttempt]);

  function openEditor(teacher: Teacher | "new") {
    setSaveError("");
    setEditor(teacher);
  }

  function updateRoster(saved: Teacher) {
    setRows((current) => [...(current ?? []).filter(({ id }) => id !== saved.id), saved]
      .sort((a, b) => Number(b.is_active) - Number(a.is_active) || a.name.localeCompare(b.name) || a.id - b.id));
  }

  async function save(input: TeacherInput) {
    if (!editable || !editor || busy) return;
    setBusy(true);
    setSaveError("");
    try {
      const saved = editor === "new"
        ? await api.post<Teacher>("/api/teachers", input)
        : await api.put<Teacher>(`/api/teachers/${editor.id}`, input);
      updateRoster(saved);
      setEditor(null);
    } catch (error) {
      setSaveError(message(error, "Could not save teacher"));
    } finally {
      setBusy(false);
    }
  }

  async function toggleActive(teacher: Teacher) {
    if (!editable || busy) return;
    setBusy(true);
    setSaveError("");
    try {
      updateRoster(await api.put<Teacher>(`/api/teachers/${teacher.id}/status`, { is_active: !teacher.is_active }));
    } catch (error) {
      setSaveError(message(error, "Could not update teacher status"));
    } finally {
      setBusy(false);
    }
  }

  const query = search.trim().toLocaleLowerCase();
  const visible = (rows ?? []).filter((row) =>
    (status === "all" || row.is_active === (status === "active")) &&
    [row.name,row.subject_name,row.phone,row.email,row.username, row.staff_code ?? ""].some((value) => value.toLocaleLowerCase().includes(query)),
  );

  return (
    <>
      <PageTitle icon="users" subtitle="View teachers and the classes or sections they are assigned to."
        actions={editable && <button type="button" disabled={!rows || busy || editor !== null} onClick={() => openEditor("new")}>
          <Icon path={iconPaths.plus} /> Add teacher
        </button>}>
        Teachers
      </PageTitle>
      {loadError && <p className="error" role="alert">{loadError}{" "}
        <button type="button" className="secondary" onClick={() => { setLoadError(""); setLoadAttempt((value) => value + 1); }}>Retry</button>
      </p>}
      {!rows && !loadError && <p className="muted" role="status">Loading teachers…</p>}
      {saveError && <p className="error" role="alert">{saveError}</p>}
      {editable && editor !== null && <>
        {classError && <p className="error" role="alert">{classError}{" "}
          <button type="button" className="secondary" onClick={() => { setClassError(""); setClassAttempt((value) => value + 1); }}>Retry loading classes</button>
        </p>}
        {!classes && !classError && <p className="muted" role="status">Loading classes and sections…</p>}
        <TeacherEditor key={editor === "new" ? "new" : editor.id} teacher={editor === "new" ? null : editor}
          classes={classes} busy={busy} onSave={(input) => void save(input)} onCancel={() => { setEditor(null); setSaveError(""); }} />
      </>}
      {rows && <>
        <div className="collection-heading">
          <h3>Teacher directory <span className="collection-count">{visible.length} of {rows.length}</span></h3>
          <div className="row">
            <label>Search teachers
              <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name or staff code" />
            </label>
            <label>Status
              <select value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="all">All teachers</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </label>
          </div>
        </div>
        {visible.length > 0 && <div className="record-grid">
          {visible.map((row) => (
            <article key={row.id} className={`record-card class-record tone-${["coral", "mint", "blue", "yellow"][row.id % 4]}`}>
              <span className="record-icon"><Icon path={iconPaths.users} size={22} /></span>
              <div className="record-card-heading">
                <h3>{row.name}</h3>
                <StatusBadge status={row.is_active ? "active" : "inactive"} />
              </div>
              <p><strong>Subject:</strong> {row.subject_name||"Not allotted"}</p><p><strong>Phone:</strong> {row.phone||"Not supplied"}<br/><strong>Mail:</strong> {row.email||"Not supplied"}</p>
              {row.staff_code && <p className="record-kind">Staff code: {row.staff_code}</p>}
              <div className="class-section-chips">
                {row.assignments.map((assignment) => (
                  <span className="concept-chip" key={`${assignment.class_id}:${assignment.section_id ?? ""}`}>
                    Class {assignment.class_name} · {assignment.section_name === null ? "Entire class" : `Section ${assignment.section_name}`}
                  </span>
                ))}
                {!row.assignments.length && <span className="muted">No assignments</span>}
              </div>
              <p><strong>Login:</strong> {row.username||"Not configured"}{row.user_id?` · ${row.login_active?"Active":"Inactive"}`:""}</p>
              {user?.role==="admin"&&<TeacherAccount teacher={row} onChanged={()=>setLoadAttempt(value=>value+1)}/>}
              {user?.role === 'admin' && <Link className="btn secondary" to={'/teachers/' + row.id + '/profile'}>Open profile</Link>}
              {editable && <div className="record-card-actions">
                <button type="button" className="secondary" aria-label={`Edit ${row.name}`} disabled={busy || editor !== null}
                  onClick={() => openEditor(row)}>Edit</button>
                <button type="button" className="secondary" disabled={busy || editor !== null}
                  aria-label={`${row.is_active ? "Deactivate" : "Reactivate"} ${row.name}`}
                  onClick={() => void toggleActive(row)}>{row.is_active ? "Deactivate" : "Reactivate"}</button>
              </div>}
            </article>
          ))}
        </div>}
        {!visible.length && <p className="card empty-state">
          {rows.length ? "No teachers match your filters." : editable ? "Add your first teacher to start the directory." : "No teachers have been added yet."}
        </p>}
      </>}
    </>
  );
}


function TeacherAccount({teacher,onChanged}:{teacher:Teacher;onChanged:()=>void}){
  const confirm=useConfirm();
  const [link,setLink]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [temporary,setTemporary]=useState<{username:string;password:string}|null>(null),[show,setShow]=useState(false);
  return <details className="teacher-login-panel" onToggle={e=>{if(!e.currentTarget.open){setTemporary(null);setShow(false);}}}><summary>Login credentials & password reset</summary>
    {error&&<p className="error" role="alert">{error}</p>}
    {teacher.user_id?<><p>Username: <strong>{teacher.username}</strong>. Passwords are never retrieved or displayed from stored accounts.</p><button type="button" className="secondary" disabled={busy} onClick={async()=>{
      if(!await confirm({title:'Reset teacher password',message:`Reset the login password for ${teacher.name}? The password will be reset to the saved phone number. Existing sessions will end and a password change will be required.`,confirmLabel:'Reset password'}))return;
      setBusy(true);setError('');try{setTemporary(await api.post<{username:string;password:string}>(`/api/teachers/${teacher.id}/login/reset`,{}));onChanged();}catch(e){setError(message(e,'Reset failed'));}finally{setBusy(false);}
    }}>Reset password</button></>:<><p>Save the teacher's subject first. Create a subject-scoped teacher account or link an existing teacher login for that subject.</p>
      <label>Login username (Mail ID)<input readOnly value={teacher.email}/></label>
      <p>Initial password: the saved phone number, exactly as entered. Both mail ID and phone number are required.</p>
      <label className="inline-check"><input type="checkbox" checked={link} onChange={e=>setLink(e.target.checked)}/>Link an existing teacher login with this email</label>
      <button type="button" disabled={busy||!teacher.subject_id||!teacher.email||!teacher.phone} onClick={async()=>{setBusy(true);setError('');try{const value=await api.put<{username:string;password:string}>(`/api/teachers/${teacher.id}/login`,{link_existing:link});if(value.password)setTemporary(value);onChanged();}catch(e){setError(message(e,'Login setup failed'));}finally{setBusy(false);}}}>{link?'Link existing login':'Create teacher login'}</button>
    </>}
    {temporary&&<div role="status"><p>Username: <strong>{temporary.username}</strong>. Share the temporary password privately. It must be changed at the next login.</p><label>Temporary password<input readOnly type={show?'text':'password'} value={temporary.password}/></label><button type="button" className="secondary" onClick={()=>setShow(!show)}>{show?'Hide':'Show'} temporary password</button><button type="button" className="secondary" onClick={()=>setTemporary(null)}>Dismiss credentials</button></div>}
  </details>;
}
