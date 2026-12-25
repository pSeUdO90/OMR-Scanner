import { api, getToken, newProgressId } from "../api";

export type AiResult = { answers?: number[]; solution?: string; terms?: string[] };
export type CursorJob = { job_id: string; status: string; result?: AiResult; error?: string; agent_url?: string | null; applied?: boolean };
export type AiAction = "answer" | "solution" | "key_solution";
export type AiProvider = "chatgpt" | "claude" | "cursor" | "third_party";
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
    onProgress(job.agent_url ? "Cursor is " + phase + "…" : "Waiting for the AI response…");
    await new Promise<void>(resolve => {
      const done = () => { clearTimeout(timer); signal.removeEventListener("abort", done); resolve(); };
      const timer = window.setTimeout(done, 4000);
      signal.addEventListener("abort", done, { once: true });
    });
    if (signal.aborted) break;
    job = await api.get<CursorJob>(endpoint + "/jobs/" + job.job_id);
  }
  throw new Error("Progress checking stopped. Resume the request to check the same AI job.");
}

export async function requestAssistance(body: Record<string, unknown>, storageKey: string,
                                        onProgress: (label: string) => void, onJob: (job: CursorJob) => void,
                                        signal: AbortSignal, draft?: Record<string, unknown>): Promise<AiResult> {
  const previous = pendingAssistance(storageKey);
  const requestId = previous && JSON.stringify(previous.body) === JSON.stringify(body) ? previous.requestId : newProgressId();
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

export type BulkResult = Partial<CursorJob> & {
  id: number; status: string; reason?: string; prompt?: string; options?: string[];
};

export function applyAssistance(jobId: string) {
  return api.post(endpoint + "/jobs/" + jobId + "/apply", {});
}

export async function requestBulkAssistance(body: Record<string, unknown>, storageKey: string,
                                            onProgress: (label: string, completed: number, total: number) => void, signal: AbortSignal) {
  const previous = pendingAssistance(storageKey);
  const requestId = previous && JSON.stringify(previous.body) === JSON.stringify(body) ? previous.requestId : newProgressId();
  remember(storageKey, { requestId, body });
  // One provider request per question gives meaningful progress and avoids holding an HTTP request for the entire page.
  const ids = body.ids as number[];
  const results: BulkResult[] = [];
  const token = getToken();
  let retryNeeded = false;
  for (let i = 0; i < ids.length; i++) {
    if (signal.aborted || token !== getToken()) throw new Error("Progress checking stopped. Reopen Question Bank to continue.");
    const label = "Question " + (i + 1) + " of " + ids.length;
    onProgress(label + " · Requesting AI suggestion…", i, ids.length);
    let item: BulkResult | undefined;
    try {
      const response = await api.post<{ results: BulkResult[] }>(endpoint + "/bulk", { ...body, ids: [ids[i]], request_id: requestId });
      item = response.results[0];
      if (item.job_id && !terminalStates.includes(item.status)) {
        await waitForCursorJob(item as CursorJob, phase => onProgress(label + " · " + phase, i, ids.length), next => Object.assign(item!, next), signal);
      }
      results.push(item);
    } catch (error) {
      if (signal.aborted || token !== getToken()) throw error;
      if (!item || !terminalStates.includes(item.status)) retryNeeded = true;
      results.push({ ...item, id: ids[i], status: "failed", reason: error instanceof Error ? error.message : "AI request failed." });
    }
    onProgress(label + " · Request checked", i + 1, ids.length);
  }
  if (!retryNeeded) remember(storageKey);
  return { results };
}
