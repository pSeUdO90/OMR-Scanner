import type { DataBlock } from "./blockKinds";
import { showToast } from "./components/ToastProvider";
import {createReadCache} from './readCache';
import {taskProgress} from './taskProgress';
const reads=createReadCache();

export type { DataBlock };
export { BLOCK_KINDS, FIELD_TARGETS } from "./blockKinds";

const TOKEN_KEY = "omr_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token: string) {
  if(token!==getToken())reads.clear();
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
    document.cookie = `omr_token=${encodeURIComponent(token)}; path=/; SameSite=Lax${typeof location !== "undefined" && location.protocol === "https:" ? "; Secure" : ""}`;
  } else {
    localStorage.removeItem(TOKEN_KEY);
    document.cookie = "omr_token=; path=/; max-age=0; SameSite=Lax";
  }
}

export function clearToken() {
  reads.clear();
  localStorage.removeItem(TOKEN_KEY);
  document.cookie = "omr_token=; path=/; max-age=0; SameSite=Lax";
}

export function authFileUrl(path: string) {
  const token = getToken();
  if (!token) return path;
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}token=${encodeURIComponent(token)}`;
}

let unauthorizedHandler: (() => void) | null = null;
const responseTokens = new WeakMap<object, string>();
function sessionFetch(path: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const token = getToken();
  const mutation=Boolean(init?.method && !['GET','HEAD'].includes(init.method));
  if(mutation)reads.clear();
  const finish = taskProgress.begin();
  return fetch(path, init).then(response => {
    if(mutation)reads.clear();responseTokens.set(response, token);
    finish();
    return response;
  }, error => { finish(); throw error; });
}

/** Lets the auth context drop the signed-in user when the server rejects a token. */
export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}

const json = async <T,>(res: Pick<Response, "text" | "status" | "url" | "ok" | "statusText">): Promise<T> => {
  const finish = taskProgress.begin();
  let text: string;
  try { text = await res.text(); } finally { finish(); }
  let data: unknown = text;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = text;
  }
  if (responseTokens.has(res) && responseTokens.get(res) !== getToken()) {
    throw new Error('Your session changed. Open this screen again.');
  }
  if (res.status === 401 && !res.url.includes("/api/auth/login") && (!responseTokens.has(res) || responseTokens.get(res) === getToken())) {
    clearToken();
    unauthorizedHandler?.();
  }
  if (!res.ok) {
    const detail = typeof data === "object" && data && "detail" in data ? (data as { detail: unknown }).detail : null;
    const message = typeof detail === "string" ? detail : text || res.statusText;
    if (!res.url.includes("/api/settings/folders")) {
      showToast("error", message);
    }
    throw new Error(message);
  }
  return data as T;
};

const skipSuccessToast = (path: string) =>
  path.startsWith('/api/backup-restore/') || path === '/api/factory-reset/execute' ||
  path.includes("/api/auth/login") ||
  path.includes("/api/auth/logout") ||
  path.includes("/api/auth/me") ||
  path.endsWith("/sheets/scan") ||
  path.endsWith("/sheets/scanners") ||
  path.includes("/import/preview");

const toastSuccess = (path: string, fallback: string, data?: unknown) => {
  if (skipSuccessToast(path)) return;
  if (path.includes("/reset-password")) {
    const password =
      typeof data === "object" && data && "password" in data
        ? String((data as { password: unknown }).password || "")
        : "";
    showToast("ok", password ? `Temporary password: ${password}` : "Password reset");
    return;
  }
  if (path.includes("/auth/password")) {
    showToast("ok", "Password updated");
    return;
  }
  showToast("ok", fallback);
};

const headersFor = (body?: unknown) => {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !(body instanceof FormData)) headers["Content-Type"] = "application/json";
  return headers;
};

export type UploadProgress = { percent?: number; processing: boolean };
export type SheetProgress = { completed: number; total: number };
type EvaluationResult = { evaluated: number; errors: { sheet_id: number; error: string }[] };

function upload<T>(path: string, body: FormData | object, onProgress: (progress: UploadProgress) => void, method: "POST" | "PUT" = "POST") {
  // The hosted relay encapsulates multipart bodies and polls queued responses
  // through window.fetch. XHR bypasses that transport and PHP consumes the form.
  if (typeof location !== "undefined" && location.hostname === "academic.jeeneetprep.in") {
    onProgress({ processing: true });
    return sessionFetch(path, {
      method,
      headers: headersFor(body),
      body: body instanceof FormData ? body : JSON.stringify(body),
    }).then(json<T>).then((data) => {
      toastSuccess(path, "Task completed", data);
      return data;
    });
  }
  return new Promise<T>((resolve, reject) => {
    const finish = taskProgress.begin();
    const token = getToken();
    const request = new XMLHttpRequest();
    request.upload.onprogress = ({ lengthComputable, loaded, total }) => {
      onProgress({ processing: false, percent: lengthComputable && total > 0 ? Math.min(99, Math.floor(loaded / total * 100)) : undefined });
    };
    request.upload.onload = () => onProgress({ processing: true });
    request.onload = () => {
      finish();
      reads.clear();
      const response = {
        text: async () => request.responseText,
        status: request.status,
        statusText: request.statusText,
        ok: request.status >= 200 && request.status < 300,
        url: request.responseURL || path,
      };
      responseTokens.set(response, token);
      json<T>(response).then((data) => {
        toastSuccess(path, "Task completed", data);
        return data;
      }).then(resolve, reject);
    };
    request.onerror = () => { finish(); reject(new Error("Upload failed. Check your connection and try again.")); };
    request.onabort = () => { finish(); reject(new Error("Upload cancelled.")); };
    request.open(method, path);
    reads.clear();
    for (const [name, value] of Object.entries(headersFor(body))) request.setRequestHeader(name, value);
    onProgress({ processing: false });
    request.send(body instanceof FormData ? body : JSON.stringify(body));
  });
}

// Unlike randomUUID(), getRandomValues() also works on the app's plain HTTP LAN addresses.
export function newProgressId() {
  const hex = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

async function evaluateSheets(examId: number, ids: number[], onProgress: (progress: SheetProgress) => void, stopWatching?: AbortSignal) {
  const id = newProgressId();
  const path = `/api/exams/${examId}/evaluate`;
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout>;
  const stop = () => {
    controller.abort();
    clearTimeout(timer);
  };
  const poll = async () => {
    try {
      const response = await sessionFetch(`${path}/progress/${id}`, { headers: headersFor(), signal: controller.signal, cache: "no-store" });
      if (response.ok) {
        const progress: SheetProgress | null = await response.json();
        if (progress && !controller.signal.aborted) onProgress(progress);
      } else if (response.status < 500) {
        // For older servers or revoked access, leave the original evaluation request in charge.
        stop();
      }
    } catch {
      // A missed progress poll does not mean that scoring has failed.
    } finally {
      if (!controller.signal.aborted) timer = setTimeout(poll, 500);
    }
  };
  stopWatching?.addEventListener("abort", stop, { once: true });
  if (!stopWatching?.aborted) timer = setTimeout(poll, 350);
  try {
    return await api.post<EvaluationResult>(`${path}?progress_id=${id}`, { ids });
  } finally {
    stop();
    stopWatching?.removeEventListener("abort", stop);
  }
}

export const api = {
  upload,
  evaluateSheets,
  get: <T = unknown,>(path: string) => {
    const reference=/^\/api\/(subjects|classes|layouts|curricula|syllabus\/curricula|exam-templates|students\/options|academic-master)(?:[?\/]|$)/.test(path);
    const transient=/progress|\/job|activity/.test(path);
    const load=()=>sessionFetch(path, {headers:headersFor()}).then(json<T>);
    return transient?load():reads.read(getToken(),path,reference?30000:0,load);
  },
  postPdf: async (path: string, body: object, signal?: AbortSignal): Promise<Blob> => {
    const res = await sessionFetch(path, {
      method: "POST",
      headers: { ...headersFor(body), Accept: "application/pdf" },
      body: JSON.stringify(body),
      signal,
    });
    if (!res.ok) await json(res);
    const pdf = await res.blob();
    if (pdf.type !== "application/pdf" || !pdf.size) throw new Error("The server did not return a PDF.");
    return pdf;
  },
  post: <T = unknown,>(path: string, body?: unknown) =>
    sessionFetch(path, {
      method: "POST",
      headers: headersFor(body),
      body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
    }).then(json<T>).then((data) => {
      toastSuccess(path, "Task completed", data);
      return data;
    }),
  put: <T = unknown,>(path: string, body: unknown) =>
    sessionFetch(path, {
      method: "PUT",
      headers: headersFor(body),
      body: body instanceof FormData ? body : JSON.stringify(body),
    }).then(json<T>).then((data) => {
      toastSuccess(path, "Task completed", data);
      return data;
    }),
  del: <T = unknown,>(path: string) =>
    sessionFetch(path, { method: "DELETE", headers: headersFor() }).then(json<T>).then((data) => {
      toastSuccess(path, "Task completed", data);
      return data;
    }),
};

export type Student = {
  email?: string;
  id: number;
  roll_no: string;
  name: string;
  gender: string;
  class_name: string;
  section: string;
  session: string;
};

export type Subject = { id: number; name: string; code: string };

export type StudentOptions = {
  classes: string[];
  sections: string[];
  batches: string[];
  by_class?:Record<string,{sections:string[];batches?:string[]}>;
};

export type StudentImportPreview = {
  existing: (Omit<Student, "id"> & { id: number; current_name: string })[];
  new: Omit<Student, "id">[];
  total: number;
};

export type StudentImportResult = { created: number; updated: number; skipped: number; total: number };

export type AppSettings = {
  processed_images_dir: string;
  resolved_dir: string;
  default_dir: string;
  tabs: { key: string; label: string }[];
  actions: string[];
  roles: string[];
  role_permissions: Record<string, Record<string, string[]>>;
  has_custom_logo: boolean;
  logo_url: string;
};

export type FolderListing = { path: string; parent: string | null; dirs: string[] };

export type AnalysisField = {
  key: string;
  label: string;
  class?: string;
  detected: boolean;
  detail: string;
  value: string;
  mappable: boolean;
  region?: { x0: number; y0: number; x1: number; y1: number } | null;
};

export type Layout = {
  id: number;
  slug: string;
  name: string;
  description: string;
  total_questions: number;
  options: string;
  is_builtin?: boolean;
  is_studio?: boolean;
  is_pdf_import?: boolean;
  is_finalized?: boolean;
  in_use?: boolean;
  sample_rev?: number;
  has_sample?: boolean;
  studio_config?: Record<string, unknown>;
  studio_geometry?: Record<string, unknown>;
  studio_blocks?: unknown[];
  field_map?: Record<string, string>;
  blocks?: DataBlock[];
  analysis?: AnalysisField[];
  preview?: { default_maps: { subject: string; start_q: number; end_q: number }[] };
};

export type TaggingStatusRow = {
  teacher_id: number;
  teacher_name: string;
  subject: string;
  total: number;
  tagged: number;
  status: string;
};

export type Exam = {
  teacher_ids?: number[];
  tagging_status?: TaggingStatusRow[];
  syllabus_id?: number | null;
  id: number;
  name: string;
  exam_date: string;
  exam_type: string;
  duration_minutes: number;
  marking_scheme?: "standard" | "iit_jee_adv";
  marking_sections?: {
    start_q: number;
    end_q: number;
    kind: "single" | "multiple" | "numeric" | "match";
    correct_marks?: number | null;
    wrong_marks?: number | null;
  }[];
  correct_marks: number;
  wrong_marks: number;
  unattempted_marks: number;
  layout_id: number;
  layout_name: string;
  total_questions?: number;
  options?: string;
  status: string;
  subject_maps: { id: number; subject_id: number; start_q: number; end_q: number; subject_name: string }[];
  answer_key: Record<string, string>;
  sheet_count: number;
  evaluated_count: number;
  has_sample?: boolean;
  test_id?: string;
  test_no?: string;
  class_name?: string;
  class_names?: string[];
  section?: string;
  batch?: string;
  grace_questions?: number[];
  field_map?: Record<string, string>;
  analysis?: AnalysisField[];
};
