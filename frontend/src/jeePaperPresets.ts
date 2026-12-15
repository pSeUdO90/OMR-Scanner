import { newMarkingSection, type MarkingKind, type MarkingSection } from "./examMarking";

// The section ordering repeats for each subject. Paper 1 has 16 questions
// per subject; Paper 2 has 18. The presets don't assign subject names.
const blocks2026 = {
  1: [
    { kind: "single", count: 4 },
    { kind: "multiple", count: 4 },
    { kind: "numeric", count: 4 },
    { kind: "match", count: 4 },
  ],
  2: [
    { kind: "single", count: 4 },
    { kind: "multiple", count: 5 },
    { kind: "numeric", count: 5 },
    { kind: "numeric", count: 4, fullMarks: 2 },
  ],
} satisfies Record<1 | 2, { kind: MarkingKind; count: number; fullMarks?: number }[]>;

export function jee2026Sections(paper: 1 | 2): MarkingSection[] {
  let start = 1;
  return Array.from({ length: 3 }, () => blocks2026[paper]).flat().map((block) => {
    const section = newMarkingSection(block.kind, start, start + block.count - 1);
    if ("fullMarks" in block) section.correct_marks = block.fullMarks;
    start += block.count;
    return section;
  });
}

export const jee2026QuestionCount = (paper: 1 | 2) =>
  3 * blocks2026[paper].reduce((total, block) => total + block.count, 0);
