import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Subject } from "../api";
import { DeleteButton } from "../components/ActionButtons";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "../components/BulkSelect";
import { useConfirm } from "../components/ConfirmProvider";
import PageTitle from "../components/PageTitle";
import RecordViewToggle, {type RecordView} from "../components/RecordView";
import {Icon,iconPaths} from "../components/Icons";

export default function Subjects() {
  const [view,setView]=useState<RecordView>('cards');
  const [rows, setRows] = useState<Subject[]>([]);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const confirm = useConfirm();
  const load = () => api.get<Subject[]>("/api/subjects").then(setRows);
  useEffect(() => { load(); }, []);
  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    await api.post("/api/subjects", { name, code });
    setName("");
    setCode("");
    load();
  };
  return (
    <>
      <PageTitle icon="subjects" subtitle="Map each subject to a question range when you create an exam. A subject used by an exam cannot be deleted.">
        Subjects
      </PageTitle>
      <p><Link to="/syllabus">Open syllabus library: chapters, topics and subtopics</Link></p>
      <form className="card row" onSubmit={onSubmit}>
        <label>Name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
        <label>Code<input value={code} onChange={(e) => setCode(e.target.value)} /></label>
        <button>Add subject</button>
      </form>
      {err && <p className="error">{err}</p>}
      <div className="card">
        <BulkBar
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
              setSelected(new Set());
              load();
            } catch (error) {
              setErr(error instanceof Error ? error.message : "Could not delete subject");
            }
          }}
        />
<div className="collection-heading"><h3>Subject library <span className="collection-count">{rows.length} subjects</span></h3><RecordViewToggle view={view} onChange={setView}/></div>
{view==='cards'?<div className="record-grid">{rows.map(s=><article className={`record-card tone-${['coral','mint','blue','yellow'][s.id%4]}${selected.has(s.id)?' is-selected':''}`} key={s.id}><span className="record-icon"><Icon path={iconPaths.subjects} size={22}/></span><label className="record-select"><input type="checkbox" aria-label={`Select ${s.name}`} checked={selected.has(s.id)} onChange={event=>setSelected(toggleId(selected,s.id,event.target.checked))}/></label><h3>{s.name}</h3><p className="record-kind">SUBJECT · {s.code||'No code'}</p><p className="muted">Manage chapters, topics and linked concepts in the syllabus library.</p><div className="record-card-actions"><Link className="btn secondary" to="/syllabus">Open syllabus</Link>                  <DeleteButton
                    onClick={async () => {
                      const ok = await confirm({ title: "Delete subject", message: `Delete “${s.name}”? This cannot be undone.` });
                      if (!ok) return;
                      setErr("");
                      try {
                        await api.del(`/api/subjects/${s.id}`);
                        load();
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not delete subject");
                      }
                    }}
                  >
                    Delete
                  </DeleteButton>
</div></article>)}</div>:<div className="table-scroll">        <table>
          <thead>
            <tr>
              <SelectAllCell
                checked={rows.length > 0 && rows.every((s) => selected.has(s.id))}
                indeterminate={rows.some((s) => selected.has(s.id))}
                onChange={(on) => setSelected(setAll(rows.map((s) => s.id), on))}
              />
              <th>Name</th><th>Code</th><th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <SelectCell checked={selected.has(s.id)} onChange={(on) => setSelected(toggleId(selected, s.id, on))} label={`Select ${s.name}`} />
                <td>{s.name}</td>
                <td>{s.code}</td>
                <td>
                  <DeleteButton
                    onClick={async () => {
                      const ok = await confirm({ title: "Delete subject", message: `Delete “${s.name}”? This cannot be undone.` });
                      if (!ok) return;
                      setErr("");
                      try {
                        await api.del(`/api/subjects/${s.id}`);
                        load();
                      } catch (error) {
                        setErr(error instanceof Error ? error.message : "Could not delete subject");
                      }
                    }}
                  >
                    Delete
                  </DeleteButton>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>}
{rows.length===0&&<p className="muted">Create your first subject above.</p>}
      </div>
    </>
  );
}
