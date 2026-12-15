import type {ReactNode} from "react";
import { Subject } from "../api";

export type SubjectMapRow = { subject_id?: number; subject?: string; start_q: number; end_q: number };

export default function SubjectMapsEditor({
  maps,
  setMaps,
  subjects,
  locked = false,
  teacherCell,
}: {
  maps: SubjectMapRow[];
  setMaps: (next: SubjectMapRow[]) => void;
  subjects: Subject[];
  locked?: boolean;
  teacherCell?: (subjectId:number)=>ReactNode;
}) {
  const update = (index: number, patch: Partial<SubjectMapRow>) => {
    const next = [...maps];
    next[index] = { ...next[index], ...patch };
    setMaps(next);
  };
  return (
    <div className={`exam-maps ${teacherCell?'with-teachers':''}`}>
      <div className="exam-maps-head">
        <h3>Questions Per Subject</h3>
        {!locked && (
          <button
            type="button"
            className="ghost"
            onClick={() => setMaps([...maps, {
              subject_id: subjects[0]?.id,
              subject: subjects[0]?.name || "Paper",
              start_q: maps.length ? maps[maps.length - 1].end_q + 1 : 1,
              end_q: maps.length ? maps[maps.length - 1].end_q + 10 : 10,
            }])}
          >
            Add Subject Range
          </button>
        )}
      </div>
      <div className="subject-range-head" aria-hidden="true"><span>Subject</span><span>Start Q</span><span>End Q</span><span>Questions</span>{teacherCell&&<span>Teachers</span>}</div>
      {maps.map((m, i) => (
        <div className="subject-range-row" key={i}>
          <label><span className="sr-only">Subject range {i+1}</span>
            <select
              disabled={locked}
              value={m.subject_id || m.subject || ""}
              onChange={(e) => {
                const value = e.target.value;
                const subject = subjects.find((s) => String(s.id) === value || s.name === value);
                update(i, {
                  subject_id: subject?.id,
                  subject: subject?.name || value,
                });
              }}
            >
              {!subjects.length && <option value={m.subject || ""}>{m.subject || "Subject"}</option>}
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label><span className="sr-only">Start question range {i+1}</span>
            <input disabled={locked} type="number" min={1} value={m.start_q} onChange={(e) => update(i, { start_q: Number(e.target.value) })} />
          </label>
          <label><span className="sr-only">End question range {i+1}</span>
            <input disabled={locked} type="number" min={1} value={m.end_q} onChange={(e) => update(i, { end_q: Number(e.target.value) })} />
          </label>
          <label><span className="sr-only">Question count range {i+1}</span><input readOnly value={Math.max(0, m.end_q - m.start_q + 1)} /></label>
          {teacherCell&&<div className="subject-range-teacher">{teacherCell(m.subject_id||subjects.find(s=>s.name===m.subject)?.id||0)}</div>}
        </div>
      ))}
    </div>
  );
}
