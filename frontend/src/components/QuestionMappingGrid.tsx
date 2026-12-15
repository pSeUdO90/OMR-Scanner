import {useState} from 'react';
import {withConcepts} from '../conceptSelection';
import type {ConceptNode, MappingEntry} from '../syllabus';
import ConceptPicker from './ConceptPicker';
import './questionMapping.css';

const pageSize = 25;

export function MappingMetadata({entry, onChange}: {entry: MappingEntry; onChange: (entry: MappingEntry) => void}) {
  return <div className="question-mapping-metadata">
    <label>Difficulty<select value={entry.difficulty} onChange={e => onChange({...entry, difficulty: e.target.value as MappingEntry['difficulty']})}>
      {['unspecified','easy','medium','hard'].map(v => <option key={v}>{v}</option>)}
    </select></label>
    <label>Question skill<select value={entry.skill} onChange={e => onChange({...entry, skill: e.target.value as MappingEntry['skill']})}>
      {['unspecified','recall','application','analytical'].map(v => <option key={v}>{v}</option>)}
    </select></label>
    <label>Mapping note<textarea rows={2} maxLength={1000} value={entry.note} onChange={e => onChange({...entry, note: e.target.value})}/></label>
  </div>;
}

export type MappingDraft = {entry: MappingEntry; incomplete: boolean};

type Props = {
  questions: number[];
  nodes: ConceptNode[];
  nodeById: Map<number, ConceptNode>;
  entryFor: (question: number) => MappingEntry;
  subjectFor: (question: number) => number;
  drafts: Map<number, MappingDraft>;
  disabled: boolean;
  limitReached: boolean;
  editable: boolean;
  selection?: Set<number>;
  onSelect: (question: number, checked: boolean) => void;
  onChange: (entry: MappingEntry, incomplete?: boolean) => void;
  onUndo: (question: number) => void;
};

function MappingRow({question, nodes, nodeById, entry, preferredSubjectId, draft, disabled, editable, selected, onSelect, onChange, onUndo}: {
  question: number;
  nodes: ConceptNode[];
  nodeById: Map<number, ConceptNode>;
  entry: MappingEntry;
  preferredSubjectId: number;
  draft?: MappingDraft;
  disabled: boolean;
  editable: boolean;
  selected?: boolean;
  onSelect: (question: number, checked: boolean) => void;
  onChange: Props['onChange'];
  onUndo: Props['onUndo'];
}) {
  const [expanded, setExpanded] = useState(false);
  const [editingLinks, setEditingLinks] = useState(false);
  const [pickerSession, setPickerSession] = useState(0);
  const linked = entry.concept_ids.length > 1 || editingLinks;
  const anchor = entry.primary_concept_id ?? entry.concept_ids[0];
  const fieldsetId = `question-options-${question}`;
  return <div className="question-mapping-item" role="group" aria-label={`Question ${question}`}>
    <div className="question-mapping-fields">
      <div className="question-mapping-number">
        {selected !== undefined && <input type="checkbox" aria-label={`Select question ${question} for batch tagging`}
          checked={selected} disabled={disabled} onChange={e => onSelect(question, e.target.checked)} />}
        <strong><span className="question-mapping-number-prefix">Q</span>{question}</strong>
      </div>
      <ConceptPicker key={pickerSession} nodes={nodes} value={anchor === undefined ? [] : [anchor]} preferredSubjectId={preferredSubjectId}
        disabled={disabled || !editable || linked} compact
        onChange={ids => onChange(withConcepts(entry, ids), ids.length === 0)} />
      <button type="button" className="secondary question-mapping-more" aria-label={`More options for question ${question}`}
        aria-expanded={expanded} aria-controls={fieldsetId} onClick={() => setExpanded(!expanded)}>More</button>
    </div>
    {(draft || linked) && <div className="question-mapping-row-status">
      {linked && <span className="concept-badge">Multi-concept</span>}
      {draft && <span className="muted">{draft.incomplete ? 'Choose a chapter to finish this tag.' : 'Unsaved'}</span>}
      {draft && <button type="button" className="secondary" disabled={disabled} onClick={() => {
        setEditingLinks(false); setPickerSession(value=>value+1); onUndo(question);
      }}>Undo</button>}
    </div>}
    <fieldset id={fieldsetId} className="question-mapping-extra" hidden={!expanded} disabled={disabled || !editable}>
      <legend>Question {question} options</legend>
      <label className="inline-check"><input type="checkbox" checked={linked} onChange={e => {
        setEditingLinks(e.target.checked);
        if (!e.target.checked && entry.concept_ids.length > 1) onChange(withConcepts(entry, anchor === undefined ? [] : [anchor]));
      }}/>Enable multi-concept tagging</label>
      {linked && <>
        <p className="muted">Add every concept this question tests. Shared evidence stays separate from single-concept revision lists.</p>
        <ConceptPicker nodes={nodes} value={entry.concept_ids} onChange={ids => onChange(withConcepts(entry, ids))}
          preferredSubjectId={preferredSubjectId} multiple disabled={disabled || !editable}/>
        <label>Primary concept (optional)<select value={entry.primary_concept_id ?? 0}
          onChange={e => onChange({...entry, primary_concept_id: Number(e.target.value) || null})}>
          <option value={0}>No single primary concept</option>
          {entry.concept_ids.map(id => <option key={id} value={id}>{nodeById.get(id)?.path ?? `Concept #${id}`}</option>)}
        </select></label>
      </>}
      <MappingMetadata entry={entry} onChange={next => onChange(next, draft?.incomplete)}/>
      {editable && entry.concept_ids.length > 0 && <button type="button" className="secondary" onClick={() => {
        setEditingLinks(false);
        onChange(withConcepts(entry, []));
      }}>Clear tags for Q{question}</button>}
    </fieldset>
  </div>;
}

export default function QuestionMappingGrid(props: Props) {
  const {questions, entryFor, subjectFor, drafts, selection, disabled, limitReached, ...rowProps} = props;
  const [offset, setOffset] = useState(0);
  const position = Math.min(offset, Math.floor(Math.max(0, questions.length - 1) / pageSize) * pageSize);
  return <>
    <div className="question-mapping-fields question-mapping-head" aria-hidden="true">
      <span>Q. No.</span><div className="concept-dropdowns"><span>Subject</span><span>Chapter</span><span>Topic</span><span>Subtopic</span></div><span>Options</span>
    </div>
    {!questions.length && <p className="muted">No questions match these filters.</p>}
    {questions.slice(position, position + pageSize).map(question => <MappingRow key={question} {...rowProps} question={question}
      disabled={disabled || (limitReached && !drafts.has(question))}
      entry={entryFor(question)} draft={drafts.get(question)} preferredSubjectId={subjectFor(question)} selected={selection?.has(question)}/>)}
    {questions.length > pageSize && <nav className="row-actions question-mapping-pagination" aria-label="Question pages">
      <button type="button" className="secondary" disabled={position === 0} onClick={() => setOffset(position - pageSize)}>Previous</button>
      <span className="muted">Showing {position + 1}–{Math.min(position + pageSize, questions.length)} of {questions.length}</span>
      <button type="button" className="secondary" disabled={position + pageSize >= questions.length}
        onClick={() => setOffset(position + pageSize)}>Next</button>
    </nav>}
  </>;
}
