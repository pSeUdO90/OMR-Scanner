import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { api, Exam, Student } from "../api";
import { BulkBar, SelectAllCell, SelectCell, setAll, toggleId } from "./BulkSelect";
import { useConfirm } from "./ConfirmProvider";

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
};


type EvaluationResult = { evaluated: number; errors: { sheet_id: number; error: string }[] };
type ScannerDevice = { id: string; name: string };

function isScoredMatch(sheet: Sheet) {
  return sheet.status === "evaluated" && sheet.student_id != null;
}

function reviewIssue(sheet: Sheet, duplicates: Sheet[]) {
  const reason = sheet.error_message;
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
  const [uploading, setUploading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [loadingScanners, setLoadingScanners] = useState(false);
  const [scannerDevices, setScannerDevices] = useState<ScannerDevice[] | null>(null);
  const [scannerId, setScannerId] = useState("");
  const [blackAndWhite, setBlackAndWhite] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [savingAssignment, setSavingAssignment] = useState(false);
  const busy = processing || uploading || loadingScanners || scanning || evaluating || resetting || savingAssignment;
  const localScanner = /^Win/i.test(navigator.platform) && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const keyRef = useRef<HTMLInputElement>(null);
  const scanRef = useRef<HTMLInputElement>(null);
  const id = exam.id;
  const total = exam.total_questions || 40;
  const [answers, setAnswers] = useState<Record<string, string>>(exam.answer_key || {});
  const [graceText, setGraceText] = useState((exam.grace_questions || []).join(", "));
  const [students, setStudents] = useState<Student[]>([]);
  const [assignStudentId, setAssignStudentId] = useState(0);
  const [viewSheetId, setViewSheetId] = useState<number | null>(null);
  const [previewVersion, setPreviewVersion] = useState(0);
  const [selectedMatched, setSelectedMatched] = useState<Set<number>>(new Set());
  const [selectedReview, setSelectedReview] = useState<Set<number>>(new Set());
  const confirm = useConfirm();
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    setAnswers(exam.answer_key || {});
    setGraceText((exam.grace_questions || []).join(", "));
  }, [exam.id, exam.answer_key, exam.grace_questions]);

  useEffect(() => {
    api.get<Student[]>("/api/students").then(setStudents).catch(() => {
      // The client handles permission errors; scan inspection still works.
    });
  }, []);

  useEffect(() => {
    setViewSheetId(null);
    setSelectedMatched(new Set());
    setSelectedReview(new Set());
    setProcessRows([]);
  }, [id]);

  useEffect(() => () => {
    if (saveTimer.current) clearTimeout(saveTimer.current);
  }, []);

  const groups = useMemo(() => {
    if (exam.subject_maps?.length) {
      return exam.subject_maps.map((m) => ({
        title: m.subject_name,
        questions: Array.from({ length: Math.max(0, m.end_q - m.start_q + 1) }, (_, i) => m.start_q + i),
      }));
    }
    return [{ title: "All questions", questions: Array.from({ length: total }, (_, i) => i + 1) }];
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

  const options = Array.from(exam.options || "ABCD");
  const keyOptions = [...options, 'GG'];
  const filled = Array.from({ length: total }, (_, i) => answers[String(i + 1)]).filter((letter) => keyOptions.includes(letter)).length;
  const keyComplete = total > 0 && Array.from({ length: total }, (_, i) => i + 1)
    .every((q) => keyOptions.includes(answers[String(q)]) || exam.grace_questions?.includes(q));
  const examSheets = sheets.filter((s) => s.exam_id === undefined || s.exam_id === id);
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
  const matched = examSheets.filter((s) => isScoredMatch(s) && !duplicateGroup(s).length);
  const review = examSheets.filter((s) => !isScoredMatch(s) || duplicateGroup(s).length > 0);
  const retryable = review.filter((s) => !isScoredMatch(s));
  const selectedReviewIds = review.filter((s) => selectedReview.has(s.id)).map((s) => s.id);
  const selectedRetryIds = retryable.filter((s) => selectedReview.has(s.id)).map((s) => s.id);
  const selectedMatchedIds = matched.filter((s) => selectedMatched.has(s.id)).map((s) => s.id);
  const viewSheet = examSheets.find((s) => s.id === viewSheetId);
  const viewGroup = viewSheet ? duplicateGroup(viewSheet) : [];
  const viewIssue = viewSheet && (!isScoredMatch(viewSheet) || viewGroup.length)
    ? reviewIssue(viewSheet, viewGroup)
    : null;
  const previewPath = viewSheet ? `/api/exams/${id}/sheets/${viewSheet.id}/image` : "";

  const openReview = (sheet: Sheet) => {
    setErr("");
    setMsg("");
    setAssignStudentId(0);
    setViewSheetId(sheet.id);
  };

  const evaluateSheets = async (targetIds: number[]) => {
    if (busy || !keyComplete || !targetIds.length) return;
    setErr("");
    setMsg("");
    setEvaluating(true);
    try {
      const result = await api.post<EvaluationResult>(`/api/exams/${id}/evaluate`, { ids: targetIds });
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
      setEvaluating(false);
    }
  };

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

  const persistKey = async (next: Record<string, string>) => {
    setErr("");
    const payload: Record<string, string> = {};
    for (let q = 1; q <= total; q += 1) {
      const letter = next[String(q)];
      if (letter) payload[String(q)] = letter;
    }
    await api.put(`/api/exams/${id}/answer-key`, { answer_key: payload });
    setKeyString(Array.from({ length: total }, (_, i) => payload[String(i + 1)] || "").join(""));
    setMsg(`Answer key saved (${Object.keys(payload).length} questions). Sheets re-evaluated.`);
    onReload();
  };

  const saveKey = async () => persistKey(answers);

  const exportKey = () => {
    const rows = ["question,answer"];
    for (let q = 1; q <= total; q += 1) {
      rows.push(`${q},${answers[String(q)] || ""}`);
    }
    const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(exam.name || "exam").replace(/\s+/g, "-").toLowerCase()}-answer-key.csv`;
    a.click();
    URL.revokeObjectURL(url);
    setMsg("Answer Key Exported.");
  };

  const selectOption = (question: number, letter: string) => {
    const next = { ...answers, [String(question)]: letter };
    setAnswers(next);
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => {
      persistKey(next).catch((error) => {
        setErr(error instanceof Error ? error.message : "Could not save answer key");
      });
    }, 300);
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
              <p className="answer-key-marked">{filled}/{total} Marked.</p>
              <p className="muted">Choose an answer for each question. GG awards full marks as grace, including blank responses. Sheets re-evaluate when a complete key is saved.</p>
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
                if (!file) return;
                const data = new FormData();
                data.append("file", file);
                try {
                  const updated = await api.post<Exam>(`/api/exams/${id}/answer-key/upload`, data);
                  const letters = Object.entries(updated.answer_key || {})
                    .sort((a, b) => Number(a[0]) - Number(b[0]))
                    .map(([, v]) => v)
                    .join("");
                  setKeyString(letters);
                  setMsg(`Answer key uploaded (${Object.keys(updated.answer_key || {}).length} questions). GG entries receive full grace marks.`);
                  onReload();
                } catch (error) {
                  setErr(error instanceof Error ? error.message : "Key upload failed");
                }
              }}
            />
            <button type="button" className="secondary" onClick={() => keyRef.current?.click()}>Upload Key File</button>
            <button type="button" className="secondary" onClick={exportKey}>Export Answer Key</button>
            <button type="button" onClick={saveKey}>Save Answer Key</button>
          </div>
        </summary>
        {groups.map((group) => (
          <section className="key-block" key={group.title}>
            <h4>{group.title}</h4>
            <div className="key-grid">
              {group.questions.map((q) => (
                <div className="key-item" key={q}>
                  <strong>Q{String(q).padStart(2, "0")}</strong>
                  <div className="key-opts">
                    {keyOptions.map((letter) => (
                      <button
                        key={letter}
                        type="button"
                        className={answers[String(q)] === letter ? "opt on" : "opt"}
                        onClick={() => selectOption(q, letter)}
                      >
                        {letter}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        ))}
      </details>
      <div className="eval-split-row">
        <div className="card eval-compact-card">
          <h3>Grace Questions</h3>
          <p className="muted">Question numbers with full marks. Use commas or ranges, for example 12, 18, 40-42.</p>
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
                try {
                  await api.put(`/api/exams/${id}/grace`, { questions: graceText });
                  setMsg("Grace Questions Saved.");
                  onReload();
                } catch (error) {
                  setErr(error instanceof Error ? error.message : "Could not save grace questions");
                }
              }}
            >
              Save
            </button>
          </div>
        </div>
        <div className="card eval-compact-card">
          <h3>Add Scanned OMR Sheets</h3>
          <p className="muted">
            {keyComplete ? "Add completed OMR scans, then Process OMR to de-skew before evaluation." : "Mark every question in the Answer Key to enable adding scans."}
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
              setUploading(true);
              setErr("");
              try {
                await api.post(`/api/exams/${id}/sheets`, data);
                setMsg(`Uploaded ${files.length} sheet(s).`);
                await onReload();
              } catch (error) {
                setErr(error instanceof Error ? error.message : "Upload failed");
              } finally {
                input.value = "";
                setUploading(false);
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
              <p className="muted">
                {processRows.filter((row) => row.status === "done").length}/{processRows.length} sheets processed
              </p>
              <div className="process-bar">
                <span
                  style={{
                    width: `${(processRows.filter((row) => row.status === "done" || row.status === "error").length / processRows.length) * 100}%`,
                  }}
                />
              </div>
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
            {keyComplete ? "Read and score pending or unresolved scans. Sheets already evaluated for a student are left unchanged." : "Mark every question in the Answer Key to enable evaluation."}
          </p>
          <div className="eval-inline-fields eval-actions">
            <button
              type="button"
              disabled={!keyComplete || !retryable.length}
              onClick={() => evaluateSheets(retryable.map((sheet) => sheet.id))}
            >
              {evaluating ? "Reading scans…" : "Evaluate Pending & Unresolved Scans"}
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
        </div>
      </div>
      {(msg || err) && (
        <p role="status" className={err ? "error" : ""}>{err || msg}</p>
      )}
      <div className="card">
        <h3>Scan Review{review.length > 0 ? ` (${review.length})` : ""}</h3>
        <p className="muted">Inspect the source and bubble overlay, then follow the next step for each scan. Retrying won’t change already evaluated sheets.</p>
        {review.length > 0 && (
          <>
            <div className="row">
              <button
                type="button"
                className="secondary"
                disabled={!keyComplete || !selectedRetryIds.length}
                onClick={() => evaluateSheets(selectedRetryIds)}
              >
                Retry Selected Scans{selectedRetryIds.length ? ` (${selectedRetryIds.length})` : ""}
              </button>
              <BulkBar count={selectedReviewIds.length} onDelete={() => deleteSelected(selectedReviewIds, () => setSelectedReview(new Set()))} />
            </div>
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
                    const issue = reviewIssue(s, group);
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
                            <button type="button" className="secondary" aria-label={`Review ${s.filename}`} onClick={() => openReview(s)}>Review</button>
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
                {!isScoredMatch(viewSheet) && (
                  <button type="button" className="secondary" disabled={!keyComplete} onClick={() => evaluateSheets([viewSheet.id])}>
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
                      disabled={!assignStudentId || (viewGroup.length > 0 && isScoredMatch(viewSheet) && assignStudentId === viewSheet.student_id)}
                      onClick={() => assignStudent(viewSheet)}
                    >
                      Confirm Student
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
          {(err || msg) && <p role="status" className={err ? "error" : ""}>{err || msg}</p>}
          {viewSheet.has_overlay && (
            <p className="muted">Green circles show detected filled bubbles, including wrong answers. Orange shows multiple marks.</p>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 300px), 1fr))", gap: "1rem" }}>
            <ScanImage key={`source-${viewSheet.id}`} title="Source scan" url={`${previewPath}?original=true`} />
            <ScanImage
              key={`overlay-${viewSheet.id}-${previewVersion}`}
              title={viewSheet.status === "error" ? "Last available overlay" : "Detected overlay"}
              url={viewSheet.has_overlay ? `${previewPath}?original=false&v=${previewVersion}` : undefined}
            />
          </div>
        </ScanDialog>
      )}
    </fieldset>
  );
}
