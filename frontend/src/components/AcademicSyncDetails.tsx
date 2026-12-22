import { useEffect, useState } from 'react';

type Counts = { local_only: number; website_only: number; modified: number };
type TableChange = Counts & {
  table: string;
  examples?: Record<keyof Counts, number[][]>;
  fields?: string[];
};
export type SyncChanges = {
  tables: TableChange[];
  related: TableChange[];
  files: Omit<Counts, 'modified'>;
};
export type SyncProgress = {
  complete?: boolean;
  error?: string;
  operation_id?: string;
  phase: string;
  group?: string;
  file?: number;
  files?: number;
  bytes?: number;
  total_bytes?: number;
  step_done?: number;
  step_total?: number;
};

const tableNames: Record<string, string> = {
  app_users: 'Login accounts',
  omr_layouts: 'OMR layouts',
  exam_sheets: 'OMR sheets',
  sheet_question_results: 'Question results',
  syllabus_curricula: 'Syllabuses',
};
const name = (value: string) => value.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const fieldName = (field: string) => field === 'password_hash' ? 'Password' : name(field);

function ChangeTable({ rows }: { rows: TableChange[] }) {
  return <div className="sync-change-table"><table>
    <thead><tr><th>Record type</th><th>Computer only</th><th>Website only</th><th>Same ID, different values</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.table}>
      <td>{tableNames[row.table] ?? name(row.table)}
        {!!row.fields?.length && <small className="muted sync-change-field">Changed fields: {row.fields.map(fieldName).join(', ')}</small>}
      </td>
      {(['local_only', 'website_only', 'modified'] as const).map(key => {
        const ids = row.examples?.[key] ?? [];
        return <td key={key}>{row[key]}
          {!!ids.length && <small className="muted sync-change-field">IDs: {ids.map(id => id.join(' / ')).join(', ')}{ids.length < row[key] ? ' …' : ''}</small>}
        </td>;
      })}
    </tr>)}</tbody>
  </table></div>;
}

export function SyncChangeReport({ rows }: { rows: { group: string; label: string; changes?: SyncChanges }[] }) {
  const changed = rows.filter(row => row.changes);
  return <section className="card tagging-sync">
    <h3>Track changes</h3>
    <p>{changed.length ? `${changed.length} of ${rows.length} selected categories differ.` : 'No differences in the selected categories.'} No records or files were applied.</p>
    {!!changed.length && <p className="muted">This compares the current copies by record ID and file content. It does not show edit history. A record found on only one side might be new or might have been removed from the other copy.</p>}
    {changed.map(({ group, label, changes }) => changes && <details key={group} open={changed.length === 1}>
      <summary>{label} — {changes.tables.reduce((count, row) => count + row.modified + row.local_only + row.website_only, 0)} record differences, {changes.files.local_only + changes.files.website_only} file differences{changes.related.length ? ', related links differ' : ''}</summary>
      {!!changes.tables.length && <ChangeTable rows={changes.tables}/>}
      {!!(changes.files.local_only + changes.files.website_only) && <p>Unique files by content: {changes.files.local_only} computer only, {changes.files.website_only} website only.</p>}
      {!!changes.related.length && <details>
        <summary>Related record identities that differ</summary>
        <p className="muted">These belong to other categories. A difference may block sync if the incoming records depend on it.</p>
        <ChangeTable rows={changes.related}/>
      </details>}
    </details>)}
  </section>;
}

export function AcademicSyncProgress({ title, value, busy = true, pollError = "" }: { title: string; value: SyncProgress; busy?: boolean; pollError?: string }) {
  const [started] = useState(Date.now);
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [started, busy]);
  const complete = !busy && value.complete && !value.error;
  const max = complete ? 100 : value.total_bytes || value.step_total || 1;
  const progress = complete ? 100 : value.total_bytes ? value.bytes ?? 0 : value.step_total ? value.step_done ?? 0 : undefined;
  return <section className="card tagging-sync sync-progress-panel" aria-label={title}>
    <h3>{title}</h3>
    <p role="status"><strong>{value.phase}</strong>{value.group ? ` · ${value.group}` : ''}{value.file != null ? ` · File ${value.file} of ${value.files}` : ''}</p>
    {!value.error && <progress aria-label={value.total_bytes ? 'Current file transfer' : title} max={max} value={progress}/> }
    {value.error && <p className="error" role="alert">{value.error}</p>}
    {pollError && busy && <p className="muted" role="status">Progress updates temporarily unavailable. {pollError} The operation is still being monitored.</p>}
    <p className="muted">
      {value.total_bytes ? `${((value.bytes ?? 0) / 1048576).toFixed(1)} / ${(value.total_bytes / 1048576).toFixed(1)} MiB · `
        : value.step_total ? `${value.step_done ?? 0} / ${value.step_total} categories checked · ` : ''}
      {elapsed >= 60 ? `${Math.floor(elapsed / 60)} min ` : ''}{elapsed % 60}s elapsed
    </p>
  </section>;
}
