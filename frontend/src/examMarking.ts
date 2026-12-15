import type { Exam, Layout } from "./api";

export type MarkingScheme = NonNullable<Exam["marking_scheme"]>;
export type MarkingSection = NonNullable<Exam["marking_sections"]>[number];
export type MarkingKind = MarkingSection["kind"];

export const IIT_JEE_ADV_LABEL = "IIT-JEE ADV";

export const markingRules = {
  single: { label: "Single correct", correct_marks: 3, wrong_marks: -1 },
  multiple: { label: "Multiple correct", correct_marks: 4, wrong_marks: -1 },
  numeric: { label: "Numeric / manual", correct_marks: 4, wrong_marks: 0 },
  match: { label: "Match (single combination)", correct_marks: 4, wrong_marks: -1 },
} satisfies Record<MarkingKind, { label: string; correct_marks: number; wrong_marks: number }>;

export const markingKinds = Object.keys(markingRules) as MarkingKind[];

export function newMarkingSection(kind: MarkingKind, start_q: number, end_q: number): MarkingSection {
  const { correct_marks, wrong_marks } = markingRules[kind];
  return { kind, start_q, end_q, correct_marks, wrong_marks };
}

type Settings = Pick<Exam, "marking_scheme" | "marking_sections">;

export function readMarkingSettings(source: Settings = {}): Required<Settings> {
  const scheme = source.marking_scheme ?? "standard";
  return {
    marking_scheme: scheme,
    marking_sections: scheme === "iit_jee_adv" ? (source.marking_sections ?? []).map((row) => ({ ...row })) : [],
  };
}

function sortedSections(sections: readonly MarkingSection[]) {
  return [...sections].sort((a, b) => a.start_q - b.start_q);
}

export function markingPayload(source: Settings & { unattempted_marks: number }) {
  const settings = readMarkingSettings(source);
  return {
    ...settings,
    marking_sections: sortedSections(settings.marking_sections),
    unattempted_marks: settings.marking_scheme === "iit_jee_adv" ? 0 : source.unattempted_marks,
  };
}

export function isIitJeeLayout(layout: Pick<Layout, "options">): boolean {
  return layout.options.length === 4 && [...layout.options.toUpperCase()].sort().join("") === "ABCD";
}

export function nextMarkingRange(sections: readonly MarkingSection[], total: number) {
  if (total < 1) return null;
  let start_q = 1;
  for (const section of sortedSections(sections)) {
    if (!Number.isInteger(section.start_q) || !Number.isInteger(section.end_q) || section.end_q < section.start_q) continue;
    if (section.start_q > start_q) return { start_q, end_q: Math.min(total, section.start_q - 1) };
    start_q = Math.max(start_q, section.end_q + 1);
    if (start_q > total) return null;
  }
  return start_q <= total ? { start_q, end_q: total } : null;
}

export function validateIitJeeMarking(
  layout: Pick<Layout, "options" | "total_questions"> | undefined,
  sections: readonly MarkingSection[],
): string | null {
  if (!layout) return "Choose an OMR layout with A, B, C and D options.";
  if (!isIitJeeLayout(layout)) return "IIT-JEE ADV requires an OMR layout with A, B, C and D options.";
  const total = layout.total_questions;
  if (!sections.length) return "Add at least one marking section.";
  if (sections.some(({ start_q, end_q }) =>
    !Number.isInteger(start_q) || !Number.isInteger(end_q) || start_q < 1 || start_q > end_q || end_q > total
  )) return `Each marking section needs a valid start and end within Q1–Q${total}.`;

  let next = 1;
  for (const section of sortedSections(sections)) {
    const { start_q, end_q } = section;
    if (start_q < next) return `Marking sections overlap at Q${start_q}.`;
    if (start_q > next) return `Marking sections leave a gap starting at Q${next}.`;
    const { correct_marks, wrong_marks } = sectionMarks(section);
    if (!(correct_marks > 0 && correct_marks <= 100 && wrong_marks >= -100 && wrong_marks <= 0)) {
      return `Q${start_q}–Q${end_q}: enter correct marks above 0 and at most 100, and wrong marks from −100 to 0.`;
    }
    if (section.kind === "multiple" && correct_marks !== 4) return "Multiple-correct questions must award +4 for a fully correct answer.";
    next = end_q + 1;
  }
  return next <= total ? `Marking sections must cover through Q${total}; Q${next} is unassigned.` : null;
}

export function sectionMarks(section: MarkingSection) {
  const defaults = markingRules[section.kind];
  return {
    correct_marks: section.correct_marks ?? defaults.correct_marks,
    wrong_marks: section.wrong_marks ?? defaults.wrong_marks,
  };
}

export function describeMarkingSection(section: MarkingSection) {
  const { correct_marks, wrong_marks } = sectionMarks(section);
  const partial = section.kind === "multiple" ? "; +1/+2/+3 for a correct subset" : "";
  return `Q${section.start_q}–Q${section.end_q}: ${markingRules[section.kind].label} (+${correct_marks} correct, ${wrong_marks} wrong${partial})`;
}
