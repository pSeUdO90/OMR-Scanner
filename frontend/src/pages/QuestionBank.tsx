import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type Subject } from "../api";
import { useAuth } from "../auth";
import PageTitle from "../components/PageTitle";
import { curriculumLabel, type ConceptNode, type Curriculum } from "../syllabus";
import "./questionBank.css";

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
type Difficulty = "easy" | "medium" | "hard";
type Question = {
  id: number;
  node_id: number;
  prompt: string;
  options: string[];
  correct_option: number;
  explanation: string | null;
  difficulty: Difficulty | null;
  archived: boolean;
  taxonomy: Filing;
};
type Page = { items: Question[]; total: number };
type Catalog = { curricula: Curriculum[]; subjects: Subject[] };
type Editor = { question?: Question; path: Selection };
const errorMessage = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";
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

function useNodes(curriculum: number) {
  const [result, setResult] = useState<{ curriculum: number; nodes: ConceptNode[]; error: string }>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!curriculum) return;
    let active = true;
    api.get<ConceptNode[]>(`/api/syllabus/curricula/${curriculum}/nodes`).then(
      nodes => { if (active) setResult({ curriculum, nodes, error: "" }); },
      e => { if (active) setResult({ curriculum, nodes: [], error: errorMessage(e) }); },
    );
    return () => { active = false; };
  }, [curriculum, retry]);
  return {
    nodes: result?.curriculum === curriculum ? result.nodes : [],
    loading: !!curriculum && result?.curriculum !== curriculum,
    error: result?.curriculum === curriculum ? result.error : "",
    retry: () => { setResult(undefined); setRetry(current => current + 1); },
  };
}

function TaxonomyPicker({ values, onChange, catalog, nodeData, browse }: {
  values: Selection;
  onChange: (path: Selection) => void;
  catalog: Catalog;
  nodeData: ReturnType<typeof useNodes>;
  browse?: boolean;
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
    <label key={label}>{label}
      <select value={value} onChange={e => onPick(Number(e.target.value))} disabled={disabled}>
        <option value={0}>{placeholder}</option>
        {items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
  );
  const asChoices = (items: ConceptNode[]) => items.map(n => ({ id: n.id, name: n.name + (n.effective_archived ? " (archived)" : "") }));
  return <>
    <div className="question-bank-grid">
      {pick("Syllabus version", curriculum, catalog.curricula
        .filter(c => browse || !c.archived || c.id === curriculum)
        .map(c => ({ id: c.id, name: curriculumLabel(c) })),
      id => onChange({ ...emptyPath, curriculum: id }), browse ? "All syllabi" : "Choose a syllabus")}
      {pick("Subject", subject, subjects, id => onChange({ ...emptyPath, curriculum, subject: id }),
        browse ? "All subjects" : "Choose a subject", (!browse && !curriculum) || loading)}
      {pick("Chapter", chapter, asChoices(chapters), id => onChange({ ...emptyPath, curriculum, subject, chapter: id }),
        browse ? "All chapters" : "Choose a chapter", !curriculum || !subject || loading || !chapters.length)}
      {pick("Topic", topic, asChoices(topics), id => onChange({ ...emptyPath, curriculum, subject, chapter, topic: id }),
        browse ? "All topics" : topics.length ? "Choose a topic" : "No topics", !chapter || loading || !topics.length)}
      {pick("Subtopic", subtopic, asChoices(subtopics), id => onChange({ ...values, subtopic: id }),
        browse ? "All subtopics" : subtopics.length ? "Choose a subtopic" : "No subtopics", !topic || loading || !subtopics.length)}
    </div>
    {loading && <p className="muted" role="status">Loading syllabus path…</p>}
    {error && <div className="row-actions" role="alert"><span className="error">{error}</span><button type="button" className="secondary" onClick={retry}>Retry path</button></div>}
  </>;
}

function QuestionEditor({ editor, catalog, onClose, onSaved }: {
  editor: Editor;
  catalog: Catalog;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const question = editor.question;
  const [path, setPath] = useState(editor.path);
  const [prompt, setPrompt] = useState(question?.prompt ?? "");
  const [options, setOptions] = useState(question?.options ?? ["", "", "", ""]);
  const [correct, setCorrect] = useState(question?.correct_option ?? -1);
  const [explanation, setExplanation] = useState(question?.explanation ?? "");
  const [difficulty, setDifficulty] = useState<Difficulty | "">(question?.difficulty ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const nodeData = useNodes(path.curriculum);
  const deepest = path.subtopic || path.topic || path.chapter;
  const selected = nodeData.nodes.find(n => n.id === deepest);
  const retained = !!question && question.node_id === deepest;
  const hasChildren = nodeData.nodes.some(n => n.parent_id === deepest && !n.effective_archived);
  const canFile = retained || (!!selected && !selected.effective_archived && !hasChildren);

  useEffect(() => {
    formRef.current?.scrollIntoView({ block: "start" });
    formRef.current?.focus({ preventScroll: true });
  }, []);

  function removeOption(index: number) {
    setOptions(options.filter((_, i) => i !== index));
    setCorrect(correct === index ? -1 : correct > index ? correct - 1 : correct);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!canFile || busy) return;
    if (!prompt.trim() || options.some(option => !option.trim()) || correct < 0) {
      setError("Enter a question and every answer option, then choose the correct answer.");
      return;
    }
    if (new Set(options.map(option => option.trim().normalize("NFKC").replace(/\s+/g, " ").toLowerCase())).size !== options.length) {
      setError("Each answer option must be distinct.");
      return;
    }
    setBusy(true);
    setError("");
    const body = { node_id: deepest, prompt, options, correct_option: correct, explanation: explanation || null, difficulty: difficulty || null };
    try {
      if (question) await api.put(`${endpoint}/${question.id}`, body);
      else await api.post(endpoint, body);
      onSaved(question ? "Question updated." : "Question added.");
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return <form ref={formRef} tabIndex={-1} className="card question-bank-editor" aria-label={question ? "Edit question" : "Add question"} onSubmit={save}>
    <fieldset disabled={busy}>
      <legend>{question ? `Edit question #${question.id}` : "Add a question"}</legend>
      <TaxonomyPicker values={path} onChange={setPath} catalog={catalog} nodeData={nodeData} />
      {retained && (selected?.effective_archived || hasChildren) ?
        <p className="muted">The existing filing can be kept. To move it, choose an active syllabus path with no active children.</p> :
        <p className="muted">{hasChildren ? "Continue to the most specific topic or subtopic." : selected?.effective_archived ?
          "Choose an active syllabus path." : "File at a subtopic, or at a chapter or topic with no active children."}</p>}
      <label>Question<textarea required rows={3} maxLength={8000} value={prompt} onChange={e => setPrompt(e.target.value)} /></label>
      <div className="question-bank-options">
        {options.map((option, i) => <div key={i} className="question-bank-option">
          <label>Option {letters[i]}<textarea required rows={1} maxLength={2000} value={option}
            onChange={e => setOptions(options.map((text, index) => index === i ? e.target.value : text))} /></label>
          <button type="button" className="secondary" disabled={options.length <= 2}
            aria-label={`Remove option ${letters[i]}`} onClick={() => removeOption(i)}>Remove</button>
        </div>)}
      </div>
      <div className="row-actions">
        <button type="button" className="secondary" disabled={options.length >= 6} onClick={() => setOptions([...options, ""])}>Add option</button>
      </div>
      <div className="question-bank-grid">
        <label>Correct answer<select required value={correct} onChange={e => setCorrect(Number(e.target.value))}>
          <option value={-1} disabled>Choose an option</option>
          {options.map((option, i) => <option key={i} value={i}>
            {letters[i]}{option.trim() ? ` — ${option.trim().slice(0, 60)}` : ""}
          </option>)}
        </select></label>
        <label>Difficulty<select value={difficulty} onChange={e => setDifficulty(e.target.value as Difficulty | "")}>
          <option value="">Unspecified</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
        </select></label>
      </div>
      <label>Explanation (optional)<textarea rows={2} maxLength={8000} value={explanation} onChange={e => setExplanation(e.target.value)} /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row-actions">
        <button disabled={!canFile}>{busy ? "Saving…" : "Save question"}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </fieldset>
  </form>;
}

export default function QuestionBank() {
  const { user } = useAuth();
  const canView = !!user?.permissions?.exams?.includes("view");
  const canEdit = canView && !!user?.permissions?.exams?.includes("edit");
  const canViewSyllabus = !!user?.permissions?.subjects?.includes("view");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [path, setPath] = useState(emptyPath);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("active");
  const [difficulty, setDifficulty] = useState("");
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<Page>();
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
  const [archiving, setArchiving] = useState<number | null>(null);
  const nodeData = useNodes(canView ? path.curriculum : 0);

  useEffect(() => {
    if (!canView) return;
    let active = true;
    Promise.all([api.get<Curriculum[]>("/api/syllabus/curricula"), api.get<Subject[]>("/api/subjects")]).then(
      ([curricula, subjects]) => { if (active) setCatalog({ curricula, subjects }); },
      e => { if (active) setCatalogError(errorMessage(e)); },
    );
    return () => { active = false; };
  }, [canView, catalogAttempt]);

  const params = new URLSearchParams({ status, limit: String(pageSize), offset: String(offset) });
  if (query) params.set("q", query);
  if (difficulty) params.set("difficulty", difficulty);
  Object.entries(path).forEach(([level, id]) => { if (id) params.set(`${level}_id`, String(id)); });
  const listUrl = `${endpoint}?${params}`;

  useEffect(() => {
    if (!canView) return;
    let active = true;
    setLoading(true);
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
    setEditor(next);
    setNotice("");
    setActionError("");
  };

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

  if (!canView) return <p className="card">You do not have permission to view the Question Bank.</p>;
  const activeSyllabus = catalog?.curricula.some(c => !c.archived);
  return <>
    <PageTitle icon="exams" subtitle="Write, file, and find reusable multiple-choice questions by syllabus.">Question Bank</PageTitle>
    <div className="card question-bank-filters">
      <div className="row-actions">
        {canEdit && <button type="button" disabled={!activeSyllabus || !!editor || archiving !== null}
          onClick={() => openEditor({ path: catalog?.curricula.some(c => c.id === path.curriculum && !c.archived) ? path : emptyPath })}>Add question</button>}
        {canViewSyllabus && <Link to="/syllabus">Syllabus library</Link>}
      </div>
      <form className="question-bank-grid" aria-label="Search questions" onSubmit={e => {
        e.preventDefault(); setQuery(search.trim()); setOffset(0);
      }}>
        <label>Search questions<input type="search" maxLength={200} value={search} onChange={e => setSearch(e.target.value)}
          placeholder="Question, answer option or explanation" /></label>
        <div className="row-actions">
          <button type="submit">Search</button>
          {(search || query || path.curriculum || path.subject || difficulty || status !== "active") &&
            <button type="button" className="secondary" onClick={() => {
              setSearch(""); setQuery(""); setPath(emptyPath); setDifficulty(""); setStatus("active"); setOffset(0);
            }}>Clear filters</button>}
        </div>
      </form>
      {catalog && <TaxonomyPicker values={path} onChange={next => { setPath(next); setOffset(0); }} catalog={catalog} nodeData={nodeData} browse />}
      {!catalog && (catalogError ?
        <div className="row-actions" role="alert"><span className="error">{catalogError}</span><button type="button" className="secondary" onClick={() => {
          setCatalogError(""); setCatalogAttempt(current => current + 1);
        }}>Retry syllabus list</button></div> : <p className="muted" role="status">Loading syllabi…</p>)}
      {canEdit && catalog && !activeSyllabus && <p className="muted">Add or unarchive a syllabus with an active concept before filing a new question.</p>}
      <div className="question-bank-grid">
        <label>Difficulty<select value={difficulty} onChange={e => { setDifficulty(e.target.value); setOffset(0); }}>
          <option value="">All difficulties</option><option value="unspecified">Unspecified</option><option value="easy">Easy</option>
          <option value="medium">Medium</option><option value="hard">Hard</option>
        </select></label>
        <label>Question status<select value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}>
          <option value="active">Active</option><option value="archived">Archived</option><option value="all">All questions</option>
        </select></label>
      </div>
    </div>
    {editor && catalog && canEdit && <QuestionEditor key={editor.question?.id ?? "new"} editor={editor} catalog={catalog}
      onClose={() => setEditor(null)} onSaved={message => {
        if (!editor.question) setOffset(0);
        setEditor(null); setRevision(current => current + 1); setNotice(message);
      }} />}
    {notice && <p role="status">{notice}</p>}
    {actionError && <p className="error" role="alert">{actionError}</p>}
    {loading ? <p className="muted" role="status">Loading questions…</p> :
      listError ? <div className="row-actions" role="alert"><span className="error">{listError}</span>
        <button type="button" className="secondary" onClick={() => setRevision(current => current + 1)}>Retry list</button></div> :
      page && <>
        <p className="muted" aria-live="polite">{page.total ?
          `Showing ${offset + 1}–${offset + page.items.length} of ${page.total} questions` : "No questions match these filters."}</p>
        {page.items.map(question => <article key={question.id} className="card question-bank-result">
          <p className="muted">#{question.id} · {filingLabel(question.taxonomy)}</p>
          <p className="question-bank-prompt">{question.prompt}</p>
          <p className="muted">{question.difficulty ? `Difficulty: ${question.difficulty}` : "Difficulty unspecified"}
            {question.archived && " · Archived question"}{question.taxonomy.archived && " · Archived syllabus path"}</p>
          <details>
            <summary>View options and answer</summary>
            <ol type="A">{question.options.map((option, i) => <li key={i}>
              {option}{i === question.correct_option && <strong> — Correct answer</strong>}
            </li>)}</ol>
            {question.explanation && <p className="question-bank-prompt"><strong>Explanation: </strong>{question.explanation}</p>}
          </details>
          {canEdit && <div className="row-actions">
            <button type="button" className="secondary" disabled={!!editor || archiving !== null || !catalog}
              onClick={() => openEditor({ question, path: pathFor(question.taxonomy) })}>Edit</button>
            <button type="button" className="secondary" disabled={!!editor || archiving !== null}
              onClick={() => void toggleArchive(question)}>{archiving === question.id ? "Updating…" : question.archived ? "Restore" : "Archive"}</button>
          </div>}
        </article>)}
        {page.total > pageSize && <nav className="row-actions" aria-label="Question pages">
          <button type="button" className="secondary" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>Previous</button>
          <button type="button" className="secondary" disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>Next</button>
        </nav>}
      </>}
  </>;
}
