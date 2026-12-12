import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type Subject } from "../api";
import { useAuth } from "../auth";
import PageTitle from "../components/PageTitle";
import { curriculumLabel, type ConceptNode, type Curriculum } from "../syllabus";
import QuestionTagRequests, { taggingApi } from "./QuestionTagRequests";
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
type Catalog = { curricula: Curriculum[]; subjects: Part[] };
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
    <fieldset disabled={busy}>
      <legend>Tag question #{question.id}</legend>
      <p className="question-bank-prompt">{question.prompt}</p>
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
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<Page>();
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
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
    <PageTitle icon="exams" subtitle={teacher ? `Tag questions for ${catalog?.subjects[0]?.name ?? user?.teacher_subject_name ?? "your assigned subject"}.` :
      "Write, file, and find reusable multiple-choice questions by syllabus."}>Question Bank</PageTitle>
    {(teacher || user?.role === "admin") && <QuestionTagRequests key={user?.id} admin={!teacher} revision={requestRevision}
      onReviewed={() => {
        setRequestRevision(value => value + 1);
        setRevision(value => value + 1);
        nodeData.retry();
      }} />}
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
      {catalog && <TaxonomyPicker values={browsePath} onChange={next => { setPath(teacher ? { ...next, subject: 0 } : next); setOffset(0); }}
        catalog={catalog} nodeData={nodeData} browse fixedSubject={teacher} />}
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
    {teacher && editor?.question && catalog && <TeacherTagEditor key={editor.question.id} question={editor.question} catalog={catalog}
      onClose={() => setEditor(null)} onSaved={message => {
        setEditor(null); setRevision(value => value + 1); setRequestRevision(value => value + 1); setNotice(message);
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
          {teacher && !question.archived && <button type="button" className="secondary" disabled={!!editor || !catalog}
            onClick={() => openEditor({ question, path: pathFor(question.taxonomy) })}>Tag question</button>}
        </article>)}
        {page.total > pageSize && <nav className="row-actions" aria-label="Question pages">
          <button type="button" className="secondary" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>Previous</button>
          <button type="button" className="secondary" disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>Next</button>
        </nav>}
      </>}
  </>;
}
