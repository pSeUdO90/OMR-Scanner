export type ImportedQuestion = {
  prompt: string;
  options: string[];
  correct_options: number[];
  explanation: string;
  details?: { diagram_review: true };
};

export const importLetters = "ABCD";
const importLabels = /^[A-D1-4]$/i;
const importLabelIndex = (label: string) => /^[1-4]$/.test(label) ? Number(label) - 1 : importLetters.indexOf(label);
export const maxImportText = 1_000_000;
export const importTemplate = [
  "## Question 1", "Which numbers are prime?", "A. 2", "B. 3", "C. 4", "D. 9",
  "Answer: A, B", "Explanation: 2 and 3 have exactly two positive divisors.",
].join("\n");

export function parseQuestionMarkdown(markdown: string): ImportedQuestion[] {
  if (markdown.length > maxImportText) throw new Error("Use a Markdown document of at most 1 MB.");
  let text = markdown.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim();
  const fenced = text.match(/^\x60\x60\x60(?:markdown|md|mmd)?[ \t]*\n([\s\S]*)\n\x60\x60\x60[ \t]*$/i);
  if (fenced) text = fenced[1];

  const questions: ImportedQuestion[] = [];
  let prompt: string[] = [];
  let choices = new Map<string, string[]>();
  let answer: number[] = [];
  let seenKey = false;
  let seenSolution = false;
  let diagramReview = false;
  let explanation: string[] = [];
  let target = prompt;
  const fail = (message: string): never => { throw new Error("Question " + (questions.length + 1) + ": " + message); };

  function finish() {
    const stem = prompt.join("\n").trim();
    if (!stem && !choices.size && !answer.length) return;
    if (!stem) fail("Enter the question text.");
    const options = Array.from(importLetters, letter => choices.get(letter)?.join("\n").trim() ?? "");
    if (options.some(option => !option)) fail("Supply exactly four choices labelled A–D or 1–4.");
    if (questions.length >= 100) throw new Error("Import up to 100 questions at a time.");
    const solution = explanation.join("\n").trim();
    if (stem.length > 8000 || solution.length > 8000 || options.some(option => option.length > 2000)) {
      fail("The question, explanation or a choice exceeds its length limit.");
    }
    const hasDiagram = diagramReview || [stem, ...options, solution].some(value => /!\[|<img\b|\b(?:figure|diagram|graph)\s*(?:below|above|shown|\d)/i.test(value));
    questions.push({ prompt: stem, options, correct_options: answer, explanation: solution,
      ...(hasDiagram ? { details: { diagram_review: true } } : {}) });
    prompt = [];
    choices = new Map();
    answer = [];
    seenKey = false;
    seenSolution = false;
    diagramReview = false;
    explanation = [];
    target = prompt;
  }

  for (const rawLine of text.split("\n")) {
    const line = rawLine.trim();
    const heading = line.replace(/^#{1,6}\s+/, "").replace(/^\*\*(.*?)\*\*(.*)$/, "$1$2");
    const question = heading.match(/^(?:(?:Question\s+|Q\s*\.?\s*)(\d+)\s*(?:[.:)–-]\s*|\s+|$)|\d+[.)]\s+)(.*)$/i);
    const numberedOption = /^[1-4][.)]\s/.test(line) && prompt.some(part => part.trim()) && choices.size < 4 && !seenKey;
    if (question && !numberedOption && (!choices.size || /^#{1,6}\s+/.test(line) || seenKey || choices.size === 4)) {
      finish();
      if (question[2]) prompt.push(question[2]);
      continue;
    }
    if (/^(?:---+|\*\*\*+)$/.test(line) && choices.size === 4) { finish(); continue; }
    const marker = heading.replace(/^[-*+]\s+/, "").replace(/^\*\*(.*?)\*\*(.*)$/, "$1$2");
    if (/^Diagram:\s*REVIEW$/i.test(marker)) { diagramReview = true; continue; }
    const key = marker.match(/^(?:correct\s+)?answers?\s*:\s*(.*)$/i);
    if (key) {
      if (seenKey) fail("Supply a single answer key for this question.");
      seenKey = true;
      if (/^(?:review|unknown|not provided|n\/a)?$/i.test(key[1].trim())) continue;
      const labels = key[1].replace(/\*\*|\x60/g, "").trim().toUpperCase().split(/\s*(?:[,;/&+]|\bAND\b)\s*|\s+/);
      if (labels.some(label => !importLabels.test(label)) || new Set(labels.map(importLabelIndex)).size !== labels.length) {
        fail("Use distinct answer labels A–D or 1–4.");
      }
      answer = labels.map(importLabelIndex).sort((a, b) => a - b);
      continue;
    }
    const solution = marker.match(/^(?:explanation|solution)\s*:\s*(.*)$/i);
    if (solution && choices.size === 4) { seenSolution = true; target = explanation; target.push(solution[1]); continue; }
    const option = marker.match(/^(?:\(([A-D1-4])\)|([A-D1-4])[.):])\s+(.+)$/i);
    if (option && !seenKey && !seenSolution) {
      const label = (option[1] ?? option[2]).toUpperCase();
      const canonical = /^[1-4]$/.test(label) ? importLetters[Number(label) - 1] : label;
      if (!importLetters.includes(canonical) || choices.has(canonical)) fail("Supply exactly one choice for each label A–D or 1–4.");
      target = [option[3]];
      choices.set(canonical, target);
      continue;
    }
    if (line && seenKey && target !== explanation) fail("Start the next question with a numbered heading, or label its explanation.");
    target.push(rawLine);
  }
  finish();
  if (!questions.length) throw new Error("No questions found. Use the format shown below.");
  return questions;
}
