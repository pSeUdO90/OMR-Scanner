import { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Exam } from "../api";
import { classAssignmentLabel } from "../academics";
import { Icon, iconPaths } from "./Icons";
import StatusBadge from "./StatusBadge";

export default function ExamCard({
  exam,
  selected,
  onSelect,
  actions,
}: {
  exam: Exam;
  selected?: boolean;
  onSelect?: (selected: boolean) => void;
  actions?: ReactNode;
}) {
  const tone = ["coral", "mint", "blue", "yellow"][exam.id % 4];
  const tagging = exam.tagging_status ?? [];

  return (
    <article className={`record-card exam-record tone-${tone}${selected ? " is-selected" : ""}`}>
      <span className="record-icon">
        <Icon path={iconPaths.exams} size={23} />
      </span>
      {onSelect && (
        <label className="record-select">
          <input
            type="checkbox"
            aria-label={`Select ${exam.name}`}
            checked={selected}
            onChange={(event) => onSelect(event.target.checked)}
          />
        </label>
      )}
      <div className="record-card-heading">
        <h3>
          <Link to={`/exams/${exam.id}`}>{exam.name}</Link>
        </h3>
        <StatusBadge status={exam.status} />
      </div>
      <p className="record-kind">{exam.exam_type}</p>
      <div className="record-meta">
        <span>
          <Icon path={iconPaths.calendar} size={14} />
          {exam.exam_date}
        </span>
        <span>
          <Icon path={iconPaths.layouts} size={14} />
          {exam.layout_name}
        </span>
        <span>
          <Icon path={iconPaths.classes} size={14} />
          {classAssignmentLabel(exam)}
          {exam.section ? ` · ${exam.section}` : ""}
        </span>
      </div>

      {tagging.length > 0 && (
        <div className="record-tagging" aria-label="Question tagging">
          <div className="record-tagging-head">Question tagging</div>
          <ul>
            {tagging.map((row) => {
              const complete = row.status === "complete";
              return (
                <li key={`${row.teacher_id}-${row.subject}`}>
                  <span className="record-tagging-name">{row.teacher_name}</span>
                  <span className="record-tagging-subject">{row.subject || "—"}</span>
                  <span className="record-tagging-count">
                    {row.tagged}/{row.total}
                  </span>
                  <span className={complete ? "tagging-complete" : "tagging-incomplete"}>
                    {complete ? "Complete" : "Incomplete"}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="record-progress">
        <div>
          <span>Sheets evaluated</span>
          <strong>
            {exam.evaluated_count} / {exam.sheet_count}
          </strong>
        </div>
        <progress
          max={exam.sheet_count || 1}
          value={exam.evaluated_count}
          aria-label={`${exam.name} sheets evaluated`}
        />
      </div>
      <div className="record-card-footer">
        <span>
          TEST <strong>{exam.test_id || "—"}</strong>
        </span>
        <span>{exam.batch || "All batches"}</span>
      </div>
      {actions && <div className="record-card-actions">{actions}</div>}
    </article>
  );
}
