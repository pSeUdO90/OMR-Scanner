import { type FormEvent, useEffect, useState } from 'react';
import { api, getToken } from '../api';
import { TaskProgress } from '../components/TaskProgress';

type Option = { id: string; label: string };
type Plan = {
  plan_id: string;
  counts: Record<string, number>;
  required_options: Option[];
  blocked_tables: string[];
  can_reset: boolean;
  detached_references: number;
};
type ResetProgress = { phase: string; step: number; total: number; running: boolean; failed: boolean };
const confirmationText = 'RESET ACADEMIC WEBSITE';
const newProgress: ResetProgress = { phase: 'Creating private backup', step: 0, total: 4, running: true, failed: false };

export default function FactoryReset() {
  const [options, setOptions] = useState<Option[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [key, setKey] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [pending, setPending] = useState('Loading reset options…');
  const [error, setError] = useState('');
  const [progress, setProgress] = useState<ResetProgress | null>(null);
  const [checkProgress, setCheckProgress] = useState(0);
  const [progressError, setProgressError] = useState('');
  const busy = Boolean(pending || progress?.running);

  useEffect(() => {
    let active = true;
    api.get<{ options: Option[] }>('/api/factory-reset/options')
      .then(value => { if (active) setOptions(value.options); })
      .catch(error => { if (active) setError(error.message); })
      .finally(() => { if (active) setPending(''); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!options.length) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      let repeat = false;
      try {
        const value = await api.get<ResetProgress>('/api/factory-reset/progress');
        if (!active) return;
        setProgress(value);
        setProgressError('');
        repeat = value.running;
      } catch {
        if (!active || !getToken()) return;
        setProgressError('Progress is temporarily unavailable. Check the current status before retrying the reset.');
        repeat = checkProgress > 0;
      }
      if (repeat) timer = setTimeout(poll, 1500);
    };
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [options.length, checkProgress]);

  async function run(label: string, action: () => Promise<void>) {
    setPending(label);
    setError('');
    try {
      await action();
    } catch (error) {
      setError(error instanceof Error ? error.message : 'The request failed.');
    } finally {
      setPending('');
    }
  }

  function change(ids: string[]) {
    setSelected(ids);
    setPlan(null);
    setKey('');
    setConfirmation('');
  }

  function preview() {
    setPlan(null);
    setKey('');
    setConfirmation('');
    void run('Reviewing selected records…', async () => {
      setPlan(await api.post<Plan>('/api/factory-reset/preview', { categories: selected }));
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !plan?.can_reset || !/^[A-Za-z0-9_-]{43}$/.test(key) || confirmation !== confirmationText) return;
    if (!window.confirm('Reset the selected academic website records after making a verified backup? The owner account will be retained.')) return;
    const body = { plan_id: plan.plan_id, key, confirmation };
    setKey('');
    void run('Authorizing reset…', async () => {
      try {
        await api.post('/api/factory-reset/execute', body);
        setProgress(newProgress);
        setPlan(null);
        setConfirmation('');
      } finally {
        setCheckProgress(value => value + 1);
      }
    });
  }

  return <div>
    <h1>Factory reset</h1>
    <p className="muted">Choose what to reset on the academic website. Your owner administrator account is retained.</p>
    {options.length > 0 && <section className="card">
      <h2>Reset options</h2>
      <p>Student records and login accounts are separate choices.</p>
      <div className="row-actions">
        <button className="secondary" disabled={busy} onClick={() => change(options.map(item => item.id))}>Select all data</button>
        <button className="secondary" disabled={busy} onClick={() => change([])}>Clear selection</button>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(260px,1fr))', gap: 12 }}>
        {options.map(item => <label key={item.id} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <input type="checkbox" style={{ width: 'auto' }} checked={selected.includes(item.id)} disabled={busy}
            onChange={event => change(event.target.checked ? [...selected, item.id] : selected.filter(id => id !== item.id))} />
          {item.label}
        </label>)}
      </div>
      <p>Uploads and backups are retained privately. This reset only applies to the academic website.</p>
      <button disabled={busy || !selected.length} onClick={preview}>Preview selected reset</button>
    </section>}
    {plan && <section className="card">
      <h2>Review affected records</h2>
      <table>
        <thead><tr><th>Record category</th><th>Records to remove</th></tr></thead>
        <tbody>{Object.entries(plan.counts).map(([name, count]) => <tr key={name}><td>{name.replaceAll('_', ' ')}</td><td>{count}</td></tr>)}</tbody>
      </table>
      <p>{plan.detached_references} optional links will be cleared. All signed-in sessions will be revoked after a successful reset.</p>
      {plan.required_options.length > 0 && <div role="alert">
        <p>Include these dependent options to continue.</p>
        <ul>{plan.required_options.map(item => <li key={item.id}>{item.label}</li>)}</ul>
        <button className="secondary" disabled={busy}
          onClick={() => change([...new Set([...selected, ...plan.required_options.map(item => item.id)])])}>Include required options and review again</button>
      </div>}
      {plan.blocked_tables.length > 0 && <p className="error">Some retained records still reference this selection. Choose their categories and preview again ({plan.blocked_tables.join(', ')}).</p>}
      {plan.can_reset && <form onSubmit={submit}>
        <p>The website verifies a private backup before it removes any selected records.</p>
        <label>Website reset key
          <input type="password" autoComplete="off" spellCheck={false} minLength={43} maxLength={43}
            value={key} required disabled={busy} onChange={event => setKey(event.target.value)} />
        </label>
        <label>Type {confirmationText}
          <input value={confirmation} required disabled={busy} onChange={event => setConfirmation(event.target.value)} />
        </label>
        <button className="danger" disabled={busy || confirmation !== confirmationText || !/^[A-Za-z0-9_-]{43}$/.test(key)}>Reset selected records</button>
      </form>}
    </section>}
    {pending && <TaskProgress label={pending} />}
    {progress?.running && <TaskProgress label={progress.phase} value={progress.step} max={progress.total} />}
    {progress && !progress.running && (progress.step > 0 || progress.failed) &&
      <p className={progress.failed ? 'error' : undefined} role={progress.failed ? 'alert' : 'status'}>{progress.phase}</p>}
    {progressError && <p role="status">{progressError}</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
