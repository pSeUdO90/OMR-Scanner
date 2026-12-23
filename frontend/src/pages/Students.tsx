import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, authFileUrl, Student, type StudentOptions, type StudentImportResult, type StudentImportPreview } from "../api";
import { DeleteButton, EditButton, ViewLink } from "../components/ActionButtons";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "../components/BulkSelect";
import { useConfirm } from "../components/ConfirmProvider";
import PageTitle from "../components/PageTitle";
import RecordViewToggle, {type RecordView} from "../components/RecordView";
import { UploadBar, useUpload } from "../components/TaskProgress";

const SESSION_CHOICES = ["2024-25", "2025-26", "2026-27"];

function mergeChoices(base: string[], extra: string[], current: string) {
  return Array.from(new Set([...base, ...extra, current].map((item) => item.trim()).filter(Boolean)));
}

const empty = {
  email: "",
  roll_no: "",
  name: "",
  gender: "M",
  class_name: "",
  section: "",
  session: "",
};
const labels: Record<string, string> = {
  email: "Recovery email",
  roll_no: "Roll no",
  name: "Student Name",
  gender: "Gender",
  class_name: "Class",
  section: "Section",
  session: "Session",
};

export default function Students() {
  const [view,setView]=useState<RecordView>('cards');
  const [studentFormOpen,setStudentFormOpen]=useState(false);
  const entryRef=useRef<HTMLDetailsElement>(null);
  const [rows, setRows] = useState<Student[]>([]);
  const [form, setForm] = useState(empty);
  const [query, setQuery] = useState("");
  const [total,setTotal]=useState(0),[hasMore,setHasMore]=useState(false),[loading,setLoading]=useState(false);
  const generation=useRef(0);
  const loadPage=async(reset=true)=>{
    const request=++generation.current;setLoading(true);
    try{const page=await api.get<{items:Student[];total:number;has_more:boolean}>(`/api/workspace-preview/students?limit=40&offset=${reset?0:rows.length}&q=${encodeURIComponent(query)}`);
      if(request!==generation.current)return;
      setRows(current=>reset?page.items:[...current,...page.items.filter(row=>!current.some(item=>item.id===row.id))]);setTotal(page.total);setHasMore(page.has_more);
    }catch(error){if(request===generation.current)setErr(error instanceof Error?error.message:'Could not load students');}
    finally{if(request===generation.current)setLoading(false);}
  };
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const pendingFile = useRef<File | null>(null);
  const upload = useUpload();
  const [importPhase, setImportPhase] = useState<"preview" | "import">("preview");
  const confirm = useConfirm();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [editingId, setEditingId] = useState<number | null>(null);
  useEffect(()=>{if(editingId!==null){setStudentFormOpen(true);entryRef.current?.scrollIntoView({block:"start"});}},[editingId]);
  const [choices, setChoices] = useState<{ classes: string[]; sections: string[]; batches: string[];by_class:Record<string,{sections:string[]}> }>({
    classes: [],
    sections: [],
    batches: [],
    by_class:{},
  });
  const [conflict, setConflict] = useState<{ existing: { roll_no: string; name: string; current_name: string }[]; newCount: number } | null>(null);
  const load = () => {
    void loadPage();
    api.get<StudentOptions>("/api/students/options").then((row) =>
      setChoices({
        classes: (row.classes as string[]) || [],
        sections: (row.sections as string[]) || [],
        batches: (row.batches as string[]) || [],
        by_class:row.by_class||{},
      }),
    ).catch(() => undefined);
  };
  useEffect(() => {
    api.get<StudentOptions>("/api/students/options").then(row=>setChoices({classes:row.classes||[],sections:row.sections||[],batches:row.batches||[],by_class:row.by_class||{}})).catch(()=>{});
    return()=>{generation.current++;};
  }, []);
  useEffect(()=>{const timer=window.setTimeout(()=>{setSelected(new Set());void loadPage();},250);return()=>{window.clearTimeout(timer);generation.current++;};},[query]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((s) =>
      [s.roll_no, s.name, s.gender, s.class_name, s.section, s.session]
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
  }, [rows, query]);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      if (editingId) {
        await api.put(`/api/students/${editingId}`, form);
        setEditingId(null);
      } else {
        await api.post("/api/students", form);
      }
      setForm(empty);
      load();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not save student");
    }
  };

  const finishImport = async (file: File, onConflict: "update" | "skip") => {
    setImportPhase("import");
    const data = new FormData();
    data.append("file", file);
    const res = await upload.send<StudentImportResult>(`/api/students/import?on_conflict=${onConflict}`, data);
    const skipped = res.skipped ? `, ${res.skipped} ignored` : "";
    setMsg(`Imported ${res.created + res.updated} rows (${res.created} new, ${res.updated} rewritten${skipped}).`);
    load();
  };

  const onUpload = async (file: File) => {
    setErr("");
    setMsg("");
    setImportPhase("preview");
    const data = new FormData();
    data.append("file", file);
    try {
      const preview = await upload.send<StudentImportPreview>("/api/students/import/preview", data);
      if ((preview.existing || []).length) {
        pendingFile.current = file;
        setConflict({ existing: preview.existing, newCount: (preview.new || []).length });
        return;
      }
      await finishImport(file, "update");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "XLSX import failed");
    }
  };

  const importProgress = <UploadBar progress={upload.progress} label="Uploading student workbook"
    processing={importPhase === "preview" ? "Checking workbook for existing students…" : "Importing student records…"} />;

  return (
    <>
      <PageTitle icon="students" subtitle="Roll no, Student Name, Gender, Class, Section, Session. Use the upload button for an XLSX sheet.">
        Student list
      </PageTitle>
      <div className="card">
        <div className="row">
          <a className="btn" href={authFileUrl("/api/students/template.xlsx")}>Download XLSX template</a>
          <input
            ref={fileRef}
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            hidden
            disabled={Boolean(upload.progress) || Boolean(conflict)}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void onUpload(file);
            }}
          />
          <button type="button" className="secondary" disabled={Boolean(upload.progress) || Boolean(conflict)} onClick={() => fileRef.current?.click()}>
            Upload XLSX sheet
          </button>
          <label>
            Search students
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Roll, name, gender, class, section, or session"
            />
          </label>
        </div>
        {!conflict && importProgress}
        {msg && <p>{msg}</p>}
        {err && <p className="error">{err}</p>}
      </div>
      <details className="card student-form-panel" ref={entryRef} open={studentFormOpen||editingId!==null} onToggle={event=>setStudentFormOpen(event.currentTarget.open)}><summary><h3>{editingId ? "Edit student" : "Add student"}</h3><span>{studentFormOpen?"Collapse form":"Expand form"}</span></summary><form className="student-entry-form" onSubmit={onSubmit}>
        <div className="row">
          {(["roll_no", "name", "email", "gender", "class_name", "section", "session"] as const).map((key) => (
            <label key={key}>
              {labels[key]}
              {key === "gender" ? (
                <select value={form.gender} onChange={(e) => setForm({ ...form, gender: e.target.value })}>
                  <option value="M">Male</option>
                  <option value="F">Female</option>
                  <option value="O">Other</option>
                </select>
              ) : key === "class_name" ? (
                <select value={form.class_name} onChange={(e) => setForm({ ...form, class_name: e.target.value,section:'' })} required>
                  <option value="">Select class</option>
                  {choices.classes.map((item) => (
                    <option key={item} value={item}>{item}</option>
                  ))}
                </select>
              ) : key === "section" ? (
                <select value={form.section} onChange={(e) => setForm({ ...form, section: e.target.value })} required>
                  <option value="">Select section</option>
                  {(choices.by_class[form.class_name]?.sections||[]).map((item) => (
                    <option key={item} value={item}>{item}</option>
                  ))}
                </select>
              ) : key === "session" ? (
                <select value={form.session} onChange={(e) => setForm({ ...form, session: e.target.value })} required>
                  <option value="">Select session</option>
                  {mergeChoices(SESSION_CHOICES, choices.batches, form.session).map((item) => (
                    <option key={item} value={item}>{item}</option>
                  ))}
                </select>
              ) : (
                <input type={key === "email" ? "email" : "text"} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} required={key === "roll_no" || key === "name"} />
              )}
            </label>
          ))}
          <button type="submit">{editingId ? "Update student" : "Save student"}</button>
          {editingId && (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setEditingId(null);
                setStudentFormOpen(false);
                setForm(empty);
              }}
            >
              Cancel
            </button>
          )}
        </div>
      </form></details>
      <div className="card">
        <BulkBar
          count={selected.size}
          onDelete={async () => {
            const ok = await confirm({
              title: "Delete students",
              message: `Delete ${selected.size} student(s)? This cannot be undone.`,
            });
            if (!ok) return;
            for (const id of selected) await api.del(`/api/students/${id}`);
            setSelected(new Set());
            load();
          }}
        />
<div className="collection-heading"><h3>Student directory <span className="collection-count">{filtered.length} students</span></h3><RecordViewToggle view={view} onChange={setView}/></div>
{view==='cards'?<><label className="collection-select-all"><input type="checkbox" checked={filtered.length>0&&filtered.every(student=>selected.has(student.id))} onChange={event=>setSelected(setAll(filtered.map(student=>student.id),event.target.checked))}/>Select all visible students</label><div className="record-grid">{filtered.map(s=><article className={`record-card student-record tone-${['coral','mint','blue','yellow'][s.id%4]}${selected.has(s.id)?' is-selected':''}`} key={s.id}><span className="record-icon student-avatar">{s.name.split(/\s+/).map(part=>part[0]).slice(0,2).join('').toUpperCase()}</span><label className="record-select"><input type="checkbox" aria-label={`Select ${s.roll_no}`} checked={selected.has(s.id)} onChange={event=>setSelected(toggleId(selected,s.id,event.target.checked))}/></label><h3>{s.name}</h3><p className="record-kind">ROLL {s.roll_no}</p><dl className="student-details"><div><dt>Class</dt><dd>{s.class_name||'—'}</dd></div><div><dt>Section</dt><dd>{s.section||'—'}</dd></div><div><dt>Session</dt><dd>{s.session||'—'}</dd></div><div><dt>Gender</dt><dd>{({M:'Male',F:'Female',O:'Other'} as Record<string,string>)[s.gender]||s.gender||'—'}</dd></div></dl><div className="record-card-actions">
                  <ViewLink to={`/students/${s.id}`}>View</ViewLink>
                  <EditButton
                    onClick={() => {
                      setEditingId(s.id);
                      setForm({
                        email: s.email || "",
                        roll_no: s.roll_no,
                        name: s.name,
                        gender: s.gender || "M",
                        class_name: s.class_name,
                        section: s.section,
                        session: s.session,
                      });
                      setErr("");
                    }}
                  >
                    Edit
                  </EditButton>
                  <DeleteButton onClick={async () => {
                    const ok = await confirm({ title: "Delete student", message: `Delete “${s.name}”? This cannot be undone.` });
                    if (!ok) return;
                    await api.del(`/api/students/${s.id}`);
                    load();
                  }}>Delete</DeleteButton>
</div></article>)}</div></>:<div className="table-scroll">        <table>
          <thead>
            <tr>
              <SelectAllCell
                checked={filtered.length > 0 && filtered.every((s) => selected.has(s.id))}
                indeterminate={filtered.some((s) => selected.has(s.id))}
                onChange={(on) => setSelected(setAll(filtered.map((s) => s.id), on))}
              />
              <th>Roll no</th><th>Student Name</th><th>Gender</th><th>Class</th><th>Section</th><th>Session</th><th></th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((s) => (
              <tr key={s.id}>
                <SelectCell checked={selected.has(s.id)} onChange={(on) => setSelected(toggleId(selected, s.id, on))} label={`Select ${s.roll_no}`} />
                <td>{s.roll_no}</td><td>{s.name}</td><td>{s.gender}</td><td>{s.class_name}</td><td>{s.section}</td><td>{s.session}</td>
                <td className="row-actions">
                  <ViewLink to={`/students/${s.id}`}>View</ViewLink>
                  <EditButton
                    onClick={() => {
                      setEditingId(s.id);
                      setForm({
                        email: s.email || "",
                        roll_no: s.roll_no,
                        name: s.name,
                        gender: s.gender || "M",
                        class_name: s.class_name,
                        section: s.section,
                        session: s.session,
                      });
                      setErr("");
                    }}
                  >
                    Edit
                  </EditButton>
                  <DeleteButton onClick={async () => {
                    const ok = await confirm({ title: "Delete student", message: `Delete “${s.name}”? This cannot be undone.` });
                    if (!ok) return;
                    await api.del(`/api/students/${s.id}`);
                    load();
                  }}>Delete</DeleteButton>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>}
        {loading&&<p role="status">Loading students…</p>}
        <p className="muted">Showing {filtered.length} of {total} matching students.</p>
        {hasMore&&<button type="button" disabled={loading} onClick={()=>void loadPage(false)}>Load more students</button>}
        {!loading&&filtered.length === 0 && <p className="muted">No students match that search.</p>}
      </div>
      {conflict && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3>Existing students found</h3>
            <p className="muted">
              {conflict.existing.length} roll number(s) already exist
              {conflict.newCount ? ` · ${conflict.newCount} new row(s) will still be added` : ""}.
              Rewrite those records or ignore them?
            </p>
            <table>
              <thead><tr><th>Roll no</th><th>Current name</th><th>Incoming name</th></tr></thead>
              <tbody>
                {conflict.existing.map((row) => (
                  <tr key={row.roll_no}>
                    <td>{row.roll_no}</td>
                    <td>{row.current_name}</td>
                    <td>{row.name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {importProgress}
            <div className="row-actions">
              <button
                type="button"
                disabled={Boolean(upload.progress)}
                onClick={async () => {
                  if (!pendingFile.current) return;
                  try {
                    await finishImport(pendingFile.current, "update");
                    setConflict(null);
                  } catch (error) {
                    setErr(error instanceof Error ? error.message : "XLSX import failed");
                    setConflict(null);
                  }
                }}
              >
                Rewrite
              </button>
              <button
                type="button"
                className="secondary"
                disabled={Boolean(upload.progress)}
                onClick={async () => {
                  if (!pendingFile.current) return;
                  try {
                    await finishImport(pendingFile.current, "skip");
                    setConflict(null);
                  } catch (error) {
                    setErr(error instanceof Error ? error.message : "XLSX import failed");
                    setConflict(null);
                  }
                }}
              >
                Ignore
              </button>
              <button type="button" className="ghost" disabled={Boolean(upload.progress)} onClick={() => setConflict(null)}>Cancel</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
