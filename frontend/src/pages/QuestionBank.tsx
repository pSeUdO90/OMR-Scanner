import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type Subject } from "../api";
import { useAuth } from "../auth";
import PageTitle from "../components/PageTitle";
import { Icon, iconPaths } from "../components/Icons";
import { TaskProgress, UploadBar, useUpload } from "../components/TaskProgress";
import { curriculumLabel, type ConceptNode, type Curriculum } from "../syllabus";
import QuestionTagRequests, { taggingApi } from "./QuestionTagRequests";
import { importTemplate, maxImportText, parseQuestionMarkdown, type ImportedQuestion } from "./questionBankImport";
import "./questionBank.css";
import { applyAssistance, cancelCursorJob, pendingAssistance, requestAssistance, requestBulkAssistance, type AiAction, type AiProvider, type BulkResult, type CursorJob } from "./questionBankAi";
import katex from "katex";
import "katex/dist/katex.min.css";

const endpoint = "/api/question-bank";
const pageSize = 25;
const letters = "ABCDEF";
const emptyPath = { curriculum: 0, subject: 0, chapter: 0, topic: 0, subtopic: 0 };
type Selection = typeof emptyPath;
type Part = { id: number; name: string };
type Filing = {
  curriculum: Part;
  class_name: string;
  version: string;
  subject: Part;
  chapter: Part;
  topic: Part | null;
  subtopic: Part | null;
  archived: boolean;
};
type Difficulty = "easy" | "medium" | "hard" | "very_hard";
type QuestionDetails = { passage?: string; exam_level?: string; test_series?: string; test?: string; labels?: string[];
  pyq_year?: number; source_type?: "" | "pyq" | "test" | "organization"; difficulty_level?: Difficulty | "";
  ai_provider?: "chatgpt" | "claude" | "cursor" | "third_party"; draft?: boolean; diagram_review?: boolean; images?: Record<string, string> };
type Question = {
  id: number;
  node_id: number;
  prompt: string;
  options: string[];
  correct_option: number | null;
  correct_options?: number[];
  explanation: string | null;
  difficulty: Difficulty | null;
  details?: QuestionDetails | null;
  archived: boolean;
  taxonomy: Filing;
  updated_at: string;
};
type Page = { items: Question[]; total: number };
type Catalog = { curricula: Curriculum[]; subjects: Part[] };
type Editor = { question?: Question; path: Selection };
const answersFor = (q?: Question) => q?.correct_options ?? (q?.correct_option == null ? [] : [q.correct_option]);
const errorMessage = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";
function LatexText({ value }: { value: string }) {
  const chunks = value.split(/(\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\$\$[\s\S]*?\$\$|\$[^$\n]+\$)/g);
  return <span>{chunks.map((chunk, index) => {
    const isBracketMath = chunk.startsWith("\\(") || chunk.startsWith("\\[");
    if (!isBracketMath && !chunk.startsWith("$")) return <span key={index}>{chunk}</span>;
    const displayMode = chunk.startsWith("\\[") || chunk.startsWith("$$");
    const delimiterLength = isBracketMath || displayMode ? 2 : 1;
    const source = chunk.slice(delimiterLength, -delimiterLength);
    return <span key={index} dangerouslySetInnerHTML={{ __html: katex.renderToString(source, { displayMode, throwOnError: false, strict: "ignore" }) }} />;
  })}</span>;
}

const pathFor = (path: Filing): Selection => ({
  curriculum: path.curriculum.id,
  subject: path.subject.id,
  chapter: path.chapter.id,
  topic: path.topic?.id ?? 0,
  subtopic: path.subtopic?.id ?? 0,
});
const filingLabel = (t: Filing) => [
  curriculumLabel({ ...t.curriculum, class_name: t.class_name, version: t.version, description: "", archived: false }),
  t.subject.name, t.chapter.name, t.topic?.name, t.subtopic?.name,
].filter(Boolean).join(" → ");

function FilingBadges({ value: t }: { value: Filing }) {
  const parts = [
    ['syllabus', 'Syllabus', t.curriculum.name],
    ['batch', 'Batch', [t.class_name, t.version].filter(Boolean).join(' · ')],
    ['subject', 'Subject', t.subject.name],
    ['chapter', 'Chapter', t.chapter.name],
    ['topic', 'Topic', t.topic?.name],
    ['subtopic', 'Sub-topic', t.subtopic?.name],
  ];
  return <div className="qb-filing-badges" aria-label="Question syllabus path">{parts.filter(part => part[2]).map(([kind, label, text]) =>
    <span className={`qb-filing-badge qb-filing-${kind}`} key={kind}><small>{label}</small>{text}</span>
  )}</div>;
}

function useNodes(curriculum: number, teacher = false) {
  const [result, setResult] = useState<{ curriculum: number; nodes: ConceptNode[]; error: string }>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!curriculum) return;
    let active = true;
    const url = teacher ? `${taggingApi}/catalog/${curriculum}` : `/api/syllabus/curricula/${curriculum}/nodes`;
    api.get<ConceptNode[]>(url).then(
      nodes => { if (active) setResult({ curriculum, nodes, error: "" }); },
      e => { if (active) setResult({ curriculum, nodes: [], error: errorMessage(e) }); },
    );
    return () => { active = false; };
  }, [curriculum, retry, teacher]);
  return {
    nodes: result?.curriculum === curriculum ? result.nodes : [],
    loading: !!curriculum && result?.curriculum !== curriculum,
    error: result?.curriculum === curriculum ? result.error : "",
    retry: () => { setResult(undefined); setRetry(current => current + 1); },
  };
}

function TaxonomyPicker({ values, onChange, catalog, nodeData, browse, fixedSubject, fixedCurriculum }: {
  values: Selection;
  onChange: (path: Selection) => void;
  catalog: Catalog;
  nodeData: ReturnType<typeof useNodes>;
  browse?: boolean;
  fixedSubject?: boolean;
  fixedCurriculum?: boolean;
}) {
  const { nodes, loading, error, retry } = nodeData;
  const { curriculum, subject, chapter, topic, subtopic } = values;
  const available = (n: ConceptNode, current: number) => browse || !n.effective_archived || n.id === current;
  const availableSubjectIds = new Set(nodes.filter(n => browse || !n.effective_archived).map(n => n.subject_id));
  const subjects = catalog.subjects.filter(s => !curriculum || availableSubjectIds.has(s.id) || s.id === subject);
  const chapters = nodes.filter(n => n.level === "chapter" && n.subject_id === subject && available(n, chapter));
  const topics = nodes.filter(n => chapter && n.parent_id === chapter && available(n, topic));
  const subtopics = nodes.filter(n => topic && n.parent_id === topic && available(n, subtopic));
  const pick = (label: string, value: number, items: Part[], onPick: (id: number) => void, placeholder: string, disabled = false) => (
    <label key={label} data-field={label}>{label}
      <select value={value} onChange={e => onPick(Number(e.target.value))} disabled={disabled}>
        <option value={0}>{placeholder}</option>
        {items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
  );
  const asChoices = (items: ConceptNode[]) => items.map(n => ({ id: n.id, name: n.name + (n.effective_archived ? " (archived)" : "") }));
  return <>
    <div className="question-bank-grid">
      {!fixedCurriculum && pick("Syllabus version", curriculum, catalog.curricula
        .filter(c => browse || !c.archived || c.id === curriculum)
        .map(c => ({ id: c.id, name: curriculumLabel(c) })),
      id => onChange({ ...emptyPath, curriculum: id, subject: fixedSubject ? subject : 0 }), browse ? "All syllabi" : "Choose a syllabus")}
      {!fixedSubject && pick("Subject", subject, subjects, id => onChange({ ...emptyPath, curriculum, subject: id }),
        browse ? "All subjects" : "Choose a subject", (!browse && !curriculum) || loading)}
      {pick("Chapter", chapter, asChoices(chapters), id => onChange({ ...emptyPath, curriculum, subject, chapter: id }),
        browse ? "All chapters" : "Choose a chapter", !curriculum || !subject || loading || !chapters.length)}
      {pick("Topic", topic, asChoices(topics), id => onChange({ ...emptyPath, curriculum, subject, chapter, topic: id }),
        browse ? "All topics" : topics.length ? "Choose a topic" : "No topics", !chapter || loading || !topics.length)}
      {pick("Subtopic", subtopic, asChoices(subtopics), id => onChange({ ...values, subtopic: id }),
        browse ? "All subtopics" : subtopics.length ? "Choose a subtopic" : "No subtopics", !topic || loading || !subtopics.length)}
    </div>
    {loading && <TaskProgress label="Loading syllabus path…" />}
    {error && <div className="row-actions" role="alert"><span className="error">{error}</span><button type="button" className="secondary" onClick={retry}>Retry path</button></div>}
  </>;
}

function QuestionImport({ catalog, initialPath, onClose, onSaved }: {
  catalog: Catalog;
  initialPath: Selection;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [mode, setMode] = useState<"file" | "chatgpt" | "mathpix" | "pdf">("file");
  const [path, setPath] = useState(initialPath);
  const [markdown, setMarkdown] = useState("");
  const [questions, setQuestions] = useState<ImportedQuestion[]>([]);
  const [image, setImage] = useState<File>();
  const [pdf, setPdf] = useState<File>();
  const [pdfProvider, setPdfProvider] = useState<"mathpix" | "chatgpt">("mathpix");
  const [readingPdf, setReadingPdf] = useState(false);
  const upload = useUpload();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const nodeData = useNodes(path.curriculum);
  const nodeId = path.subtopic || path.topic || path.chapter;
  const node = nodeData.nodes.find(item => item.id === nodeId);
  const canFile = !!node && !node.effective_archived && !nodeData.nodes.some(item => item.parent_id === nodeId && !item.effective_archived);

  useEffect(() => {
    form.current?.scrollIntoView({ block: "start" });
    form.current?.focus({ preventScroll: true });
  }, []);

  function changeMarkdown(text: string) {
    setMarkdown(text);
    setQuestions([]);
    setError("");
  }

  async function loadFile(file: File) {
    changeMarkdown("");
    if (file.size > maxImportText) { setError("Use a Markdown file of at most 1 MB."); return; }
    setBusy(true);
    try { changeMarkdown(await file.text()); }
    catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }

  async function scanImage() {
    if (!image || busy) return;
    if (image.size > 5 * 1024 * 1024) { setError("Use an image of at most 5 MB."); return; }
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.append("image", image);
      const result = await upload.send<{ markdown: string }>(endpoint + "/import/mathpix", body);
      changeMarkdown(result.markdown);
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }

  async function readPdf() {
    if (!pdf || busy) return;
    if (pdf.size > 5 * 1024 * 1024) { setError("Use a PDF of at most 5 MiB."); return; }
    setBusy(true);
    setReadingPdf(true);
    setError("");
    try {
      const body = new FormData();
      body.append("file", pdf);
      body.append("provider", pdfProvider);
      const result = await upload.send<{ markdown: string }>(endpoint + "/import/pdf", body);
      changeMarkdown(result.markdown);
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); setReadingPdf(false); }
  }

  function review() {
    try { setQuestions(parseQuestionMarkdown(markdown)); setError(""); }
    catch (e) { setQuestions([]); setError(errorMessage(e)); }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!canFile || busy || !questions.length) return;
    setBusy(true);
    setError("");
    try {
      const result = await api.post<{ imported: number }>(endpoint + "/import", {
        questions: questions.map(question => ({ ...question, node_id: nodeId })),
      });
      onSaved("Imported " + result.imported + (result.imported === 1 ? " question." : " questions."));
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  }

  return <form ref={form} tabIndex={-1} className="card question-bank-editor" aria-label="Import questions" onSubmit={save}>
    <UploadBar progress={upload.progress} label="Uploading source file" processing={readingPdf ? "Reading the PDF…" : "Reading the image…"} />
    {busy && !upload.progress && <TaskProgress label="Working on the question import…" />}
    <fieldset disabled={busy}>
      <legend>Import questions</legend>
      <label>Import source<select value={mode} onChange={e => {
        setMode(e.target.value as typeof mode); setImage(undefined); setPdf(undefined); changeMarkdown("");
      }}>
        <option value="file">Markdown file (.md)</option>
        <option value="pdf">PDF file (.pdf)</option>
        <option value="chatgpt">ChatGPT Markdown</option>
        <option value="mathpix">Mathpix</option>
      </select></label>
      {mode === "chatgpt" && <p className="muted">Paste Markdown from ChatGPT or upload the .md file. Ask ChatGPT to follow the format below.</p>}
      {mode !== "pdf" && <label>{mode === "mathpix" ? "Mathpix Markdown export (.mmd or .md)" : "Markdown file (.md)"}
        <input key={mode} type="file" accept={mode === "mathpix" ? ".md,.mmd" : ".md"} onChange={e => {
          const file = e.currentTarget.files?.[0];
          e.currentTarget.value = "";
          if (file) void loadFile(file);
        }} />
      </label>}
      {mode === "pdf" && <>
        <label>PDF file<input type="file" accept=".pdf,application/pdf" onChange={e => {
          setPdf(e.target.files?.[0]); setError("");
        }} /></label>
        <label>Read PDF with<select value={pdfProvider} onChange={e => setPdfProvider(e.target.value as typeof pdfProvider)}>
          <option value="mathpix">Use Mathpix</option>
          <option value="chatgpt">Use ChatGPT</option>
        </select></label>
        <button type="button" className="secondary" disabled={!pdf} onClick={() => void readPdf()}>
          {readingPdf ? "Reading PDF…" : pdfProvider === "mathpix" ? "Send PDF to Mathpix" : "Send PDF to ChatGPT"}
        </button>
        <p className="muted">The selected service receives the PDF when you click Send. Review the extracted text and verify the answer keys before saving.</p>
      </>}
      {mode === "mathpix" && <>
        <label>Scan an image with Mathpix<input type="file" accept="image/png,image/jpeg" onChange={e => setImage(e.target.files?.[0])} /></label>
        <button type="button" className="secondary" disabled={!image} onClick={() => void scanImage()}>Send image to Mathpix</button>
        <p className="muted">Check the extracted text against the source image. You can add an answer key later.</p>
      </>}
      <label>Question Markdown<textarea rows={9} value={markdown} onChange={e => changeMarkdown(e.target.value)} /></label>
      <details><summary>Markdown format</summary><pre className="question-bank-prompt">{importTemplate}</pre>
        <p>Start each question with a numbered heading and give choices A–D. The Answer and Explanation lines are optional. Use Diagram: REVIEW when a figure needs checking.</p>
      </details>
      <button type="button" className="secondary" disabled={!markdown.trim()} onClick={review}>Preview questions</button>
      {questions.length > 0 && <>
        <p role="status">{questions.length} ready to import. Choose the syllabus concept for this batch.</p>
        <TaxonomyPicker values={path} onChange={setPath} catalog={catalog} nodeData={nodeData} />
        <div className="question-bank-cards">{questions.map((question, i) => <article key={i} className="card question-bank-card">
          <h2 className="question-bank-prompt"><LatexText value={question.prompt} /></h2>
          {question.details?.diagram_review && <p role="status">Diagram needs review after import.</p>}
          <ol className="question-bank-card-choices" type="A">{question.options.map((option, index) => <li key={index}>
            <LatexText value={option} />{question.correct_options.includes(index) && <strong> — Correct</strong>}
          </li>)}</ol>
          {question.explanation && <p className="question-bank-prompt"><LatexText value={question.explanation} /></p>}
        </article>)}</div>
      </>}
      {error && <p role="alert" className="error">{error}</p>}
      <div className="row-actions">
        <button type="submit" disabled={!canFile || !questions.length}>{busy ? "Working…" : "Save imported questions"}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </fieldset>
  </form>;
}

function DiagramInput({ slot, label, images, onChange, onError, onBusy, compact = false, iconOnly = false }: {
  slot: string; label: string; images: Record<string, string>; onChange: (images: Record<string, string>) => void;
  onError: (error: string) => void; onBusy: (busy: boolean) => void; compact?: boolean; iconOnly?: boolean;
}) {
  const fileInput = useRef<HTMLInputElement>(null);
  async function attach(file: File) {
    if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 1_048_576) {
      onError("Choose a PNG or JPEG of at most 1 MB."); return;
    }
    onBusy(true);
    onError("");
    try {
      const data = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
      });
      const updated = { ...images, [slot]: data };
      if (Object.values(updated).reduce((size, image) => size + image.length, 0) > 1_400_000) {
        throw new Error("Keep the total image size below 1 MB per question.");
      }
      onChange(updated);
    } catch (error) { onError(errorMessage(error)); }
    finally { onBusy(false); }
  }
  return <div className={"bank-diagram" + (compact ? " bank-diagram-compact" : "")}>
    <button type="button" className="secondary bank-attach-image" title={(images[slot] ? "Replace " : "Add ") + label.toLowerCase() + " image"}
      aria-label={(images[slot] ? "Replace " : "Add ") + label.toLowerCase() + " image"} onClick={() => fileInput.current?.click()}>
      {iconOnly ? <Icon path="M3 3h18v18H3V3Zm0 13 5-5 4 4 3-3 6 6M8 7h.01" size={17} /> : "Add Image"}
    </button>
    <input ref={fileInput} type="file" hidden accept="image/png,image/jpeg" aria-label={label + " image file"} onChange={event => {
      const file = event.currentTarget.files?.[0]; event.currentTarget.value = "";
      if (file) void attach(file);
    }} />
    {images[slot] && <div className="bank-attached-image"><img src={images[slot]} alt={label + " diagram"} />
      <button type="button" className="secondary" onClick={() => {
        const updated = { ...images }; delete updated[slot]; onChange(updated);
      }}>Remove {label.toLowerCase()} image</button>
    </div>}
  </div>;

}

function QuestionTextField({ label, value, onChange, maxLength, placeholder, multiline = false }: {
  label: string; value: string; onChange: (value: string) => void; maxLength: number; placeholder: string; multiline?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (editing && input.current) {
      input.current.style.height = "auto";
      input.current.style.height = input.current.scrollHeight + "px";
    }
  }, [editing, value]);
  return <div className={"bank-math-field" + (multiline ? " bank-math-multiline" : "")}>
    {editing ? <textarea ref={input} autoFocus rows={1} aria-label={label} maxLength={maxLength} value={value}
      placeholder={placeholder} onChange={event => onChange(event.target.value)} onBlur={() => setEditing(false)} /> :
      <button type="button" className="bank-math-preview" aria-label={"Edit " + label.toLowerCase()} onClick={() => setEditing(true)}>
        {value ? <LatexText value={value} /> : <span className="muted">{placeholder}</span>}
      </button>}
  </div>;
}

function QuestionEditor({ editor, catalog, onClose, onSaved, previous, next, position, total }: {
  editor: Editor;
  catalog: Catalog;
  onClose: () => void;
  onSaved: (message: string) => void;
  previous?: () => void;
  next?: () => void;
  position: number;
  total: number;
}) {
  const question = editor.question;
  const { user } = useAuth();
  const assistanceKey = "question-bank-ai-" + user?.id + "-" + (question?.id ?? "new");
  const [pending, setPending] = useState(() => pendingAssistance(assistanceKey));
  const [cursorJob, setCursorJob] = useState<CursorJob>();
  const [cancelling, setCancelling] = useState(false);
  const assistanceController = useRef<AbortController | null>(null);
  useEffect(() => () => assistanceController.current?.abort(), []);
  const dialog = useRef<HTMLDialogElement>(null);
  const [passageOpen, setPassageOpen] = useState(!!question?.details?.passage);
  const [choiceType, setChoiceType] = useState(answersFor(question).length > 1 ? "multiple" : "single");
  const [aiAction, setAiAction] = useState<AiAction>("key_solution");
  const [newLabel, setNewLabel] = useState("");
  const [path, setPath] = useState(editor.path);
  const [prompt, setPrompt] = useState(question?.prompt ?? "");
  const [options, setOptions] = useState(question?.options ?? ["", "", "", ""]);
  const [correct, setCorrect] = useState<number[]>(answersFor(question));
  const [explanation, setExplanation] = useState(question?.explanation ?? "");
  const [difficulty, setDifficulty] = useState<Difficulty | "">(question?.details?.difficulty_level ?? question?.difficulty ?? "");
  const [busy, setBusy] = useState(false);
  const [working, setWorking] = useState("");
  const [suggestion, setSuggestion] = useState("");
  const [details, setDetails] = useState<QuestionDetails>(question?.details ?? {});
  const [labels, setLabels] = useState((question?.details?.labels ?? []).join(", "));
  const [error, setError] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const nodeData = useNodes(path.curriculum);
  const deepest = path.subtopic || path.topic || path.chapter;
  const selected = nodeData.nodes.find(n => n.id === deepest);
  const retained = !!question && question.node_id === deepest;
  const hasChildren = nodeData.nodes.some(n => n.parent_id === deepest && !n.effective_archived);
  const canFile = retained || (!!selected && !selected.effective_archived && !hasChildren);

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    formRef.current?.focus({ preventScroll: true });
    return () => { element?.close(); };
  }, []);

  function removeOption(index: number) {
    setOptions(options.filter((_, i) => i !== index));
    setCorrect(correct.filter(answer => answer !== index).map(answer => answer > index ? answer - 1 : answer));
    const images = Object.fromEntries(Object.entries(details.images ?? {}).filter(([slot]) => slot !== String(index))
      .map(([slot, image]) => [/^\d+$/.test(slot) && Number(slot) > index ? String(Number(slot) - 1) : slot, image]));
    setDetails({ ...details, images });
  }

  const hasContent = !!prompt.trim() && options.every((option, i) => !!option.trim() || !!details.images?.[i]);
  const bodyDetails = { ...details, difficulty_level: difficulty, labels: labels.split(",").map(label => label.trim()).filter(Boolean) };
  const labelValues = labels.split(",").map(label => label.trim()).filter(Boolean);
  const dirty = JSON.stringify([path, prompt, options, correct, explanation, difficulty, details, labels]) !==
    JSON.stringify([editor.path, question?.prompt ?? "", question?.options ?? ["", "", "", ""], answersFor(question),
      question?.explanation ?? "", question?.details?.difficulty_level ?? question?.difficulty ?? "", question?.details ?? {}, (question?.details?.labels ?? []).join(", ")]);
  function addLabel() {
    const additions = newLabel.split(",").map(label => label.trim()).filter(Boolean);
    if (!additions.length) return;
    const combined = [...new Set([...labelValues, ...additions])];
    if (combined.length > 12 || combined.some(label => label.length > 60)) {
      setError("Use up to 12 labels with at most 60 characters each."); return;
    }
    setLabels(combined.join(", ")); setNewLabel("");
  }
  function toggleAnswer(index: number) {
    setCorrect(current => current.includes(index) ? current.filter(answer => answer !== index) :
      choiceType === "single" ? [index] : [...current, index].sort());
  }
  function leave(action: () => void) {
    if (!dirty || window.confirm("Discard unsaved changes?")) action();
  }
  function diagram(slot: string, label: string, iconOnly = false) {
    return <DiagramInput slot={slot} label={label} compact iconOnly={iconOnly} images={details.images ?? {}}
      onChange={images => setDetails(current => ({ ...current, images }))} onError={setError}
      onBusy={active => setWorking(active ? "Reading diagram…" : "")} />;
  }
  async function assist(action: AiAction, resume = false) {
    if (working) return;
    const saved = resume ? pendingAssistance(assistanceKey) : undefined;
    if (!resume && pending) {
      setError("Resume the pending Cursor request before starting another request for this question.");
      return;
    }
    const body = saved?.body ?? {
      action, prompt, options, details: bodyDetails, correct_options: action === "solution" ? correct : [],
    };
    if (saved) {
      setPrompt(String(body.prompt)); setOptions(body.options as string[]); setDetails(body.details as QuestionDetails);
      setCorrect((saved.draft?.correct as number[]) ?? []);
      setExplanation(String(saved.draft?.explanation ?? explanation));
      if (saved.draft?.path) setPath(saved.draft.path as Selection);
      setDifficulty((saved.draft?.difficulty as Difficulty | "") ?? difficulty);
      setLabels(String(saved.draft?.labels ?? labels));
    }
    const controller = new AbortController();
    assistanceController.current = controller;
    setWorking(action === "answer" ? "Getting the AI answer key…" : action === "solution" ? "Getting the AI solution…" : "Getting the AI key and solution…");
    setError(""); setSuggestion("");
    try {
      const result = await requestAssistance(body, assistanceKey, setWorking, setCursorJob, controller.signal,
        saved?.draft ?? { path, correct, explanation, difficulty, labels });
      if (controller.signal.aborted) return;
      if (result.answers) { setCorrect(result.answers); setChoiceType(result.answers.length > 1 ? "multiple" : "single"); }
      if (result.solution) setExplanation(result.solution);
      setSuggestion("AI suggestion added to the editor. Verify it before saving.");
    } catch (e) { if (!controller.signal.aborted) setError(errorMessage(e)); }
    finally { setWorking(""); setPending(pendingAssistance(assistanceKey)); }
  }

  async function cancelAssistance() {
    if (!cursorJob || cancelling) return;
    setCancelling(true);
    try {
      const job = await cancelCursorJob(cursorJob.job_id);
      setCursorJob(job);
      if (job.status === "CANCELLED") {
        assistanceController.current?.abort();
        sessionStorage.removeItem(assistanceKey);
        setPending(undefined); setWorking(""); setSuggestion("Cursor request cancelled.");
      }
    } catch (error) { setError(errorMessage(error)); }
    finally { setCancelling(false); }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!canFile || busy || working) return;
    if (!hasContent) {
      setError("Enter a question and provide text or an image for every option.");
      return;
    }
    setBusy(true);
    setError("");
    const body = { node_id: deepest, prompt, options, correct_options: correct, explanation: explanation || null, difficulty: difficulty || null, details: bodyDetails };
    try {
      if (question) await api.put(endpoint + "/" + question.id + "?expected_updated_at=" + encodeURIComponent(question.updated_at), body);
      else await api.post(endpoint, body);
      onSaved(question ? "Question updated." : "Question added.");
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return <dialog ref={dialog} className="bank-edit-dialog" aria-label={question ? "Edit question #" + question.id : "Add question"}
    onCancel={event => { event.preventDefault(); if (!busy && !working) leave(onClose); }}
    onClick={event => { if (event.target === dialog.current && !busy && !working) leave(onClose); }}>
    <form ref={formRef} tabIndex={-1} className="question-bank-editor bank-edit-form" aria-label={question ? "Edit question" : "Add question"} onSubmit={save}>
      <header className="bank-edit-header">
        <div className="bank-edit-heading">
          <div className="bank-edit-status-line">
            <h2>{question ? "Edit Q#" + question.id : "Add Question"}</h2>
            <label className="bank-review-toggle">Status
              <input type="checkbox" role="switch" aria-label="Reviewed" checked={!details.draft} disabled={busy || !!working}
                onChange={event => setDetails(current => ({ ...current, draft: !event.target.checked }))} />
            </label>
            <span className={"bank-edit-badge" + (!details.draft ? " is-reviewed" : "")}>{details.draft ? "Draft" : "Reviewed"}</span>
            <span className="bank-edit-save-state">{busy ? "Saving…" : dirty ? "Unsaved" : "✓ Saved"}</span>
          </div>
          <p className="muted" role="status">{dirty ? "Unsaved changes" : "No unsaved changes"}</p>
        </div>
        <div className="bank-edit-header-actions">
          <button type="submit" disabled={busy || !!working || !canFile || !dirty}><Icon path="M5 3h12l4 4v14H3V3h2Zm2 0v6h10V3M7 21v-8h10v8" size={17} />{busy ? "Saving…" : "Save Changes"}</button>
          <button type="button" className="secondary bank-edit-close" aria-label="Close editor" title="Close editor" disabled={busy || !!working}
            onClick={() => leave(onClose)}>×</button>
        </div>
      </header>
      <div className="bank-edit-body">
        <aside className="bank-edit-sidebar" aria-label="Properties">
          <h3 className="bank-properties-title"><Icon path="M4 6h16M4 12h16M4 18h16M9 3v6m6 0v6m-6 0v6" /> Properties</h3>
          <fieldset className="bank-properties-scroll" disabled={busy || !!working}>
            <details className="bank-property-group" open>
              <summary>Tags &amp; Labels</summary>
              <div className="bank-edit-properties-grid">
                <label className="bank-property-exam">Exam Level<input list="bank-exam-levels" maxLength={80} value={details.exam_level ?? ""}
                  placeholder="Select exam level" onChange={event => setDetails(current => ({ ...current, exam_level: event.target.value }))} /></label>
                <datalist id="bank-exam-levels">{[...new Set([...catalog.curricula.map(item => item.name), details.exam_level].filter(Boolean))]
                  .map(name => <option value={name} key={name} />)}</datalist>
                <TaxonomyPicker values={path} onChange={setPath} catalog={catalog} nodeData={nodeData} />
                <label className="bank-property-difficulty">Difficulty<select value={difficulty} onChange={event => {
                  const value = event.target.value as Difficulty | ""; setDifficulty(value); setDetails(current => ({ ...current, difficulty_level: value }));
                }}><option value="">Unspecified</option><option value="easy">Easy</option><option value="medium">Medium</option>
                  <option value="hard">Hard</option><option value="very_hard">Very Hard</option></select></label>
                <label className="bank-property-type">Question Type<select value={choiceType} onChange={event => {
                  setChoiceType(event.target.value); if (event.target.value === "single") setCorrect(current => current.slice(0, 1));
                }}><option value="single">MCQ Single</option><option value="multiple">MCQ Multiple</option></select></label>
                <div className="bank-property-labels">
                  <label htmlFor="bank-new-label">Labels</label>
                  <div className="bank-edit-labels">
                    {labelValues.map(label => <span key={label}>{label}<button type="button" aria-label={"Remove label " + label}
                      onClick={() => setLabels(labelValues.filter(value => value !== label).join(", "))}>×</button></span>)}
                    <input id="bank-new-label" aria-label="Add label" value={newLabel} maxLength={60} placeholder="Add label…"
                      onChange={event => setNewLabel(event.target.value)} onBlur={addLabel} onKeyDown={event => {
                        if (event.key === "Enter" || event.key === ",") { event.preventDefault(); addLabel(); }
                      }} />
                  </div>
                </div>
              </div>
              {selected?.effective_archived && <p className="muted">This question retains its archived syllabus path. Choose an active path to move it.</p>}
              {!retained && hasChildren && <p className="muted">Choose the most specific topic or subtopic.</p>}
            </details>
            <details className="bank-property-group bank-extra-properties">
              <summary>Source &amp; Test</summary>
              <div className="question-bank-grid">
                <label>Source type<select value={details.source_type ?? ""} onChange={event => setDetails(current => ({ ...current, source_type: event.target.value as QuestionDetails["source_type"] }))}>
                  <option value="">Choose source</option><option value="pyq">Previous year question</option><option value="test">Created test</option><option value="organization">Organization</option>
                </select></label>
                {details.source_type === "pyq" && <label>PYQ year<input type="number" min={1900} max={2200} value={details.pyq_year ?? ""}
                  onChange={event => setDetails(current => ({ ...current, pyq_year: event.target.value ? Number(event.target.value) : undefined }))} /></label>}
                <label>Test series<input maxLength={120} value={details.test_series ?? ""} onChange={event => setDetails(current => ({ ...current, test_series: event.target.value }))} /></label>
                <label>Test<input maxLength={120} value={details.test ?? ""} onChange={event => setDetails(current => ({ ...current, test: event.target.value }))} /></label>
              </div>
            </details>
            <label className="bank-diagram-review"><input type="checkbox" checked={!!details.diagram_review}
              onChange={event => setDetails(current => ({ ...current, diagram_review: event.target.checked }))} />Diagram needs review</label>
          </fieldset>
          <section className="bank-edit-ai" aria-label="AI Edit">
            <h3><Icon path="M5 7h14v12H5V7Zm7-4v4M2 11h3m14 0h3M8 19v3m8-3v3M8 11h.01M16 11h.01M9 15h6" /> AI Edit</h3>
            <fieldset disabled={busy || !!working}>
              <label>AI provider<select value={details.ai_provider ?? "chatgpt"}
                onChange={event => setDetails(current => ({ ...current, ai_provider: event.target.value as QuestionDetails["ai_provider"] }))}>
                <option value="chatgpt">ChatGPT</option><option value="claude">Claude</option><option value="cursor">Cursor</option><option value="third_party">Third-party AI</option>
              </select></label>
              <label>Generate<select value={aiAction} onChange={event => setAiAction(event.target.value as AiAction)}>
                <option value="key_solution">Key and solution</option><option value="answer">Key only</option><option value="solution">Solution only</option>
              </select></label>
              <p className="muted">This sends the question, answer choices and attached question images to the selected provider.</p>
              <button type="button" className="ai-action" disabled={!!pending || !hasContent || !!details.diagram_review}
                onClick={() => void assist(aiAction)}>{aiAction === "key_solution" ? "Get Key & Solution from AI" : aiAction === "answer" ? "Get Key from AI" : "Get Solution from AI"}</button>
            </fieldset>
            {(busy || working) && <TaskProgress label={working || "Saving question…"} />}
            {cursorJob && <div className="bank-ai-job-actions">
              {cursorJob.agent_url && <a href={cursorJob.agent_url} target="_blank" rel="noreferrer">Open Cursor job</a>}
              {!!working && <button type="button" className="secondary" disabled={cancelling} onClick={() => void cancelAssistance()}>{cancelling ? "Cancelling…" : "Cancel AI request"}</button>}
            </div>}
            {pending && !working && <button type="button" className="secondary" onClick={() => void assist(pending.body.action as AiAction, true)}>Resume AI request</button>}
          </section>
        </aside>
        <fieldset className="bank-edit-content" aria-label="Question content" disabled={busy || !!working}>
          {passageOpen ? <section className="bank-edit-card bank-edit-passage">
            <h3>Passage / Instruction</h3>
            <QuestionTextField label="Passage or instruction (optional)" value={details.passage ?? ""} multiline maxLength={8000} placeholder="Enter passage or instruction…"
              onChange={value => setDetails(current => ({ ...current, passage: value }))} />
          </section> : <button type="button" className="secondary bank-add-passage" onClick={() => setPassageOpen(true)}><Icon path={iconPaths.syllabus} /> Add Passage/Instruction</button>}
          <section className="bank-edit-card bank-edit-question">
            <h3>Question</h3>
            <QuestionTextField label="Question" value={prompt} onChange={setPrompt} maxLength={8000} multiline placeholder="Enter question…" />
            {diagram("prompt", "Question")}
          </section>
          <section className="bank-edit-card bank-edit-options" aria-label="Answer key (optional)">
            <header><h3>Options</h3><span className="muted">{choiceType === "multiple" ? "Select the correct options below" : "Select the correct option below"}</span></header>
            <div className="bank-edit-option-list">
              {options.map((option, index) => <div key={index} className={"bank-edit-option" + (correct.includes(index) ? " is-correct" : "")}>
                <button type="button" role="checkbox" aria-checked={correct.includes(index)} aria-label={"Correct answer " + letters[index]}
                  className="bank-option-letter" title={"Select option " + letters[index] + " as correct"} onClick={() => toggleAnswer(index)}>{letters[index]}</button>
                <QuestionTextField label={"Option " + letters[index]} value={option} maxLength={2000} placeholder={"Enter option " + letters[index] + "…"}
                  onChange={value => setOptions(current => current.map((text, item) => item === index ? value : text))} />
                {diagram(String(index), "Option " + letters[index], true)}
                <button type="button" className="danger-action bank-option-remove" disabled={options.length <= 2}
                  title={"Remove option " + letters[index]} aria-label={"Remove option " + letters[index]} onClick={() => removeOption(index)}>×</button>
              </div>)}
            </div>
            <button type="button" className="secondary bank-add-option" disabled={options.length >= 6} onClick={() => setOptions(current => [...current, ""])}>
              <span aria-hidden="true">＋</span> Add Option</button>
          </section>
          <section className="bank-edit-card bank-edit-solution">
            <h3>Solution</h3>
            <QuestionTextField label="Solution (optional)" value={explanation} onChange={setExplanation} maxLength={8000} multiline placeholder="Add a solution (optional)…" />
            {diagram("explanation", "Solution")}
          </section>
          {suggestion && <p className="bank-edit-feedback" role="status">{suggestion}</p>}
          {error && <p className="error" role="alert">{error}</p>}
        </fieldset>
      </div>
      <footer className="bank-edit-footer">
        <button type="button" className="secondary" disabled={!previous || busy || !!working} onClick={() => previous && leave(previous)}><span aria-hidden="true">←</span> Previous</button>
        <div className="bank-question-position">Question <strong>{question ? position : "New"}</strong>{question && <> of <strong>{total}</strong></>}</div>
        <button type="button" className="secondary" disabled={!next || busy || !!working} onClick={() => next && leave(next)}>Next <span aria-hidden="true">→</span></button>
      </footer>
    </form>
  </dialog>;

}

function TeacherTagEditor({ question, catalog, onClose, onSaved }: {
  question: Question;
  catalog: Catalog;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [values, setValues] = useState(() => pathFor(question.taxonomy));
  const [suggest, setSuggest] = useState(false);
  const [level, setLevel] = useState<"chapter" | "topic" | "subtopic">("chapter");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const nodeData = useNodes(values.curriculum, true);
  const { nodes, loading } = nodeData;
  const activeSyllabus = catalog.curricula.some(c => c.id === values.curriculum && !c.archived);
  const selected = nodes.find(n => n.id === (values.subtopic || values.topic || values.chapter));
  const chapter = nodes.find(n => n.id === values.chapter && !n.effective_archived);
  const topic = nodes.find(n => n.id === values.topic && !n.effective_archived);
  const parent = level === "topic" ? chapter : level === "subtopic" ? topic : undefined;
  const children = !!selected && nodes.some(n => n.parent_id === selected.id && !n.effective_archived);
  const canTag = !!selected && selected.id !== question.node_id && !selected.effective_archived && !children && activeSyllabus;
  const canSuggest = activeSyllabus && !loading && !nodeData.error && !!name.trim() && (level === "chapter" || !!parent);

  useEffect(() => {
    form.current?.scrollIntoView({ block: "start" });
    form.current?.focus({ preventScroll: true });
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || (suggest ? !canSuggest : !canTag)) return;
    setBusy(true);
    setError("");
    const url = `${taggingApi}/questions/${question.id}`;
    const expected_node_id = question.node_id;
    try {
      if (suggest) {
        await api.post(`${url}/requests`, { expected_node_id, level, parent_id: parent?.id ?? null, name: name.trim() });
        onSaved("Sent for admin approval. The question's current tag is unchanged.");
      } else if (selected) {
        await api.put(url, { expected_node_id, node_id: selected.id });
        onSaved("Question tag updated.");
      }
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return <form ref={form} tabIndex={-1} className="card question-bank-editor" aria-label="Tag question" onSubmit={submit}>
    {busy && <TaskProgress label={suggest ? "Sending syllabus suggestion…" : "Saving question tag…"} />}
    <fieldset disabled={busy}>
      <legend>Tag question #{question.id}</legend>
      <p className="question-bank-prompt"><LatexText value={question.prompt} /></p>
      <p className="muted">Current tag: {filingLabel(question.taxonomy)}</p>
      <TaxonomyPicker values={values} onChange={next => { setValues(next); setError(""); }}
        catalog={catalog} nodeData={nodeData} fixedSubject fixedCurriculum />
      {!activeSyllabus && <p className="muted">This syllabus is archived. An admin must unarchive it before you can tag questions.</p>}
      {!suggest && children && <p className="muted">Choose the most specific topic or subtopic.</p>}
      {suggest && <>
        <p className="muted">An admin must approve the new entry before it is added to the syllabus and applied to this question.</p>
        <div className="question-bank-grid">
          <label>Add a missing<select value={level} onChange={e => setLevel(e.target.value as typeof level)}>
            <option value="chapter">Chapter</option>
            <option value="topic">Topic in selected chapter</option>
            <option value="subtopic">Subtopic in selected topic</option>
          </select></label>
          <label>New {level} name<input required maxLength={160} value={name} onChange={e => setName(e.target.value)} /></label>
        </div>
        {level !== "chapter" && <p className="muted">{parent ? `Add under ${parent.name}.` :
          `Select an active ${level === "topic" ? "chapter" : "topic"} above first.`}</p>}
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row-actions">
        <button type="submit" disabled={suggest ? !canSuggest : !canTag}>{busy ? "Saving…" : suggest ? "Send for approval" : "Save tag"}</button>
        <button type="button" className="secondary" disabled={!activeSyllabus} onClick={() => {
          if (!suggest) setLevel(topic ? "subtopic" : chapter ? "topic" : "chapter");
          setSuggest(!suggest); setError("");
        }}>{suggest ? "Use existing tag" : "Suggest missing concept"}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </fieldset>
  </form>;
}

function QuestionChoices({ question }: { question: Question }) {
  const answers = answersFor(question);
  return <ol className="question-bank-card-choices" type="A" aria-label="Answer choices">
    {question.options.map((option, i) => <li key={i} className={answers.includes(i) ? "bank-correct" : undefined}>
      <LatexText value={option} />{question.details?.images?.[i] && <img className="bank-image" src={question.details.images[i]} alt={"Option " + letters[i] + " diagram"} />}
      {answers.includes(i) && <strong> · Correct</strong>}
    </li>)}
  </ol>;
}

function QuestionView({ question, onClose }: { question: Question; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  function close() { dialog.current?.close(); onClose(); }
  return <dialog ref={dialog} className="card bank-question-view" onClose={onClose} onClick={event => { if (event.target === dialog.current) close(); }} aria-label="Question details">
    <header className="row-actions"><h2>Question details</h2><button type="button" className="secondary" onClick={close}>Close</button></header>
    <FilingBadges value={question.taxonomy}/>
    {question.details?.diagram_review && <p role="status">Diagram needs review</p>}
    {question.details?.passage && <><h3>Passage or instruction</h3><p className="question-bank-prompt"><LatexText value={question.details.passage} /></p></>}
    <h3>Question</h3><p className="question-bank-prompt"><LatexText value={question.prompt} /></p>
    {question.details?.images?.prompt && <img className="bank-image" src={question.details.images.prompt} alt="Question diagram" />}
    <h3>Options</h3><QuestionChoices question={question} />
    {!answersFor(question).length && <p className="muted">Answer key not provided</p>}
    <h3>Solution</h3>
    {question.explanation && <p className="question-bank-prompt"><LatexText value={question.explanation} /></p>}
    {question.details?.images?.explanation && <img className="bank-image" src={question.details.images.explanation} alt="Solution diagram" />}
    {!question.explanation && !question.details?.images?.explanation && <p className="muted">Solution not provided</p>}
  </dialog>;
}

const metadataFields = { exam_level: "Exam level", test_series: "Test series", test: "Test", label: "Label" };
const emptyMetadata = { exam_level: "", test_series: "", test: "", label: "" };

export default function QuestionBank() {
  const { user } = useAuth();
  const teacher = user?.role === "teacher";
  const canView = !!user?.permissions?.[teacher ? "question_bank" : "exams"]?.includes("view");
  const canEdit = !teacher && canView && !!user?.permissions?.exams?.includes("edit");
  const canViewSyllabus = !!user?.permissions?.subjects?.includes("view");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [path, setPath] = useState(emptyPath);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("active");
  const [difficulty, setDifficulty] = useState("");
  const [metadata, setMetadata] = useState(emptyMetadata);
  const [questionType, setQuestionType] = useState("");
  const [draft, setDraft] = useState("");
  const [related, setRelated] = useState<string[]>([]);
  const [searching, setSearching] = useState(false);
  const [layout, setLayout] = useState<"grid" | "list">("grid");
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [view, setView] = useState<Question>();
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkAiBusy, setBulkAiBusy] = useState("");
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<Page>();
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
  const [importPath, setImportPath] = useState<Selection | null>(null);
  const [archiving, setArchiving] = useState<number | null>(null);
  const browsePath = teacher ? { ...path, subject: catalog?.subjects[0]?.id ?? 0 } : path;
  const nodeData = useNodes(canView ? path.curriculum : 0, teacher);
  const [requestRevision, setRequestRevision] = useState(0);

  useEffect(() => {
    if (!canView) return;
    let active = true;
    const load = teacher ? api.get<Catalog>(`${taggingApi}/catalog`) :
      Promise.all([api.get<Curriculum[]>("/api/syllabus/curricula"), api.get<Subject[]>("/api/subjects")])
        .then(([curricula, subjects]) => ({ curricula, subjects }));
    load.then(
      data => { if (active) setCatalog(data); },
      e => { if (active) setCatalogError(errorMessage(e)); },
    );
    return () => { active = false; };
  }, [canView, catalogAttempt, teacher]);

  const params = new URLSearchParams({ status, limit: String(pageSize), offset: String(offset) });
  if (query) params.set("q", query);
  if (difficulty) params.set("difficulty", difficulty);
  if (questionType) params.set("question_type", questionType);
  if (draft) params.set("draft", draft);
  Object.entries(metadata).forEach(([field, value]) => { if (value.trim()) params.set(field, value.trim()); });
  related.forEach(term => params.append("related", term));
  Object.entries(path).forEach(([level, id]) => { if (id) params.set(`${level}_id`, String(id)); });
  const listUrl = `${endpoint}?${params}`;

  useEffect(() => {
    if (!canView) return;
    let active = true;
    setLoading(true);
    setSelectedIds([]);
    setListError("");
    api.get<Page>(listUrl).then(
      next => {
        if (!active) return;
        if (offset > 0 && next.total <= offset) {
          setOffset(Math.floor(Math.max(next.total - 1, 0) / pageSize) * pageSize);
        } else {
          setPage(next);
          setLoading(false);
        }
      },
      e => {
        if (active) { setPage(undefined); setListError(errorMessage(e)); setLoading(false); }
      },
    );
    return () => { active = false; };
  }, [canView, listUrl, offset, revision]);

  const openEditor = (next: Editor) => {
    setImportPath(null);
    setEditor(next);
    setNotice("");
    setActionError("");
  };

  async function deleteQuestion(question: Question) {
    if (!window.confirm("Delete this question permanently?")) return;
    setArchiving(question.id); setNotice(""); setActionError("");
    try {
      await api.del(`${endpoint}/${question.id}`);
      setRevision(current => current + 1); setNotice("Question deleted.");
    } catch (e) { setActionError(errorMessage(e)); }
    finally { setArchiving(null); }
  }

  async function toggleArchive(question: Question) {
    setArchiving(question.id);
    setNotice("");
    setActionError("");
    try {
      await api.put(`${endpoint}/${question.id}/archive`, { archived: !question.archived });
      setRevision(current => current + 1);
      setNotice(question.archived ? "Question restored." : "Question archived. Find it using the Archived filter.");
    } catch (e) {
      setActionError(errorMessage(e));
    } finally {
      setArchiving(null);
    }
  }

  async function aiSearch() {
    const prompt = search.trim();
    if (!prompt || searching) return;
    setSearching(true); setActionError("");
    try {
      const { terms } = await api.post<{ terms: string[] }>(endpoint + "/assist", { action: "search", prompt });
      setQuery(prompt); setRelated(terms); setOffset(0);
    } catch (error) { setActionError(errorMessage(error)); }
    finally { setSearching(false); }
  }

  async function archiveSelected() {
    if (!selectedIds.length || bulkBusy || !window.confirm("Delete the selected questions?")) return;
    setBulkBusy(true); setActionError(""); setNotice("");
    try {
      await Promise.all(selectedIds.map(id => api.del(`${endpoint}/${id}`)));
      setNotice("Selected questions deleted."); setRevision(value => value + 1);
    } catch (error) { setActionError(errorMessage(error)); }
    finally { setBulkBusy(false); }
  }

  const bulkAssistanceKey = "question-bank-ai-bulk-" + user?.id;
  const [bulkProgress, setBulkProgress] = useState<{ label: string; completed: number; total: number }>();
  const [bulkProvider, setBulkProvider] = useState<AiProvider | "">("");
  const [reviewResults, setReviewResults] = useState<BulkResult[]>([]);
  const [reviewSelection, setReviewSelection] = useState<string[]>([]);
  const [pendingBulk, setPendingBulk] = useState(() => pendingAssistance(bulkAssistanceKey));
  const bulkController = useRef<AbortController | null>(null);
  useEffect(() => () => bulkController.current?.abort(), []);

  async function bulkAi(action: AiAction, resume = false) {
    if ((!selectedIds.length && !resume) || bulkAiBusy) return;
    if (pendingBulk && !resume) { setActionError("Resume the pending bulk AI request first."); return; }
    if (!resume && !window.confirm("Send " + selectedIds.length + " selected question(s), including question text and images, to the chosen AI provider?")) return;
    setBulkAiBusy(action); setActionError("");
    try {
      const controller = new AbortController();
      bulkController.current = controller;
      const body = resume ? pendingAssistance(bulkAssistanceKey)?.body : { action, ids: selectedIds, ...(bulkProvider ? { provider: bulkProvider } : {}) };
      if (!body) return;
      const result = await requestBulkAssistance(body, bulkAssistanceKey,
        (label, completed, total) => setBulkProgress({ label, completed, total }), controller.signal);
      const ready = result.results.filter(item => item.status === "FINISHED" && !item.applied);
      setReviewResults(result.results);
      setReviewSelection([]);
      setNotice(ready.length ? ready.length + " AI suggestion(s) ready for review." : "No new suggestions were ready to review.");
    } catch (error) { setActionError(errorMessage(error)); }
    finally { setBulkAiBusy(""); setBulkProgress(undefined); setPendingBulk(pendingAssistance(bulkAssistanceKey)); }
  }

  async function saveReviewed() {
    if (!reviewSelection.length || bulkAiBusy) return;
    if (!window.confirm("Save AI changes to " + reviewSelection.length + " reviewed question(s)?")) return;
    setBulkAiBusy("Applying reviewed suggestions"); setActionError("");
    let saved = 0;
    for (const [index, id] of reviewSelection.entries()) {
      setBulkProgress({ label: "Saving reviewed suggestions…", completed: index, total: reviewSelection.length });
      try {
        await applyAssistance(id);
        saved++;
        setReviewResults(current => current.map(item => item.job_id === id ? { ...item, applied: true, reason: undefined } : item));
      } catch (error) {
        setReviewResults(current => current.map(item => item.job_id === id ? { ...item, reason: errorMessage(error) } : item));
      }
    }
    setBulkProgress(undefined); setBulkAiBusy(""); setReviewSelection([]);
    setNotice(saved + " reviewed question(s) updated.");
    if (saved) setRevision(value => value + 1);
  }

  function editQuestion(question: Question) { openEditor({ question, path: pathFor(question.taxonomy) }); }

  if (!canView) return <p className="card">You do not have permission to view the Question Bank.</p>;
  const activeSyllabus = catalog?.curricula.some(c => !c.archived);
  const initialPath = catalog?.curricula.some(c => c.id === path.curriculum && !c.archived) ? path : emptyPath;
  const editorIndex = page?.items.findIndex(question => question.id === editor?.question?.id) ?? -1;
  const previous = editorIndex > 0 ? page?.items[editorIndex - 1] : undefined;
  const next = editorIndex >= 0 ? page?.items[editorIndex + 1] : undefined;
  return <>
    <PageTitle icon="exams" subtitle={teacher ? `Tag questions for ${catalog?.subjects[0]?.name ?? user?.teacher_subject_name ?? "your assigned subject"}.` :
      "Write, file, and find reusable multiple-choice questions by syllabus."}>Question Bank</PageTitle>
    {(teacher || user?.role === "admin") && <QuestionTagRequests key={user?.id} admin={!teacher} revision={requestRevision}
      onReviewed={() => {
        setRequestRevision(value => value + 1);
        setRevision(value => value + 1);
        nodeData.retry();
      }} />}
    <div className="card question-bank-filters">
      <div className="bank-results-header"><h2>Filter questions</h2><button type="button" className="secondary" disabled={loading || searching}
        onClick={() => { setCatalogError(""); setCatalogAttempt(value => value + 1); setRevision(value => value + 1); nodeData.retry(); }}>Refresh Question Bank</button></div>
      <div className="row-actions">
        {canEdit && <button type="button" disabled={!activeSyllabus || !!importPath || !!editor || archiving !== null}
          onClick={() => openEditor({ path: initialPath })}>Add question</button>}
        {canEdit && <button type="button" className="secondary" disabled={!catalog || !!editor || !!importPath || archiving !== null}
          onClick={() => { setImportPath(initialPath); setNotice(""); setActionError(""); }}>Import questions</button>}
        {canViewSyllabus && <Link to="/syllabus">Syllabus library</Link>}
      </div>
      <form className="bank-search" aria-label="Search questions" onSubmit={e => {
        e.preventDefault(); setQuery(search.trim()); setRelated([]); setOffset(0);
      }}>
        <label>Search questions<input type="search" maxLength={200} value={search} onChange={e => setSearch(e.target.value)}
          placeholder="Question, answer option or explanation" /></label>
        <div className="row-actions">
          <button type="submit" disabled={searching}>Search</button>
          {canEdit && <button type="button" className="secondary" disabled={!search.trim() || searching} onClick={() => void aiSearch()}>AI Search</button>}
          <button type="button" className="secondary" disabled={searching} onClick={() => {
            setSearch(""); setQuery(""); setRelated([]); setPath(emptyPath); setDifficulty(""); setStatus("active");
            setMetadata(emptyMetadata); setQuestionType(""); setDraft(""); setOffset(0);
          }}>Clear filters</button>
        </div>
      </form>
      {searching && <TaskProgress label="Finding related search terms…" />}
      {related.length > 0 && <p className="muted">Related terms: {related.join(", ")}</p>}
      <div className="question-bank-grid">
        {Object.entries(metadataFields).map(([field, label]) => {
          const key = field as keyof typeof metadata;
          return <label key={field}>{label}<input type="search" maxLength={key === "exam_level" ? 80 : key === "label" ? 60 : 120}
            value={metadata[key]} onChange={event => { setMetadata({ ...metadata, [key]: event.target.value }); setOffset(0); }} /></label>;
        })}
      </div>
      {catalog && <TaxonomyPicker values={browsePath} onChange={next => { setPath(teacher ? { ...next, subject: 0 } : next); setOffset(0); }}
        catalog={catalog} nodeData={nodeData} browse fixedSubject={teacher} />}
      {!catalog && (catalogError ?
        <div className="row-actions" role="alert"><span className="error">{catalogError}</span><button type="button" className="secondary" onClick={() => {
          setCatalogError(""); setCatalogAttempt(current => current + 1);
        }}>Retry syllabus list</button></div> : <TaskProgress label="Loading syllabi…" />)}
      {canEdit && catalog && !activeSyllabus && <p className="muted">Add or unarchive a syllabus with an active concept before filing a new question.</p>}
      <div className="question-bank-grid">
        <label>Question type<select value={questionType} onChange={e => { setQuestionType(e.target.value); setOffset(0); }}>
          <option value="">All types</option><option value="single">Single choice</option><option value="multiple">Multiple choice</option><option value="unkeyed">Answer key missing</option>
        </select></label>
        <label>Draft status<select value={draft} onChange={e => { setDraft(e.target.value); setOffset(0); }}>
          <option value="">All questions</option><option value="true">Draft</option><option value="false">Ready</option>
        </select></label>
        <label>Difficulty<select value={difficulty} onChange={e => { setDifficulty(e.target.value); setOffset(0); }}>
          <option value="">All difficulties</option><option value="unspecified">Unspecified</option><option value="easy">Easy</option>
          <option value="medium">Medium</option><option value="hard">Hard</option><option value="very_hard">Very hard</option>
        </select></label>
        <label>Question status<select value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}>
          <option value="active">Active</option><option value="archived">Archived</option><option value="all">All questions</option>
        </select></label>
      </div>
    </div>
    {importPath && catalog && canEdit && <QuestionImport catalog={catalog} initialPath={importPath}
      onClose={() => setImportPath(null)} onSaved={message => {
        setImportPath(null); setOffset(0); setRevision(value => value + 1); setNotice(message);
      }} />}
    {editor && catalog && canEdit && <QuestionEditor key={editor.question?.id ?? "new"} editor={editor} catalog={catalog}
      previous={previous && (() => editQuestion(previous))} next={next && (() => editQuestion(next))}
      position={offset + editorIndex + 1} total={page?.total ?? 0}
      onClose={() => setEditor(null)} onSaved={message => {
        if (!editor.question) setOffset(0);
        setEditor(null); setRevision(current => current + 1); setNotice(message);
      }} />}
    {teacher && editor?.question && catalog && <TeacherTagEditor key={editor.question.id} question={editor.question} catalog={catalog}
      onClose={() => setEditor(null)} onSaved={message => {
        setEditor(null); setRevision(value => value + 1); setRequestRevision(value => value + 1); setNotice(message);
      }} />}
    {notice && <p role="status">{notice}</p>}
    {pendingBulk && !bulkAiBusy && <button type="button" className="secondary" onClick={() => void bulkAi(pendingBulk.body.action as AiAction, true)}>Resume bulk AI request</button>}
    {bulkProgress && <TaskProgress label={bulkProgress.label} value={bulkProgress.completed} max={bulkProgress.total} />}
    {reviewResults.length > 0 && canEdit && <section className="card form-stack" aria-label="Review AI suggestions">
      <h2>Review AI suggestions</h2>
      <p>Select the suggestions you have checked. Saving will replace the corresponding keys or solutions.</p>
      {reviewResults.map(item => <article className="card form-stack" key={item.id}>
        <strong>Question #{item.id}{item.applied ? " · Saved" : ""}</strong>
        {item.prompt && <div><LatexText value={item.prompt} /></div>}
        {item.result?.answers && <div><strong>Suggested key</strong><ul>{item.result.answers.map(index => <li key={index}>
          {letters[index]}. {item.options?.[index] ? <LatexText value={item.options[index]} /> : "See the question diagram"}
        </li>)}</ul></div>}
        {item.result?.solution && <div><strong>Suggested solution</strong><div><LatexText value={item.result.solution} /></div></div>}
        {item.status === "FINISHED" && !item.applied && item.job_id && <label className="inline-check">
          <input type="checkbox" disabled={!!bulkAiBusy} checked={reviewSelection.includes(item.job_id)} onChange={event => {
            const id = item.job_id!;
            setReviewSelection(current => event.target.checked ? [...current, id] : current.filter(value => value !== id));
          }} />Save this suggestion
        </label>}
        {(item.reason || item.error) && <p className="error" role="status">{item.reason || item.error}</p>}
      </article>)}
      <div className="row-actions">
        <button type="button" disabled={!!bulkAiBusy || !reviewSelection.length} onClick={() => void saveReviewed()}>Save reviewed suggestions ({reviewSelection.length})</button>
        <button type="button" className="secondary" disabled={!!bulkAiBusy} onClick={() => { setReviewResults([]); setReviewSelection([]); }}>Close review</button>
      </div>
    </section>}
    {actionError && <p className="error" role="alert">{actionError}</p>}
    {view && <QuestionView question={view} onClose={() => setView(undefined)} />}
    {(archiving !== null || bulkBusy || (!!bulkAiBusy && !bulkProgress)) && <TaskProgress label={bulkAiBusy ? "Working on AI suggestions…" : "Updating archive status…"} />}
    {loading ? <TaskProgress label="Loading questions…" /> :
      listError ? <div className="row-actions" role="alert"><span className="error">{listError}</span>
        <button type="button" className="secondary" onClick={() => setRevision(current => current + 1)}>Retry list</button></div> :
      page && <>
        <div className="bank-results-header"><div><h2>Search results</h2><p className="muted" aria-live="polite">{page.total ?
          `Showing ${offset + 1}–${offset + page.items.length} of ${page.total} questions` : "No questions match these filters."}</p></div>
          <div className="row-actions">
            <button type="button" className="secondary" aria-pressed={layout === "grid"} onClick={() => setLayout("grid")}>Grid</button>
            <button type="button" className="secondary" aria-pressed={layout === "list"} onClick={() => setLayout("list")}>List</button>
            {canEdit && page.items.some(question => !question.archived) && <button type="button" className="secondary" disabled={bulkBusy}
              onClick={() => setSelectedIds(selectedIds.length ? [] : page.items.filter(question => !question.archived).map(question => question.id))}>
              {selectedIds.length ? "Clear selection" : "Select page"}</button>}
            {canEdit && selectedIds.length > 0 && <>
              <label>AI provider<select value={bulkProvider} disabled={!!bulkAiBusy} onChange={event => setBulkProvider(event.target.value as AiProvider | "")}>
                <option value="">Use each question’s provider</option><option value="chatgpt">ChatGPT</option><option value="claude">Claude</option>
                <option value="third_party">Third-party AI</option><option value="cursor">Cursor</option>
              </select></label>
              <button type="button" className="ai-action" disabled={bulkBusy || !!bulkAiBusy || archiving !== null || !!editor || !!importPath}
                onClick={() => void bulkAi("key_solution")}>Get Key &amp; Solution from AI ({selectedIds.length})</button>
              <button type="button" className="ai-action" disabled={bulkBusy || !!bulkAiBusy || archiving !== null || !!editor || !!importPath}
                onClick={() => void bulkAi("answer")}>Get Key from AI ({selectedIds.length})</button>
              <button type="button" className="ai-action" disabled={bulkBusy || !!bulkAiBusy || archiving !== null || !!editor || !!importPath}
                onClick={() => void bulkAi("solution")}>Get Solution from AI ({selectedIds.length})</button>
              <button type="button" className="danger-action" disabled={bulkBusy || !!bulkAiBusy || archiving !== null || !!editor || !!importPath}
                onClick={() => void archiveSelected()}>Delete selected ({selectedIds.length})</button>
            </>}
          </div></div>
        {page.items.length > 0 && <div className={"question-bank-cards" + (layout === "list" ? " bank-list" : "")}>
          {page.items.map(question => <article key={question.id} className="card question-bank-card" aria-labelledby={`bank-question-${question.id}`}>
            <header className="question-bank-card-meta muted">
              <div className="bank-chips">
                {canEdit && !question.archived && <input type="checkbox" aria-label={"Select question " + question.id} checked={selectedIds.includes(question.id)}
                  disabled={bulkBusy} onChange={e => setSelectedIds(e.target.checked ? [...selectedIds, question.id] : selectedIds.filter(id => id !== question.id))} />}
                <span>#{question.id}</span><span>{answersFor(question).length > 1 ? "Multiple choice" : answersFor(question).length ? "Single choice" : "Unkeyed"}</span>
                {(question.details?.difficulty_level || question.difficulty) && <span>{(question.details?.difficulty_level || question.difficulty)?.replace("_", " ")}</span>}{question.details?.draft && <span>Draft</span>}
                {question.archived && <span>Archived</span>}{question.taxonomy.archived && <span>Archived syllabus path</span>}
                {question.details?.diagram_review && <span>Diagram needs review</span>}
              </div>
            </header>
            <h2 id={`bank-question-${question.id}`} className="question-bank-prompt"><LatexText value={question.prompt} /></h2>
            {question.details?.images?.prompt && <img className="bank-image" src={question.details.images.prompt} alt="Question diagram" loading="lazy" />}
            <QuestionChoices question={question} />
            <FilingBadges value={question.taxonomy}/>
            <div className="bank-chips">{[question.details?.exam_level, question.details?.test_series, question.details?.test, ...(question.details?.labels ?? [])]
              .filter(Boolean).map((tag, i) => <span key={i}>{tag}</span>)}</div>
            <div className="row-actions">
              <button type="button" className="secondary" onClick={() => setView(question)}>View</button>
              {canEdit && <><button type="button" className="edit-action" disabled={!!editor || !!importPath || archiving !== null || bulkBusy || !catalog}
                onClick={() => editQuestion(question)}>Edit</button>
              <button type="button" className="danger-action" disabled={!!editor || !!importPath || archiving !== null || bulkBusy}
                onClick={() => void toggleArchive(question)}>{archiving === question.id ? "Updating…" : question.archived ? "Restore" : "Delete"}</button>
              </>}
            {teacher && !question.archived && <button type="button" className="secondary" disabled={!!editor || !catalog}
              onClick={() => editQuestion(question)}>Tag question</button>}
            </div>
          </article>)}
        </div>}
        {page.total > pageSize && <nav className="row-actions" aria-label="Question pages">
          <button type="button" className="secondary" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>Previous</button>
          <button type="button" className="secondary" disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>Next</button>
        </nav>}
      </>}
  </>;
}
