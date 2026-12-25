import { useSyncExternalStore, useState } from 'react';
import { api, type UploadProgress } from '../api';
import { taskProgress } from '../taskProgress';

export default function GlobalTaskProgress() {
  const active = useSyncExternalStore(taskProgress.subscribe, taskProgress.snapshot, () => 0);
  if (!active) return null;
  return <div className="global-task-progress no-print" role="status" aria-live="polite">
    <progress aria-label="Tasks in progress" />
    <span>{active === 1 ? 'Working…' : `${active} tasks in progress…`}</span>
  </div>;
}

export function useUpload() {
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  async function send<T = unknown>(path: string, body: FormData, method: 'POST' | 'PUT' = 'POST') {
    try { return await api.upload<T>(path, body, setProgress, method); } finally { setProgress(null); }
  }
  return { progress, send };
}
export function TaskProgress({ label, value, max = 100 }: { label: string; value?: number; max?: number }) {
  return <div className="task-progress"><div role="status">{label}</div><progress aria-label={label} value={value} max={max}/></div>;
}
export function UploadBar({ progress, label, processing }: { progress: UploadProgress | null; label: string; processing: string }) {
  if (!progress) return null;
  return <TaskProgress label={progress.processing ? processing : progress.percent === undefined ? `${label}…` : `${label}… ${progress.percent}%`} value={progress.processing ? undefined : progress.percent}/>;
}
