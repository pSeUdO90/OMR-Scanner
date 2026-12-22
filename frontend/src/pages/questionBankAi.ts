import { api } from "../api";

export type AiResult = { answers?: number[]; solution?: string; terms?: string[] };
export type CursorJob = { job_id: string; status: string; result?: AiResult; error?: string; agent_url: string };
export type PendingAssistance = { requestId: string; body: Record<string, unknown>; draft?: Record<string, unknown> };
const endpoint = "/api/question-bank/assist";
const terminalStates = ["FINISHED", "ERROR", "CANCELLED", "EXPIRED"];

export function pendingAssistance(key: string): PendingAssistance | undefined {
  try {
    const pending = JSON.parse(sessionStorage.getItem(key) || "null");
    if (pending && typeof pending.requestId === "string" && pending.body && typeof pending.body === "object") return pending;
  } catch { /* A browser may disable session storage. Assistance still works. */ }
}

function remember(key: string, value?: PendingAssistance) {
  try {
    if (value) sessionStorage.setItem(key, JSON.stringify(value));
    else sessionStorage.removeItem(key);
  } catch { /* Job persistence on the server still prevents duplicate submission. */ }
}

export async function waitForCursorJob(initial: CursorJob, onProgress: (label: string) => void,
                                       onJob: (job: CursorJob) => void, signal: AbortSignal): Promise<AiResult> {
  let job = initial;
  while (!signal.aborted) {
    onJob(job);
    if (job.status === "FINISHED" && job.result) return job.result;
    if (terminalStates.includes(job.status)) throw new Error(job.error || "Cursor did not return a result.");
    const phase = job.status === "RUNNING" ? "solving the question" :
      job.status === "WAITING_FOR_BACKGROUND_WORK" ? "waiting for background work" : "starting the agent";
    onProgress("Cursor is " + phase + "…");
    await new Promise<void>(resolve => {
      const done = () => { clearTimeout(timer); signal.removeEventListener("abort", done); resolve(); };
      const timer = window.setTimeout(done, 4000);
      signal.addEventListener("abort", done, { once: true });
    });
    if (signal.aborted) break;
    job = await api.get<CursorJob>(endpoint + "/jobs/" + job.job_id);
  }
  throw new Error("Progress checking stopped. Resume the request to check the same Cursor job.");
}

export async function requestAssistance(body: Record<string, unknown>, storageKey: string,
                                        onProgress: (label: string) => void, onJob: (job: CursorJob) => void,
                                        signal: AbortSignal, draft?: Record<string, unknown>): Promise<AiResult> {
  const previous = pendingAssistance(storageKey);
  const requestId = previous && JSON.stringify(previous.body) === JSON.stringify(body) ? previous.requestId : crypto.randomUUID();
  const isCursor = (body.details as { ai_provider?: string } | undefined)?.ai_provider === "cursor";
  const images = (body.details as { images?: Record<string, string> } | undefined)?.images ?? {};
  if (isCursor && Object.keys(images).filter(slot => slot !== "explanation").length > 5) {
    throw new Error("Cursor supports up to five question and option images per request. Reduce the image count before sending.");
  }
  if (isCursor) remember(storageKey, { requestId, body, draft });
  let job: CursorJob | undefined;
  try {
    const response = await api.post<AiResult | CursorJob>(endpoint, { ...body, request_id: requestId });
    if (!("job_id" in response)) {
      remember(storageKey);
      return response;
    }
    job = response;
    const result = await waitForCursorJob(job, onProgress, next => { job = next; onJob(next); }, signal);
    remember(storageKey);
    return result;
  } catch (error) {
    if (job && terminalStates.includes(job.status)) remember(storageKey);
    throw error;
  }
}

export async function cancelCursorJob(jobId: string) {
  return api.post<CursorJob>(endpoint + "/jobs/" + jobId + "/cancel", {});
}

type BulkResult = { id: number; status: string; job_id?: string; reason?: string };

export async function requestBulkAssistance(body: Record<string, unknown>, storageKey: string,
                                            onProgress: (label: string) => void, signal: AbortSignal) {
  const previous = pendingAssistance(storageKey);
  const requestId = previous && JSON.stringify(previous.body) === JSON.stringify(body) ? previous.requestId : crypto.randomUUID();
  remember(storageKey, { requestId, body });
  const response = await api.post<{ results: BulkResult[] }>(endpoint + "/bulk", { ...body, request_id: requestId });
  let retryNeeded = false;
  for (let i = 0; i < response.results.length; i++) {
    const item = response.results[i];
    if (!item.job_id) continue;
    let job: CursorJob | undefined;
    try {
      job = await api.get<CursorJob>(endpoint + "/jobs/" + item.job_id);
      await waitForCursorJob(job, label => onProgress("Question " + (i + 1) + "/" + response.results.length + " — " + label), next => { job = next; }, signal);
      await api.post(endpoint + "/jobs/" + item.job_id + "/apply", {});
      item.status = "updated";
    } catch (error) {
      if (signal.aborted) throw error;
      item.status = "failed";
      item.reason = error instanceof Error ? error.message : "Cursor job failed.";
      if (!job || !terminalStates.includes(job.status) ||
          (job.status === "FINISHED" && !item.reason.startsWith("The question changed"))) retryNeeded = true;
    }
  }
  if (!retryNeeded) remember(storageKey);
  return response;
}
