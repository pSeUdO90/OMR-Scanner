import type { Layout } from "../api";
import { jee2026QuestionCount, jee2026Sections } from "../jeePaperPresets";
import {
  IIT_JEE_ADV_LABEL,
  isIitJeeLayout,
  markingKinds,
  markingRules,
  newMarkingSection,
  nextMarkingRange,
  type MarkingKind,
  type MarkingSection,
} from "../examMarking";

export default function ExamMarkingEditor({ sections, layout, locked, error, onChange }: {
  sections: MarkingSection[];
  layout?: Layout;
  locked: boolean;
  error: string | null;
  onChange: (sections: MarkingSection[]) => void;
}) {
  const total = layout?.total_questions;
  const compatible = layout && isIitJeeLayout(layout);
  const next = compatible ? nextMarkingRange(sections, layout.total_questions) : null;
  const preset = compatible && ([1, 2] as const).find((paper) => jee2026QuestionCount(paper) === total);
  const update = (index: number, patch: Partial<MarkingSection>) => {
    onChange(sections.map((row, i) => i === index ? { ...row, ...patch } : row));
  };
  return (
    <div className="form-section" role="group" aria-label={`${IIT_JEE_ADV_LABEL} marking sections`}>
      <div className="exam-maps-head">
        <h3>{IIT_JEE_ADV_LABEL} marking sections</h3>
        {!locked && <button type="button" className="ghost" disabled={!next} onClick={() => {
          if (!next) return;
          const row = newMarkingSection("single", next.start_q, next.end_q);
          const index = sections.findIndex((section) => section.start_q > row.start_q);
          onChange(index === -1
            ? [...sections, row]
            : [...sections.slice(0, index), row, ...sections.slice(index)]);
        }}>Add marking section</button>}
      </div>
      {!locked && preset && <div className="row">
        <button type="button" className="secondary" onClick={() => onChange(jee2026Sections(preset))}>Load 2026 Paper {preset}</button>
        <small className="muted">Replaces the marking ranges for this {total}-question layout. Subject assignments stay unchanged.</small>
      </div>}
      <p className="muted">
        Enter consecutive ranges with no overlaps or gaps{total ? ` from Q1 to Q${total}` : ""}. Blank answers always score 0.
        {!locked && " Empty marks fields use the defaults. To split a range, shorten it and add a section for the uncovered questions."}
      </p>
      {sections.map((row, i) => {
        const defaults = markingRules[row.kind];
        return (
          <div className="exam-maps" role="group" aria-label={`Marking section ${i + 1}`} key={i}>
            <div className="row">
              <label>Question type
                <select disabled={locked} value={row.kind} onChange={(e) =>
                  update(i, newMarkingSection(e.target.value as MarkingKind, row.start_q, row.end_q))
                }>
                  {markingKinds.map((kind) => <option key={kind} value={kind}>{markingRules[kind].label}</option>)}
                </select>
              </label>
              <label className="exam-field-sm">Start Q
                <input disabled={locked} type="number" min={1} max={total} required
                  value={Number.isNaN(row.start_q) ? "" : row.start_q}
                  onChange={(e) => update(i, { start_q: e.currentTarget.valueAsNumber })} />
              </label>
              <label className="exam-field-sm">End Q
                <input disabled={locked} type="number" min={1} max={total} required
                  value={Number.isNaN(row.end_q) ? "" : row.end_q}
                  onChange={(e) => update(i, { end_q: e.currentTarget.valueAsNumber })} />
              </label>
              <label className="exam-field-sm">Correct marks
                <input disabled={locked} readOnly={row.kind === "multiple"} type="number" step="any" min={0} max={100}
                  placeholder={String(defaults.correct_marks)}
                  value={row.correct_marks ?? (row.kind === "multiple" ? defaults.correct_marks : "")}
                  onChange={(e) => update(i, { correct_marks: e.currentTarget.value === "" ? null : e.currentTarget.valueAsNumber })} />
              </label>
              <label className="exam-field-sm">Wrong marks
                <input disabled={locked} type="number" step="any" min={-100} max={0}
                  placeholder={String(defaults.wrong_marks)}
                  value={row.wrong_marks ?? ""}
                  onChange={(e) => update(i, { wrong_marks: e.currentTarget.value === "" ? null : e.currentTarget.valueAsNumber })} />
              </label>
              {!locked && <button type="button" className="ghost" aria-label={`Remove marking section ${i + 1}`}
                onClick={() => onChange(sections.filter((_, index) => index !== i))}>Remove</button>}
            </div>
            {row.kind === "multiple" && <small className="muted">+4 for all correct options, +1/+2/+3 for a correct subset. Any incorrect option incurs the wrong-answer mark (default −1; use −2 for 2025-style scoring).</small>}
            {row.kind === "numeric" && <small className="muted">Enter numeric responses manually in Scan Review before evaluation, or confirm that they are blank. A–D bubbles cannot capture them. Default +4 correct and 0 wrong; enter +2 for questions worth two marks.</small>}
            {row.kind === "match" && <small className="muted">Choose one A–D option representing the matching combination.</small>}
          </div>
        );
      })}
      <div aria-live="polite">{error && <p className="error">{error}</p>}</div>
    </div>
  );
}
