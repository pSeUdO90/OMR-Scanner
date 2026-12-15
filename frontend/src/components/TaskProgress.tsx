import { useState } from "react";
import { api, type UploadProgress } from "../api";

export function useUpload() {
  const [progress, setProgress] = useState<UploadProgress | null>(null);

  async function send<T = unknown>(path: string, body: FormData, method: "POST" | "PUT" = "POST") {
    try {
      return await api.upload<T>(path, body, setProgress, method);
    } finally {
      setProgress(null);
    }
  }

  return { progress, send };
}

export function TaskProgress({ label, value, max = 100 }: { label: string; value?: number; max?: number }) {
  return (
    <div className="task-progress">
      <div role="status">{label}</div>
      <progress aria-label={label} value={value} max={max} />
    </div>
  );
}

export function UploadBar({ progress, label, processing }: { progress: UploadProgress | null; label: string; processing: string }) {
  if (!progress) return null;
  if (progress.processing) return <TaskProgress label={processing} />;
  const percent = progress.percent;
  return <TaskProgress label={percent === undefined ? `${label}…` : `${label}… ${percent}%`} value={percent} />;
}
