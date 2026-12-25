import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, getToken } from '../api';
import PageTitle from '../components/PageTitle';

type Progress = { state: string; phase: string; percent: number; rollback?: string };
type Archive = { name: string; bytes: number };
type RestoreSummary = {
  counts: Record<'students' | 'exams' | 'exam_sheets' | 'app_users', number>;
  version: string;
  created_at: string;
  media: number;
};
type Upload = Progress & { id: string; received: number; summary?: RestoreSummary };
type Status = {
  backup: Progress;
  archives: Archive[];
  upload: Upload | null;
  restore: Progress | null;
  max_upload: number;
  chunk_size: number;
};

const ROOT = '/api/backup-restore';
const CONFIRMATION = 'RESTORE ACADEMIC WEBSITE';
const formatSize = (bytes: number) => bytes >= 1024 ** 3
  ? (bytes / 1024 ** 3).toFixed(2) + ' GB'
  : (bytes / 1024 ** 2).toFixed(1) + ' MB';

function TaskBar({ value }: { value: Progress }) {
  return <div className="form-stack" role="status">
    <div>{value.phase}</div>
    {value.state !== 'failed' && <progress aria-label={value.phase} max={100} value={value.percent} style={{ width: '100%' }} />}
  </div>;
}

export default function BackupRestore() {
  const [status, setStatus] = useState<Status | null>(null);
  const [fatal, setFatal] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [local, setLocal] = useState<Progress | null>(null);
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const requests = useRef<AbortController | null>(null);

  async function refresh() {
    const next = await api.get<Status>(ROOT + '/status');
    setStatus(next);
    setFatal('');
    return next;
  }

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await api.get<Status>(ROOT + '/status');
        if (!active) return;
        setStatus(next);
        setFatal('');
      } catch (cause) {
        if (active && !status) setFatal(cause instanceof Error ? cause.message : String(cause));
      } finally {
        if (active && status) timer = setTimeout(poll, 1400);
      }
    }
    if (!status) void poll();
    else if (status.backup.state === 'running' || status.upload?.state === 'validating' || status.restore?.state === 'queued') {
      timer = setTimeout(poll, 1400);
    }
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [Boolean(status), status?.backup.state, status?.upload?.state, status?.restore?.state]);

  useEffect(() => () => requests.current?.abort(), []);

  async function run(label: string, action: () => Promise<void>) {
    setBusy(label);
    setError('');
    try {
      await action();
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy('');
      setLocal(null);
    }
  }

  async function upload() {
    if (!status || !file) return;
    if (!file.size || file.size > status.max_upload) {
      setError('Choose a non-empty ZIP up to ' + formatSize(status.max_upload) + '.');
      return;
    }
    const controller = new AbortController();
    requests.current = controller;
    const token = getToken();
    await run('Uploading backup', async () => {
      const current = await api.post<Upload>(ROOT + '/restore/upload', { bytes: file.size });
      for (let offset = 0; offset < file.size; offset += status.chunk_size) {
        if (getToken() !== token) throw new Error('Your login changed. Open Backup & Restore again.');
        const end = Math.min(offset + status.chunk_size, file.size);
        const response = await fetch(ROOT + '/restore/upload/' + current.id + '?offset=' + offset, {
          method: 'PUT',
          headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/octet-stream' },
          body: file.slice(offset, end),
          signal: controller.signal,
        });
        if (!response.ok) {
          const detail = await response.json().catch(() => ({}));
          throw new Error(typeof detail.detail === 'string' ? detail.detail : 'Upload interrupted. Cancel the partial upload before retrying.');
        }
        setLocal({ state: 'running', phase: 'Uploading ZIP · ' + formatSize(end) + ' of ' + formatSize(file.size), percent: Math.floor(end / file.size * 100) });
      }
      if (getToken() !== token) throw new Error('Your login changed. Open Backup & Restore again.');
      await api.post(ROOT + '/restore/' + current.id + '/review', {});
      setFile(null);
    });
    requests.current = null;
  }

  function schedule(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!status?.upload) return;
    const id = status.upload.id;
    const secret = password;
    setPassword('');
    void run('Queuing the verified restore', async () => {
      await api.post(ROOT + '/restore/' + id + '/schedule', { confirmation, password: secret });
      setConfirmation('');
    });
  }

  const staged = status?.upload;
  const summary = staged?.summary;
  const queued = status?.restore?.state === 'queued';
  const restoreBusy = queued || ['uploading', 'validating', 'review', 'queued'].includes(staged?.state || '');
  const backupBusy = status?.backup.state === 'running';
  return <>
    <PageTitle icon="settings" subtitle="Download a verified ZIP or restore a compatible Academic Studio backup." actions={<Link className="btn secondary" to="/settings">Back to Settings</Link>}>Backup &amp; Restore</PageTitle>
    {fatal && <div role="alert"><p className="error">{fatal}</p><button type="button" onClick={() => void run('Loading backups', async () => {})}>Retry</button></div>}
    {!status && !fatal && <p role="status"><progress aria-label="Loading backups" /> Loading backups…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {status && <>
      <section className="card form-stack">
        <h3>Create a ZIP backup</h3>
        <p>The ZIP includes the database, account records and referenced media. It stays private on this server and can be downloaded to your computer. Save copies securely. Website edits pause while files are copied.</p>
        <div><button type="button" disabled={Boolean(busy) || backupBusy || queued} onClick={() => void run('Starting the backup', async () => { await api.post(ROOT + '/backup', {}); })}>Create backup</button></div>
        {status.backup.state !== 'idle' && <TaskBar value={status.backup} />}
        <h4>Backups on this server</h4>
        {status.archives.length === 0 ? <p className="muted">No ZIP backups yet.</p> : <ul>
          {status.archives.map(archive => <li key={archive.name}>
            <a href={ROOT + '/download/' + encodeURIComponent(archive.name)} download={archive.name}>{archive.name}</a> · {formatSize(archive.bytes)}
          </li>)}
        </ul>}
      </section>
      <section className="card form-stack">
        <h3>Restore from ZIP</h3>
        <p>Choose an Academic Studio backup ZIP from this release. Upload and review it before you schedule a restore. Applying the restore requires a site restart and replaces the website’s records and accounts with the backup. The website creates a rollback ZIP first.</p>
        {status.restore && status.restore.state !== 'idle' && <TaskBar value={status.restore} />}
        {status.restore?.rollback && <p>Rollback ZIP: <a href={ROOT + '/download/' + encodeURIComponent(status.restore.rollback)} download>{status.restore.rollback}</a></p>}
        {queued && <p>Restart the website service during maintenance to apply this ZIP. Sign in again afterward with an account from the restored backup.</p>}
        {!restoreBusy && <label>Academic Studio backup ZIP
          <input type="file" accept=".zip,application/zip" disabled={Boolean(busy)} onChange={event => setFile(event.target.files?.[0] || null)} />
        </label>}
        {!restoreBusy && <div><button type="button" disabled={!file || Boolean(busy) || backupBusy} onClick={() => void upload()}>Upload and verify ZIP</button></div>}
        {local ? <TaskBar value={local} /> : staged && staged.state !== 'applied' && <TaskBar value={staged} />}
        {staged?.state === 'review' && summary && <>
          <h4>Verified restore preview</h4>
          <p>Version {summary.version} · {new Date(summary.created_at).toLocaleString()}</p>
          <p>{summary.counts.students} students · {summary.counts.exams} exams · {summary.counts.exam_sheets} sheets · {summary.counts.app_users} accounts · {summary.media} media files</p>
          <form className="form-stack" onSubmit={schedule}>
            <label>Type {CONFIRMATION}
              <input autoComplete="off" spellCheck={false} value={confirmation} onChange={event => setConfirmation(event.target.value)} />
            </label>
            <label>Current administrator password
              <input type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} />
            </label>
            <div><button className="danger" disabled={Boolean(busy) || backupBusy || confirmation !== CONFIRMATION || !password}>Queue restore for restart</button></div>
          </form>
        </>}
        {staged && ['uploading', 'review', 'queued', 'failed'].includes(staged.state) && <div>
          <button type="button" className="secondary" disabled={Boolean(busy)} onClick={() => void run('Cancelling the restore', async () => {
            await api.del(ROOT + '/restore/' + staged.id);
            setFile(null);
            setConfirmation('');
            setPassword('');
          })}>Cancel {staged.state === 'queued' ? 'queued restore' : 'upload'}</button>
        </div>}
        {busy && !local && <p role="status"><progress aria-label={busy} /> {busy}…</p>}
      </section>
    </>}
  </>;
}
