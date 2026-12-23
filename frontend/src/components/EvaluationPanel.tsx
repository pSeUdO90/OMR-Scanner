import ExamTaggingStatus from "./ExamTaggingStatus";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, Exam, Student } from "../api";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "./BulkSelect";
import { useConfirm } from "./ConfirmProvider";
import { TaskProgress, UploadBar, useUpload } from "./TaskProgress";

type Sheet = {
  id: number;
  exam_id?: number;
  filename: string;
  status: string;
  detected_roll: string;
  student_name: string;
  student_id?: number | null;
  raw_score: number;
  max_score: number;
  right_count: number;
  wrong_count: number;
  left_count: number;
  error_message: string;
  has_overlay?: boolean;
  numeric_responses?: Record<string, string>;
  needs_numeric?: boolean;
};

type ScannerDevice = { id: string; name: string };
type EvaluationBar = { at: "main" | "review" | "dialog"; total: number; completed?: number; refreshing?: boolean };
type QuestionKind = NonNullable<Exam["marking_sections"]>[number]["kind"];
const multiOptions = ["A", "B", "C", "D"];
const kindLabels: Record<QuestionKind, string> = { single: "Single", multiple: "Multiple", numeric: "Numeric", match: "Match" };
const emptyAnswers: Record<string, string> = {};
const emptyQuestions: number[] = [];

function isDecimal(value: string) {
  return value.length <= 40 && /^[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$/.test(value);
}

function integerAtScale(value: string, scale: number) {
  const [whole, fraction = ""] = value.replace(/^[+-]/, "").split(".");
  const magnitude = BigInt(whole + fraction.padEnd(scale, "0"));
  return value.startsWith("-") ? -magnitude : magnitude;
}

function canonicalAnswer(value: string, kind: QuestionKind, options: string[]) {
  const answer = value.trim().toUpperCase();
  if (answer === "GG") return answer;
  if (kind === "numeric") {
    const bounds = answer.split(":").map((part) => part.trim());
    if (bounds.length > 2 || !bounds.every(isDecimal)) return null;
    if (bounds.length === 2) {
      const scale = Math.max(...bounds.map((bound) => (bound.split(".")[1] || "").length));
      if (integerAtScale(bounds[0], scale) > integerAtScale(bounds[1], scale)) return null;
    }
    return bounds.join(":");
  }
  if (kind === "multiple") {
    const selected = new Set(answer);
    if (!selected.size || selected.size !== answer.length || [...selected].some((option) => !multiOptions.includes(option))) return null;
    return multiOptions.filter((option) => selected.has(option)).join("");
  }
  return options.includes(answer) ? answer : null;
}

function validateKey(
  answers: Record<string, string>,
  kinds: (QuestionKind | undefined)[],
  options: string[],
  grace: Set<number>,
) {
  const payload: Record<string, string> = {};
  const invalid: number[] = [];
  const missing: number[] = [];
  kinds.forEach((kind, index) => {
    const q = index + 1;
    const answer = answers[q]?.trim();
    if (answer && kind) {
      const canonical = canonicalAnswer(answer, kind, options);
      if (canonical !== null) payload[q] = canonical;
      else invalid.push(q);
    } else if (!grace.has(q)) missing.push(q);
  });
  return { payload, invalid, missing, complete: kinds.length > 0 && !invalid.length && !missing.length };
}

function isScoredMatch(sheet: Sheet) {
  return sheet.status === "evaluated" && sheet.student_id != null;
}

function reviewIssue(sheet: Sheet, duplicates: Sheet[], needsNumeric: boolean) {
  const reason = sheet.error_message;
  if (needsNumeric) {
    return {
      label: "Numeric responses required",
      next: "Read the source scan and enter each numeric response or confirm it is blank before evaluation.",
      canAssign: false,
    };
  }
  if (duplicates.length && isScoredMatch(sheet)) {
    return {
      label: "Duplicate student",
      next: "Compare the scans. Keep the correct one and delete any extra copy, or correct the assignment if it belongs to a different student.",
      canAssign: true,
    };
  }
  if (/wrong bubbles|orientation|alignment|straighten/i.test(reason)) {
    return {
      label: "Alignment or orientation",
      next: "Check that the page is upright, uncropped, and uses the exam’s layout. Upload a corrected scan and delete this copy if the problem persists.",
      canAssign: false,
    };
  }
  if (sheet.status === "error") {
    return {
      label: "Scan could not be read",
      next: "Inspect the source and retry. If it still fails, upload a clearer scan and delete this copy.",
      canAssign: false,
    };
  }
  if (sheet.status === "uploaded") {
    return { label: "Awaiting evaluation", next: "Evaluate the scan to read its marks and generate an overlay.", canAssign: false };
  }
  const label = /roll mismatch/i.test(reason) ? "Roll conflict"
    : !sheet.detected_roll || sheet.detected_roll.includes("?") ? "Unreadable roll"
    : "Student match needs review";
  const canAssign = sheet.max_score > 0;
  return {
    label,
    next: !canAssign ? "Evaluate the scan to get an overlay before confirming the student."
      : sheet.has_overlay ? "Compare the source roll with the marked bubbles and confirm the student only if you can verify their identity."
      : "Verify the roll against the source scan before confirming the student. Retry to generate an overlay if needed.",
    canAssign,
  };
}

function ScanImage({ title, url }: { title: string; url?: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <figure style={{ margin: 0, minWidth: 0 }}>
      <figcaption style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "0.5rem", marginBottom: "0.5rem" }}>
        <strong>{title}</strong>
        {url && <a href={url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${title.toLowerCase()} full size`}>Open full size</a>}
      </figcaption>
      {url && !failed
        ? <img className="sheet-modal-img" src={url} alt={title} onError={() => setFailed(true)} />
        : <p className="muted">{url ? "This image could not be displayed." : "No detection overlay is available for this scan yet."}</p>}
    </figure>
  );
}

function ScanDialog({
  filename, onClose, children,
}: {
  filename: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    if (node && !node.open) node.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="sheet-modal-card"
      style={{ width: "min(1100px, calc(100% - 2rem))" }}
      aria-label={`Review ${filename}`}
      onClose={onClose}
    >
      <div className="sheet-modal-bar">
        <strong>{filename}</strong>
        <button type="button" className="secondary" onClick={() => dialog.current?.close()}>Close</button>
      </div>
      {children}
    </dialog>
  );
}

function FileNameCell({
  sheet,
  onView,
}: {
  sheet: Sheet;
  onView: (sheet: Sheet) => void;
}) {
  return (
    <td className="file-cell">
      <span>{sheet.filename}</span>
      <button
        type="button"
        className="icon-btn"
        title="Review scan"
        aria-label={`Review ${sheet.filename}`}
        onClick={() => onView(sheet)}
      >
        <img src="/view.png" alt="" width={22} height={22} />
      </button>
    </td>
  );
}

export default function EvaluationPanel({
  exam,
  sheets,
  keyString,
  setKeyString,
  onReload,
}: {
  exam: Exam;
  sheets: Sheet[];
  keyString: string;
  setKeyString: (value: string) => void;
  onReload: () => void | Promise<void>;
}) {
  const [processRows, setProcessRows] = useState<{ id: number; filename: string; status: string; detail: string }[]>([]);
  const [processing, setProcessing] = useState(false);
  const sheetUpload = useUpload();
  const keyUpload = useUpload();
  const [scanning, setScanning] = useState(false);
  const [loadingScanners, setLoadingScanners] = useState(false);
  const [scannerDevices, setScannerDevices] = useState<ScannerDevice[] | null>(null);
  const [scannerId, setScannerId] = useState("");
  const [blackAndWhite, setBlackAndWhite] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluationBar | null>(null);
  const evaluationWatch = useRef<AbortController | null>(null);
  const [keySaves, setKeySaves] = useState(0);
  const [savingGrace, setSavingGrace] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [savingAssignment, setSavingAssignment] = useState(false);
  const [savingNumeric, setSavingNumeric] = useState(false);
  const busy = processing || Boolean(sheetUpload.progress || keyUpload.progress || evaluation)
    || loadingScanners || scanning || resetting || savingAssignment || savingGrace || savingNumeric || keySaves > 0;
  const localScanner = /^Win/i.test(navigator.platform) && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const keyRef = useRef<HTMLInputElement>(null);
  const scanRef = useRef<HTMLInputElement>(null);
  const id = exam.id;
  const total = exam.total_questions || 40;
  const [savedAnswers, setSavedAnswers] = useState(exam.answer_key || emptyAnswers);
  const [savedGrace, setSavedGrace] = useState(exam.grace_questions || emptyQuestions);
  const [keyDraft, setKeyDraft] = useState<Record<string, string>>({});
  const [autoSaveKey, setAutoSaveKey] = useState(false);
  const [graceText, setGraceText] = useState((exam.grace_questions || []).join(", "));
  const [students, setStudents] = useState<Student[]>([]);
  const [assignStudentId, setAssignStudentId] = useState(0);
  const [viewSheetId, setViewSheetId] = useState<number | null>(null);
  const [numericDraft, setNumericDraft] = useState<Record<string, string>>({});
  const [previewVersion, setPreviewVersion] = useState(0);
  const [selectedMatched, setSelectedMatched] = useState<Set<number>>(new Set());
  const [selectedReview, setSelectedReview] = useState<Set<number>>(new Set());
  const confirm = useConfirm();
  const keySaveInFlight = useRef(false);

  useEffect(() => {
    setSavedAnswers(exam.answer_key || emptyAnswers);
  }, [exam.id, exam.answer_key]);

  useEffect(() => {
    setSavedGrace(exam.grace_questions || emptyQuestions);
    setGraceText((exam.grace_questions || []).join(", "));
  }, [exam.id, exam.grace_questions]);

  useEffect(() => {
    api.get<Student[]>("/api/students").then(setStudents).catch(() => {
      // The client handles permission errors; scan inspection still works.
    });
  }, []);

  useEffect(() => {
    setViewSheetId(null);
    setNumericDraft({});
    setKeyDraft({});
    setAutoSaveKey(false);
    setSelectedMatched(new Set());
    setSelectedReview(new Set());
    setProcessRows([]);
  }, [id]);

  useEffect(() => () => evaluationWatch.current?.abort(), [id]);

  const groups = useMemo(() => {
    const allQuestions = Array.from({ length: total }, (_, i) => i + 1);
    const subjectGroups = (exam.subject_maps || []).map((map) => ({
      id: map.id,
      title: map.subject_name,
      questions: allQuestions.filter((q) => q >= map.start_q && q <= map.end_q),
    }));
    const covered = new Set(subjectGroups.flatMap((group) => group.questions));
    const otherQuestions = allQuestions.filter((q) => !covered.has(q));
    return otherQuestions.length
      ? [...subjectGroups, { id: "other", title: subjectGroups.length ? "Other questions" : "All questions", questions: otherQuestions }]
      : subjectGroups;
  }, [exam.subject_maps, total]);

  const studentOptions = useMemo(
    () =>
      students.map((st) => (
        <option key={st.id} value={st.id}>
          {st.roll_no} — {st.name}
        </option>
      )),
    [students],
  );

  const advanced = exam.marking_scheme === "iit_jee_adv";
  const options = useMemo(() => Array.from((exam.options || "ABCD").toUpperCase()), [exam.options]);
  const questionKinds = useMemo(() => Array.from({ length: total }, (_, i): QuestionKind | undefined => {
    if (!advanced) return "single";
    return exam.marking_sections?.find((section) => i + 1 >= section.start_q && i + 1 <= section.end_q)?.kind;
  }), [advanced, exam.marking_sections, total]);
  const markingConfigured = questionKinds.every((kind) => kind !== undefined);
  const hasNumericQuestions = questionKinds.includes("numeric");
  const graceQuestions = useMemo(() => new Set(savedGrace), [savedGrace]);
  // The API includes GG in grace_questions. Removing GG from the key must not
  // look like a completed question merely because the saved GG is still counted.
  const otherGrace = useMemo(() => new Set(savedGrace.filter((q) => savedAnswers[q] !== "GG")), [savedGrace, savedAnswers]);
  const answers = useMemo(() => ({ ...savedAnswers, ...keyDraft }), [savedAnswers, keyDraft]);
  const keyCheck = useMemo(() => validateKey(answers, questionKinds, options, otherGrace), [answers, questionKinds, options, otherGrace]);
  const changedKeyQuestions = Object.keys(keyDraft).filter((q) => keyDraft[q] !== (savedAnswers[q] || ""));
  const hasNumericKeyEdits = changedKeyQuestions.some((q) => questionKinds[Number(q) - 1] === "numeric");
  const keyComplete = markingConfigured && keyCheck.complete && !changedKeyQuestions.length;
  const keyRequirement = !markingConfigured ? "Configure marking sections for all questions first."
    : keyCheck.complete ? "Save the answer key to continue."
      : "Enter a valid answer or assign grace for every question.";
  const numericQuestions = questionKinds.flatMap((kind, i) => {
    const q = i + 1;
    return kind === "numeric" && !graceQuestions.has(q) && savedAnswers[q] !== "GG" ? [q] : [];
  });
  const hasNumericResponse = (value: string | undefined) => value === "" || (value !== undefined && isDecimal(value.trim()));
  const examSheets = sheets.filter((s) => s.exam_id === undefined || s.exam_id === id);
  const waitingForNumeric = new Set(examSheets.filter((s) => numericQuestions.length > 0
    && (s.needs_numeric || numericQuestions.some((q) => !hasNumericResponse(s.numeric_responses?.[q])))).map((s) => s.id));
  const byStudent = new Map<number, Sheet[]>();
  for (const sheet of examSheets) {
    if (sheet.student_id == null) continue;
    const group = byStudent.get(sheet.student_id);
    if (group) group.push(sheet);
    else byStudent.set(sheet.student_id, [sheet]);
  }
  const duplicateGroup = (sheet: Sheet) => {
    if (sheet.student_id == null) return [];
    const group = byStudent.get(sheet.student_id) || [];
    return group.length > 1 ? group : [];
  };
  const matched = examSheets.filter((s) => isScoredMatch(s) && !duplicateGroup(s).length && !waitingForNumeric.has(s.id));
  const review = examSheets.filter((s) => !isScoredMatch(s) || duplicateGroup(s).length > 0 || waitingForNumeric.has(s.id));
  const retryable = review.filter((s) => !isScoredMatch(s));
  const eligible = retryable.filter((s) => !waitingForNumeric.has(s.id));
  const selectedReviewIds = review.filter((s) => selectedReview.has(s.id)).map((s) => s.id);
  const selectedRetryIds = eligible.filter((s) => selectedReview.has(s.id)).map((s) => s.id);
  const selectedMatchedIds = matched.filter((s) => selectedMatched.has(s.id)).map((s) => s.id);
  const viewSheet = examSheets.find((s) => s.id === viewSheetId);
  const viewGroup = viewSheet ? duplicateGroup(viewSheet) : [];
  const viewNeedsNumeric = !!viewSheet && waitingForNumeric.has(viewSheet.id);
  const viewIssue = viewSheet && (!isScoredMatch(viewSheet) || viewGroup.length || viewNeedsNumeric)
    ? reviewIssue(viewSheet, viewGroup, viewNeedsNumeric)
    : null;
  const previewPath = viewSheet ? `/api/exams/${id}/sheets/${viewSheet.id}/image` : "";
  const incompleteNumeric = numericQuestions.filter((q) => !hasNumericResponse(numericDraft[q]));
  const numericEdited = !!viewSheet && numericQuestions.some((q) => numericDraft[q] !== viewSheet.numeric_responses?.[q]);

  const openReview = (sheet: Sheet) => {
    setErr("");
    setMsg("");
    setAssignStudentId(0);
    setNumericDraft({ ...sheet.numeric_responses });
    setViewSheetId(sheet.id);
  };

  const evaluateSheets = async (requestedIds: number[], at: EvaluationBar["at"] = "main") => {
    const requested = new Set(requestedIds);
    const targetIds = eligible.filter((s) => requested.has(s.id)).map((s) => s.id);
    if (busy || !keyComplete || !targetIds.length) return;
    setErr("");
    setMsg("");
    setEvaluation({ at, total: targetIds.length });
    const watch = new AbortController();
    evaluationWatch.current = watch;
    try {
      const result = await api.evaluateSheets(id, targetIds, ({ completed, total }) => {
        setEvaluation({ at, completed, total });
      }, watch.signal);
      if (watch.signal.aborted) return;
      setEvaluation({ at, completed: targetIds.length, total: targetIds.length, refreshing: true });
      setMsg(`${result.evaluated} of ${targetIds.length} scan(s) read. Review any remaining exceptions below.`);
      if (result.errors.length) {
        setErr(`${result.errors.length} of ${targetIds.length} scan(s) failed. See each scan’s reason in the review queue.`);
      }
      setPreviewVersion((version) => version + 1);
      setSelectedReview((selected) => {
        const remaining = new Set(selected);
        for (const sheetId of targetIds) remaining.delete(sheetId);
        return remaining;
      });
      await onReload();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Evaluation failed");
    } finally {
      evaluationWatch.current = null;
      setEvaluation(null);
    }
  };

  const evaluationBar = (at: EvaluationBar["at"]) => evaluation
    && (evaluation.at === at || (at === "main" && evaluation.at === "dialog" && !viewSheet)) && (
    <TaskProgress
      label={evaluation.refreshing ? "Refreshing scan results…"
        : evaluation.completed === undefined ? "Starting sheet evaluation…"
          : evaluation.completed === evaluation.total ? "Saving evaluation results…"
            : `Evaluating sheets… ${evaluation.completed} of ${evaluation.total} processed`}
      value={evaluation.refreshing || evaluation.completed === evaluation.total ? undefined : evaluation.completed || undefined}
      max={evaluation.total}
    />
  );

  const deleteSelected = async (ids: number[], clearSelection: () => void) => {
    const ok = await confirm({
      title: "Delete sheets",
      message: `Delete ${ids.length} selected scan(s)? This cannot be undone.`,
    });
    if (!ok) return;
    setErr("");
    try {
      await api.post(`/api/exams/${id}/sheets/bulk-delete`, { ids });
      clearSelection();
      await onReload();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not delete the selected scans");
    }
  };

  const assignStudent = async (sheet: Sheet) => {
    if (!assignStudentId || busy) return;
    setErr("");
    setMsg("");
    setSavingAssignment(true);
    try {
      const updated = await api.put<Sheet>(`/api/exams/${id}/sheets/${sheet.id}/assign`, { student_id: assignStudentId });
      setMsg(updated.status === "evaluated"
        ? `Confirmed ${updated.student_name || "student"} for ${sheet.filename}.`
        : updated.error_message || "Assignment saved. This scan still needs evaluation.");
      setAssignStudentId(0);
      await onReload();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not assign sheet");
    } finally {
      setSavingAssignment(false);
    }
  };

  const setNumericResponse = (q: number, value: string | undefined) => {
    setNumericDraft((draft) => {
      const next = { ...draft };
      if (value === undefined) delete next[q];
      else next[q] = value;
      return next;
    });
  };

  const saveNumericResponses = async (sheet: Sheet) => {
    if (busy || !markingConfigured || !numericQuestions.length || incompleteNumeric.length) return;
    setErr("");
    setMsg("");
    setSavingNumeric(true);
    const responses = Object.fromEntries(numericQuestions.map((q) => [String(q), numericDraft[q].trim()]));
    try {
      const updated = await api.put<Sheet>(`/api/exams/${id}/sheets/${sheet.id}/numeric-responses`, { responses });
      setNumericDraft(responses);
      setPreviewVersion((version) => version + 1);
      try {
        await onReload();
        setMsg(updated?.status === "evaluated" ? "Numeric responses saved and the score was updated."
          : "Numeric responses saved. Use the scan’s Evaluate or Retry button to continue.");
      } catch {
        setErr("Numeric responses were saved, but the scan list could not refresh. Reload before evaluating.");
      }
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not save numeric responses");
    } finally {
      setSavingNumeric(false);
    }
  };

  const persistKey = useCallback(async (payload: Record<string, string>) => {
    if (keySaveInFlight.current) return;
    keySaveInFlight.current = true;
    setAutoSaveKey(false);
    setErr("");
    setMsg("");
    setKeySaves((count) => count + 1);
    try {
      const updated = await api.put<Exam>(`/api/exams/${id}/answer-key`, { answer_key: payload });
      const saved = updated.answer_key || payload;
      setSavedAnswers(saved);
      setSavedGrace(updated.grace_questions || emptyQuestions);
      setKeyDraft({});
      setKeyString(Array.from({ length: total }, (_, i) => saved[i + 1] || "").join(""));
      setMsg(`Answer key saved (${Object.keys(saved).length} questions).`);
      await onReload();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not save answer key");
    } finally {
      keySaveInFlight.current = false;
      setKeySaves((count) => count - 1);
    }
  }, [id, onReload, setKeyString, total]);

  useEffect(() => {
    if (busy || !autoSaveKey || !changedKeyQuestions.length || hasNumericKeyEdits
      || !markingConfigured || keyCheck.invalid.length || (advanced && !keyCheck.complete)) return;
    const timer = setTimeout(() => { void persistKey(keyCheck.payload); }, 300);
    return () => clearTimeout(timer);
  }, [advanced, autoSaveKey, busy, changedKeyQuestions.length, hasNumericKeyEdits, keyCheck, markingConfigured, persistKey]);

  const saveKey = () => {
    if (busy) return;
    if (!markingConfigured) {
      setErr("Configure marking sections for all questions before saving the answer key.");
    } else if (keyCheck.invalid.length) {
      setErr(`Check the answer format for ${keyCheck.invalid.map((q) => `Q${q}`).join(", ")}.`);
    } else if (advanced && keyCheck.missing.length) {
      setErr(`Enter an answer or assign grace for ${keyCheck.missing.map((q) => `Q${q}`).join(", ")}.`);
    } else {
      void persistKey(keyCheck.payload);
    }
  };

  const exportKey = () => {
    if (keyCheck.invalid.length) {
      setErr("Correct invalid answer key entries before exporting.");
      return;
    }
    const rows = ["question,answer"];
    for (const [q, answer] of Object.entries(keyCheck.payload)) rows.push(`${q},${answer}`);
    const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(exam.name || "exam").replace(/\s+/g, "-").toLowerCase()}-answer-key.csv`;
    a.click();
    URL.revokeObjectURL(url);
    setErr("");
    setMsg("Answer Key Exported.");
  };

  const selectOption = (question: number, letter: string) => {
    const kind = questionKinds[question - 1];
    const current = answers[question]?.trim().toUpperCase() || "";
    let next = letter;
    if (kind === "multiple") {
      next = letter === "GG" ? (current === "GG" ? "" : "GG")
        : multiOptions.filter((option) => option === letter ? !current.includes(option) : current.includes(option)).join("");
    } else if (kind === "numeric" && current === "GG") {
      next = "";
    }
    setKeyDraft((draft) => ({ ...draft, [question]: next }));
    setAutoSaveKey(kind !== "numeric");
  };

  const loadScanners = async () => {
    if (busy || !keyComplete) return;
    setErr("");
    setMsg("");
    setLoadingScanners(true);
    try {
      const devices = await api.post<ScannerDevice[]>(`/api/exams/${id}/sheets/scanners`, {});
      setScannerDevices(devices);
      setScannerId((current) => devices.find((device) => device.id === current)?.id || (devices.length === 1 ? devices[0].id : ""));
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not list Windows scanners.");
    } finally {
      setLoadingScanners(false);
    }
  };

  const scanFeeder = async () => {
    if (busy || !keyComplete || !scannerId) return;
    setErr("");
    setMsg("");
    setScanning(true);
    try {
      const captured = await api.post<Sheet[]>(`/api/exams/${id}/sheets/scan`, {
        scanner_id: scannerId, black_and_white: blackAndWhite,
      });
      setMsg(`Added ${captured.length} scanned ${captured.length === 1 ? "sheet" : "sheets"} to this exam.`);
      try {
        await onReload();
      } catch {
        setErr("The scanned sheets were saved, but the list could not refresh. Reload the page before scanning again.");
      }
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not scan the feeder stack.");
    } finally {
      setScanning(false);
    }
  };

  return (
    <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <details className="card answer-key-card">
        <summary className="answer-key-toolbar">
          <div className="answer-key-heading">
            <span className="answer-key-toggle" aria-hidden="true" />
            <div>
              <h3>Answer Key</h3>
              <p className="answer-key-marked">{Object.keys(keyCheck.payload).length}/{total} Marked.</p>
              <p className="muted">GG awards full marks as grace, including blank responses. {hasNumericKeyEdits ? "Save Answer Key to apply your changes." : "A complete, saved key is required to evaluate."}</p>
            </div>
          </div>
          <div className="row" style={{ flex: "0 0 auto" }} onClick={(e) => e.stopPropagation()}>
            <input
              ref={keyRef}
              type="file"
              accept="image/*,.txt,.csv"
              hidden
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file || busy) return;
                setErr("");
                setMsg("");
                const data = new FormData();
                data.append("file", file);
                try {
                  const updated = await keyUpload.send<Exam>(`/api/exams/${id}/answer-key/upload`, data);
                  setSavedAnswers(updated.answer_key || emptyAnswers);
                  setSavedGrace(updated.grace_questions || emptyQuestions);
                  setKeyDraft({});
                  const letters = Object.entries(updated.answer_key || {})
                    .sort((a, b) => Number(a[0]) - Number(b[0]))
                    .map(([, v]) => v)
                    .join("");
                  setKeyString(letters);
                  setMsg(`Answer key uploaded (${Object.keys(updated.answer_key || {}).length} questions). GG entries receive full grace marks.`);
                  await onReload();
                } catch (error) {
                  setErr(error instanceof Error ? error.message : "Key upload failed");
                }
              }}
            />
            <button type="button" className="secondary" disabled={!markingConfigured} onClick={() => {
              setAutoSaveKey(false);
              keyRef.current?.click();
            }}>Upload Key File</button>
            <button type="button" className="secondary" onClick={exportKey}>Export Answer Key</button>
            <button type="button" onClick={saveKey}>Save Answer Key</button>
          </div>
        </summary>
        {advanced && <p className="muted">
          Toggle all correct choices for multiple-answer questions (for example, A and C). Numeric keys accept a signed decimal
          such as <code>-2.50</code>, an inclusive <code>min:max</code> range such as <code>-0.5:0.5</code>, or <code>GG</code>.
          Use Save Answer Key after editing a numeric key. For CSV import, use the header <code>question,answer</code> and one row
          per question, such as <code>1,A</code>, <code>2,AC</code>, <code>3,-2.50</code>, <code>4,-0.5:0.5</code>, or <code>5,GG</code>,
          according to each question’s section.
        </p>}
        {!markingConfigured && <p className="error">{keyRequirement}</p>}
        {groups.map((group) => (
          <section className="key-block" key={group.id}>
            <h4>{group.title}</h4>
            <div className="key-grid">
              {group.questions.map((q) => {
                const kind = questionKinds[q - 1];
                const current = answers[q]?.trim().toUpperCase() || "";
                const choices = kind === "numeric" ? [] : kind === "multiple" ? multiOptions : options;
                return (
                  <div className="key-item" key={q}>
                    <strong>Q{String(q).padStart(2, "0")}{advanced && kind && <small style={{ display: "block" }}>{kindLabels[kind]}</small>}</strong>
                    <div className="key-opts">
                      {kind === "numeric" && <input
                        type="text"
                        aria-label={`Q${q} numeric answer key`}
                          placeholder="-2.50 or 1:2"
                        autoComplete="off"
                        spellCheck={false}
                        value={answers[q] || ""}
                        style={{ width: "8rem", minWidth: 0 }}
                        onChange={(event) => {
                          const value = event.target.value;
                          setKeyDraft((draft) => ({ ...draft, [q]: value }));
                          setAutoSaveKey(false);
                        }}
                      />}
                      {kind && [...choices, "GG"].map((letter) => {
                        const selected = letter !== "GG" && kind === "multiple" ? current.includes(letter) : current === letter;
                        return (
                          <button
                            key={letter}
                            type="button"
                            aria-label={`Q${q} ${letter === "GG" ? "grace (GG)" : `option ${letter}`}`}
                            aria-pressed={selected}
                            className={selected ? "opt on" : "opt"}
                            onClick={() => selectOption(q, letter)}
                          >
                            {letter}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        ))}
      </details>
      <UploadBar progress={keyUpload.progress} label="Uploading answer key" processing="Reading answer key and updating scores…" />
      {keySaves > 0 && <TaskProgress label="Saving answer key and updating scores…" />}
      <ExamTaggingStatus examId={Number(id)}/>
      <div className="eval-split-row eval-actions-compact">
        <div className="card eval-compact-card">
          <h3>Grace Questions</h3>
          <p className="muted">Full marks for listed questions.</p>
          <div className="eval-inline-fields">
            <label>
              Question Numbers
              <input
                value={graceText}
                onChange={(e) => setGraceText(e.target.value)}
                placeholder="e.g. 12, 18, 40-42"
              />
            </label>
            <button
              type="button"
              className="secondary"
              onClick={async () => {
                setErr("");
                setSavingGrace(true);
                try {
                  await api.put(`/api/exams/${id}/grace`, { questions: graceText });
                  setMsg("Grace Questions Saved.");
                  await onReload();
                } catch (error) {
                  setErr(error instanceof Error ? error.message : "Could not save grace questions");
                } finally {
                  setSavingGrace(false);
                }
              }}
            >
              Save
            </button>
          </div>
          {savingGrace && <TaskProgress label="Saving grace questions and updating scores…" />}
        </div>
        <div className="card eval-compact-card">
          <h3>OMR sheets</h3>
          <p className="muted">
            {keyComplete ? "Add completed OMR scans, then Process OMR to de-skew before evaluation." : keyRequirement}
          </p>
          <input
            ref={scanRef}
            type="file"
            multiple
            accept="image/*,application/pdf,.pdf"
            hidden
            onChange={async (e) => {
              if (busy || !keyComplete || !e.target.files?.length) return;
              const input = e.currentTarget;
              const files = Array.from(input.files || []);
              const data = new FormData();
              for (const file of files) data.append("files", file);
              setErr("");
              setMsg("");
              try {
                await sheetUpload.send(`/api/exams/${id}/sheets`, data);
                setMsg(`Uploaded ${files.length} sheet(s).`);
                await onReload();
              } catch (error) {
                setErr(error instanceof Error ? error.message : "Upload failed");
              } finally {
                input.value = "";
              }
            }}
          />
          <div className="eval-inline-fields eval-actions">
            <button type="button" disabled={!keyComplete} onClick={() => scanRef.current?.click()}>
              Upload Sheets
            </button>
            {localScanner && scannerDevices === null && <button
              type="button"
              className="secondary"
              disabled={!keyComplete}
              onClick={loadScanners}
            >
              {loadingScanners ? "Finding scanners…" : "Scan from Feeder"}
            </button>}
            <button
              type="button"
              className="secondary"
              disabled={!retryable.length || processing}
              onClick={async () => {
                if (busy || !retryable.length) return;
                setErr("");
                setProcessing(true);
                const queue = retryable.map((sheet) => ({
                  id: sheet.id,
                  filename: sheet.filename,
                  status: "pending",
                  detail: "Waiting",
                }));
                setProcessRows(queue);
                let failed = 0;
                for (let i = 0; i < queue.length; i += 1) {
                  const sheet = queue[i];
                  setProcessRows((rows) =>
                    rows.map((row) => (row.id === sheet.id ? { ...row, status: "processing", detail: "Processing…" } : row)),
                  );
                  try {
                    const res = await api.post<{ exported_path: string }>(`/api/exams/${id}/sheets/${sheet.id}/process`);
                    setProcessRows((rows) =>
                      rows.map((row) =>
                        row.id === sheet.id
                          ? { ...row, status: "done", detail: `Saved${res.exported_path ? ` · ${res.exported_path}` : ""}` }
                          : row,
                      ),
                    );
                  } catch (error) {
                    failed += 1;
                    const message = error instanceof Error ? error.message : "Failed";
                    setProcessRows((rows) =>
                      rows.map((row) => (row.id === sheet.id ? { ...row, status: "error", detail: message } : row)),
                    );
                  }
                }
                if (failed) setErr(`Process OMR finished with ${failed} failure(s).`);
                else setMsg(`Process OMR aligned ${queue.length} sheet(s).`);
                try {
                  await onReload();
                } finally {
                  setProcessing(false);
                }
              }}
            >
              {processing ? "Processing…" : "Process OMR"}
            </button>
          </div>
          <UploadBar progress={sheetUpload.progress} label="Uploading OMR files" processing="Reading files and adding sheets…" />
          {scanning && <TaskProgress label="Scanning pages from the feeder…" />}
          {localScanner && scannerDevices !== null && <div className="eval-inline-fields">
            {scannerDevices.length ? <>
              <label>Windows scanner
                <select value={scannerId} onChange={(event) => setScannerId(event.target.value)}>
                  <option value="">Select a scanner</option>
                  {scannerDevices.map((device) => <option key={device.id} value={device.id}>{device.name}</option>)}
                </select>
              </label>
              <label>Image storage
                <select value={blackAndWhite ? "mono" : "gray"} onChange={(event) => setBlackAndWhite(event.target.value === "mono")}>
                  <option value="gray">Grayscale (recommended)</option>
                  <option value="mono">Black &amp; white (smaller files)</option>
                </select>
              </label>
              <button type="button" disabled={!keyComplete || !scannerId} onClick={scanFeeder}>
                {scanning ? "Scanning stack…" : "Scan Full Stack"}
              </button>
            </> : <p className="muted">No Windows scanners found. Connect a scanner and install its Windows scan driver.</p>}
            <button type="button" className="secondary" disabled={!keyComplete} onClick={loadScanners}>Refresh Scanners</button>
          </div>}
          {localScanner && !!scannerDevices?.length && <p className="muted" role={scanning ? "status" : undefined}>
            {scanning ? "Windows is scanning the feeder stack. Keep this page open until all sheets are added."
              : blackAndWhite ? "Black & white uses less space but can lose faint marks. Check the first batch before using it for grading."
              : "Load the full stack in the document feeder. Each page will be added to this exam."}
          </p>}
          {processRows.length > 0 && (
            <div className="process-progress">
              <TaskProgress
                label={`${processRows.filter((row) => row.status === "done" || row.status === "error").length} of ${processRows.length} sheets checked for alignment`}
                value={processRows.filter((row) => row.status === "done" || row.status === "error").length}
                max={processRows.length}
              />
              <ul>
                {processRows.map((row) => (
                  <li key={row.id} className={`process-${row.status}`}>
                    <strong>{row.filename}</strong>
                    <span>{row.detail}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <div className="card eval-compact-card">
          <h3>Evaluate</h3>
          <p className="muted">
            {keyComplete ? "Read and score eligible pending or unresolved scans. Sheets already evaluated for a student are left unchanged." : keyRequirement}
          </p>
          {waitingForNumeric.size > 0 && <p className="muted" role="status">
            {waitingForNumeric.size} {waitingForNumeric.size === 1 ? "scan needs" : "scans need"} numeric responses in Scan Review before evaluation.
          </p>}
          <div className="eval-inline-fields eval-actions">
            <button
              type="button"
              disabled={!keyComplete || !eligible.length}
              onClick={() => evaluateSheets(eligible.map((sheet) => sheet.id))}
            >
              {evaluation?.at === "main" ? "Reading scans…" : "Evaluate Pending & Unresolved Scans"}
            </button>
            <button
              type="button"
              className="btn-delete"
              onClick={async () => {
                const ok = await confirm({
                  title: "Reset OMR Data",
                  message: "Clear all uploaded OMR sheets and scores for this exam? The answer key and exam details will be kept.",
                });
                if (!ok) return;
                setErr("");
                setResetting(true);
                try {
                  const res = await api.post<{ removed: number }>(`/api/exams/${id}/reset-omr`);
                  setMsg(`OMR data cleared (${res.removed} sheet(s) removed).`);
                  setViewSheetId(null);
                  setSelectedMatched(new Set());
                  setSelectedReview(new Set());
                  await onReload();
                } catch (error) {
                  setErr(error instanceof Error ? error.message : "Could not reset OMR data");
                } finally {
                  setResetting(false);
                }
              }}
            >
              Reset OMR Data
            </button>
          </div>
          {evaluationBar("main")}
        </div>
      </div>
      {(msg || err) && (
        <p role="status" className={err ? "error" : ""}>{err || msg}</p>
      )}
      <div className="card">
        <h3>Scan Review{review.length > 0 ? ` (${review.length})` : ""}</h3>
        <p className="muted">Inspect the source and bubble overlay, then follow the next step for each scan. Retrying won’t change already evaluated sheets.</p>
        {hasNumericQuestions && <p className="muted">Numeric responses are entered from the source scan. Bubbles are not read as numeric values.</p>}
        {review.length > 0 && (
          <>
            <div className="row">
              <button
                type="button"
                className="secondary"
                disabled={!keyComplete || !selectedRetryIds.length}
                onClick={() => evaluateSheets(selectedRetryIds, "review")}
              >
                Retry Selected Scans{selectedRetryIds.length ? ` (${selectedRetryIds.length})` : ""}
              </button>
              <BulkBar count={selectedReviewIds.length} onDelete={() => deleteSelected(selectedReviewIds, () => setSelectedReview(new Set()))} />
            </div>
            {evaluationBar("review")}
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <SelectAllCell
                      checked={selectedReviewIds.length === review.length}
                      indeterminate={selectedReviewIds.length > 0}
                      onChange={(on) => setSelectedReview(setAll(review.map((s) => s.id), on))}
                    />
                    <th>File</th><th>Detected roll</th><th>Issue</th><th>Next step</th>
                  </tr>
                </thead>
                <tbody>
                  {review.map((s) => {
                    const group = duplicateGroup(s);
                    const needsNumeric = waitingForNumeric.has(s.id);
                    const issue = reviewIssue(s, group, needsNumeric);
                    return (
                      <tr key={s.id}>
                        <SelectCell checked={selectedReview.has(s.id)} onChange={(on) => setSelectedReview((selected) => toggleId(selected, s.id, on))} label={`Select ${s.filename}`} />
                        <td>{s.filename}</td>
                        <td>{s.detected_roll || "—"}</td>
                        <td>
                          <strong>{issue.label}</strong>
                          {group.length > 0 && <div className="muted">{group.length} scans linked to {s.student_name}</div>}
                          {s.error_message && <div className="muted">{s.error_message}</div>}
                        </td>
                        <td>
                          {issue.next}
                          <div>
                            <button type="button" className="secondary" aria-label={`${needsNumeric ? "Enter numeric responses for" : "Review"} ${s.filename}`} onClick={() => openReview(s)}>
                              {needsNumeric ? "Enter Numeric Responses" : "Review"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
        {review.length === 0 && <p className="muted">No scans need review.</p>}
      </div>
      <div className="card">
        <h3>Matched Sheets</h3>
        <BulkBar count={selectedMatchedIds.length} onDelete={() => deleteSelected(selectedMatchedIds, () => setSelectedMatched(new Set()))} />
        <table>
          <thead>
            <tr>
              <SelectAllCell
                checked={matched.length > 0 && selectedMatchedIds.length === matched.length}
                indeterminate={selectedMatchedIds.length > 0}
                onChange={(on) => setSelectedMatched(setAll(matched.map((s) => s.id), on))}
              />
              <th>File</th><th>Roll</th><th>Student</th><th>R/W/L</th><th>Score</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {matched.map((s) => (
              <tr key={s.id}>
                <SelectCell checked={selectedMatched.has(s.id)} onChange={(on) => setSelectedMatched((selected) => toggleId(selected, s.id, on))} label={`Select ${s.filename}`} />
                <FileNameCell sheet={s} onView={openReview} />
                <td>{s.detected_roll}</td>
                <td>{s.student_name}</td>
                <td><span className="pill R">{s.right_count}</span> <span className="pill W">{s.wrong_count}</span> <span className="pill L">{s.left_count}</span></td>
                <td>{s.raw_score}/{s.max_score}</td>
                <td>{s.status}{s.error_message ? ` — ${s.error_message}` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {matched.length === 0 && <p className="muted">No matched sheets yet.</p>}
      </div>
      {viewSheet && (
        <ScanDialog filename={viewSheet.filename} onClose={() => setViewSheetId(null)}>
          {viewIssue && (
            <div>
              <strong>{viewIssue.label}</strong>
              <p>Detected roll: {viewSheet.detected_roll || "Unreadable"}{viewSheet.student_name ? ` · Assigned student: ${viewSheet.student_name}` : ""}</p>
              {viewSheet.error_message && <p>{viewSheet.error_message}</p>}
              <p className="muted">{viewIssue.next}</p>
              {viewGroup.length > 0 && (
                <div className="row">
                  <span>Other scans for {viewSheet.student_name}:</span>
                  {viewGroup.filter((s) => s.id !== viewSheet.id).map((s) => (
                    <button key={s.id} type="button" className="secondary" onClick={() => openReview(s)}>{s.filename}</button>
                  ))}
                </div>
              )}
              <div className="row">
                {!isScoredMatch(viewSheet) && !viewNeedsNumeric && (
                  <button type="button" className="secondary" disabled={!keyComplete || numericEdited} onClick={() => evaluateSheets([viewSheet.id], "dialog")}>
                    {viewSheet.status === "uploaded" ? "Evaluate This Scan" : "Retry This Scan"}
                  </button>
                )}
                {viewIssue.canAssign && (
                  <div className="assign-row">
                    <select aria-label="Student to confirm" value={assignStudentId || ""} onChange={(event) => setAssignStudentId(Number(event.target.value))}>
                      <option value="">Select verified student</option>
                      {studentOptions}
                    </select>
                    <button
                      type="button"
                      disabled={numericEdited || !assignStudentId || (viewGroup.length > 0 && isScoredMatch(viewSheet) && assignStudentId === viewSheet.student_id)}
                      onClick={() => assignStudent(viewSheet)}
                    >
                      Confirm Student
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
          {evaluationBar("dialog")}
          {(err || msg) && <p role="status" className={err ? "error" : ""}>{err || msg}</p>}
          {viewSheet.has_overlay && (
            <p className="muted">Green circles show detected filled bubbles, including wrong answers. Orange shows ambiguous or invalid marks.</p>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 300px), 1fr))", gap: "1rem" }}>
            <ScanImage key={`source-${viewSheet.id}`} title="Source scan" url={`${previewPath}?original=true`} />
            {numericQuestions.length > 0 && <section>
              <h3>{viewNeedsNumeric ? "Enter numeric responses" : "Edit numeric responses"}</h3>
              <p className="muted">Read each value from the source scan. Enter one signed decimal (for example, -2.50), or check Confirm blank if no answer was written.</p>
              <p className="muted">{numericQuestions.length - incompleteNumeric.length}/{numericQuestions.length} entered or confirmed blank.</p>
              {numericQuestions.map((q) => {
                const value = numericDraft[q];
                const invalid = value !== undefined && !hasNumericResponse(value);
                return (
                  <div key={q} className="row" style={{ alignItems: "end", marginBottom: "0.5rem" }}>
                    <label style={{ flex: "1 1 7rem" }}>
                      Q{q} response
                      <input
                        type="text"
                        autoComplete="off"
                        spellCheck={false}
                        value={value ?? ""}
                        aria-invalid={invalid || undefined}
                        placeholder={value === "" ? "Blank confirmed" : "e.g. -2.50"}
                        onChange={(event) => setNumericResponse(q, event.target.value || undefined)}
                      />
                    </label>
                    <label className="inline-check">
                      <input
                        type="checkbox"
                        aria-label={`Confirm Q${q} blank`}
                        checked={value === ""}
                        onChange={(event) => setNumericResponse(q, event.target.checked ? "" : undefined)}
                      />
                      Confirm blank
                    </label>
                    {invalid && <small className="error" style={{ flexBasis: "100%" }}>Enter one signed decimal or confirm blank.</small>}
                  </div>
                );
              })}
              <button
                type="button"
                disabled={!markingConfigured || incompleteNumeric.length > 0 || (!numericEdited && !viewNeedsNumeric)}
                onClick={() => saveNumericResponses(viewSheet)}
              >
                Save Numeric Responses
              </button>
              {savingNumeric && <TaskProgress label="Saving numeric responses…" />}
            </section>}
            <div style={numericQuestions.length ? { gridColumn: "1 / -1" } : undefined}><ScanImage
              key={`overlay-${viewSheet.id}-${previewVersion}`}
              title={viewSheet.status === "error" ? "Last available overlay" : "Detected overlay"}
              url={viewSheet.has_overlay ? `${previewPath}?original=false&compact=true&v=${previewVersion}` : undefined}
            /></div>
          </div>
        </ScanDialog>
      )}
    </fieldset>
  );
}
