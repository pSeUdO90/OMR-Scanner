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
  assignments: (Assignment & { class_name: string; section_name: string | null })[];
};

type TeacherInput = {
  name: string;
  staff_code: string | null;
  assignments: Assignment[];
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
    onSave({ name, staff_code: staffCode.trim() || null, assignments: selected });
  }

  return (
    <form className="card" onSubmit={submit} aria-labelledby="teacher-editor-heading">
      <h3 id="teacher-editor-heading">{teacher ? `Edit ${teacher.name}` : "Add teacher"}</h3>
      <div className="row">
        <label>Teacher name
          <input ref={nameInput} value={name} onChange={(event) => setName(event.target.value)} maxLength={160} required disabled={busy} />
        </label>
        <label>Staff code (optional)
          <input value={staffCode} onChange={(event) => setStaffCode(event.target.value)} maxLength={40} disabled={busy} />
        </label>
      </div>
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
        <button type="submit" disabled={busy || duplicate || !name.trim()}>{busy ? "Saving…" : "Save teacher"}</button>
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
    [row.name, row.staff_code ?? ""].some((value) => value.toLocaleLowerCase().includes(query)),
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
              {row.staff_code && <p className="record-kind">Staff code: {row.staff_code}</p>}
              <div className="class-section-chips">
                {row.assignments.map((assignment) => (
                  <span className="concept-chip" key={`${assignment.class_id}:${assignment.section_id ?? ""}`}>
                    Class {assignment.class_name} · {assignment.section_name === null ? "Entire class" : `Section ${assignment.section_name}`}
                  </span>
                ))}
                {!row.assignments.length && <span className="muted">No assignments</span>}
              </div>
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
