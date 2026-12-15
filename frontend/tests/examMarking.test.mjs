import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ExamForm, { examToForm } from "../src/components/ExamForm";
import {
  describeMarkingSection, markingKinds, markingPayload, newMarkingSection, nextMarkingRange, sectionMarks,
  validateIitJeeMarking,
} from "../src/examMarking";
import { applyTemplate, templateConfig } from "../src/examTemplates";
import { jee2026QuestionCount, jee2026Sections } from "../src/jeePaperPresets";

const layout = { id: 8, name: "Four choices", options: "ABCD", total_questions: 8 };
const alternate = { ...layout, id: 9, name: "Numeric bubbles", options: "1234" };
const sections = markingKinds.map((kind, i) => newMarkingSection(kind, i * 2 + 1, i * 2 + 2));
const exam = {
  name: "New exam", exam_date: "2026-12-14", exam_type: "JEE Mock", duration_minutes: 180, layout_id: layout.id,
  correct_marks: 4, wrong_marks: -1, unattempted_marks: 1, test_id: "0018",
};

test("official 2026 paper presets repeat the correct per-subject sections and each total 180 marks", () => {
  for (const [paper, expected] of [[1, 48], [2, 54]]) {
    const preset = jee2026Sections(paper);
    assert.equal(jee2026QuestionCount(paper), expected);
    assert.equal(validateIitJeeMarking({ ...layout, total_questions: expected }, preset), null);
    assert.equal(preset.reduce((sum, section) => sum + (section.end_q - section.start_q + 1) * section.correct_marks, 0), 180);
  }
  assert.deepEqual(jee2026Sections(1).slice(0, 4).map(row => [row.kind, row.end_q]), [
    ["single", 4], ["multiple", 8], ["numeric", 12], ["match", 16],
  ]);
  assert.deepEqual(jee2026Sections(2).slice(0, 4).map(row => [row.kind, row.end_q, row.correct_marks]), [
    ["single", 4, 3], ["multiple", 9, 4], ["numeric", 14, 4], ["numeric", 18, 2],
  ]);
});

test("IIT-JEE ADV starts with 2026 scoring defaults, with customizable numeric credit and multiple penalty", () => {
  assert.deepEqual(sections.map(row => [row.kind, row.correct_marks, row.wrong_marks]), [
    ["single", 3, -1], ["multiple", 4, -1], ["numeric", 4, 0], ["match", 4, -1],
  ]);
  const overrides = [
    sections[0], { ...sections[1], wrong_marks: -2 }, { ...sections[2], correct_marks: 2 }, sections[3],
  ];
  assert.equal(validateIitJeeMarking(layout, overrides), null);
  assert.match(describeMarkingSection(overrides[1]), /-2 wrong.*correct subset/);
  assert.deepEqual(sectionMarks({ ...sections[2], correct_marks: null, wrong_marks: null }), { correct_marks: 4, wrong_marks: 0 });
  assert.match(validateIitJeeMarking(layout, [
    sections[0], { ...sections[1], correct_marks: 3 }, ...sections.slice(2),
  ]), /must award \+4/);
});

test("IIT-JEE ADV validates layout and exactly-once coverage and fills the next uncovered range", () => {
  assert.equal(validateIitJeeMarking({ ...layout, options: "dabc" }, [...sections].reverse()), null);
  assert.match(validateIitJeeMarking(alternate, sections), /requires an OMR layout/);
  assert.match(validateIitJeeMarking(layout, []), /at least one/);
  assert.match(validateIitJeeMarking(layout, sections.slice(1)), /gap starting at Q1/);
  assert.match(validateIitJeeMarking(layout, sections.slice(0, -1)), /Q7 is unassigned/);
  assert.match(validateIitJeeMarking(layout, [...sections, newMarkingSection("single", 3, 4)]), /overlap at Q3/);
  assert.match(validateIitJeeMarking(layout, [newMarkingSection("single", 1, 9)]), /valid start and end/);
  assert.match(validateIitJeeMarking(layout, [{ ...sections[0], start_q: NaN }, ...sections.slice(1)]), /valid start and end/);
  assert.deepEqual(nextMarkingRange([sections[0], ...sections.slice(2)], 8), { start_q: 3, end_q: 4 });
  assert.equal(nextMarkingRange(sections, 8), null);
});

test("templates retain section overrides and legacy templates clear IIT-JEE settings without copying exam identity", () => {
  const draft = examToForm(exam);
  assert.equal(draft.marking_scheme, "standard");
  assert.deepEqual(draft.marking_sections, []);
  const advanced = examToForm({
    ...exam, marking_scheme: "iit_jee_adv",
    marking_sections: [sections[3], sections[2], { ...sections[1], wrong_marks: -2 }, sections[0]],
  });
  const config = templateConfig(advanced, []);
  assert.equal(config.marking_scheme, "iit_jee_adv");
  assert.deepEqual(config.marking_sections.map(row => row.start_q), [1, 3, 5, 7]);
  assert.equal(config.marking_sections[1].wrong_marks, -2);
  assert.equal(config.unattempted_marks, 0);
  const reapplied = applyTemplate(draft, { name: "Mock", config });
  assert.equal(reapplied.name, draft.name);
  assert.equal(reapplied.exam_date, draft.exam_date);
  assert.equal(reapplied.test_id, draft.test_id);
  assert.deepEqual(reapplied.marking_sections, config.marking_sections);
  assert.notEqual(reapplied.marking_sections[0], config.marking_sections[0]);
  assert.deepEqual(markingPayload({ ...advanced, marking_scheme: "standard" }), {
    marking_scheme: "standard", marking_sections: [], unattempted_marks: 1,
  });
  const legacy = applyTemplate(reapplied, { name: "Older template", config: templateConfig(draft, []) });
  assert.equal(legacy.marking_scheme, "standard");
  assert.deepEqual(legacy.marking_sections, []);
});

test("the exam form exposes section types, manual entry guidance and the coverage requirement", () => {
  const noop = () => {};
  const render = (form, props = {}) => renderToStaticMarkup(createElement(ExamForm, {
    form, setForm: noop, maps: [], setMaps: noop, layouts: [layout, alternate], subjects: [],
    onSubmit: noop, submitLabel: "Save exam", ...props,
  }));
  const standard = {...examToForm(exam),syllabus_id:1};
  assert.match(render(standard), /<option value="iit_jee_adv">IIT-JEE ADV/);
  const missing=render({...standard,syllabus_id:null});
  assert.match(missing, /Syllabus[^]*?<select required=""/);
  assert.match(missing, /<button type="submit" disabled="">Save exam/);
  assert.match(render(standard), /Left \/ Unattempted/);
  const advanced = { ...standard, marking_scheme: "iit_jee_adv", marking_sections: sections };
  const html = render(advanced);
  assert.match(html, /Enter numeric responses manually/);
  assert.match(html, /Blank answers always score 0/);
  assert.match(html, /readOnly=""[^>]+value="4"/);
  assert.match(html, /<button[^>]+disabled=""[^>]+>Numeric bubbles \(8 Q; not ABCD\)/);
  assert.match(html, /<button type="submit">Save exam/);
  assert.doesNotMatch(html, /Left \/ Unattempted/);
  const incomplete = render({ ...advanced, marking_sections: sections.slice(0, -1) });
  assert.match(incomplete, /Q7 is unassigned/);
  assert.match(incomplete, /<button type="submit" disabled="">Save exam/);
  assert.doesNotMatch(render(advanced, { locked: true }), /Remove marking section|Add marking section|Save exam/);
});


test("exam templates retain the selected syllabus and old templates require a fresh selection",()=>{
  const form={...examToForm(exam),syllabus_id:42};
  const config=templateConfig(form,[]);
  assert.equal(config.syllabus_id,42);
  assert.equal(applyTemplate(form,{name:'New',config}).syllabus_id,42);
  const {syllabus_id,...legacy}=config;
  assert.equal(applyTemplate(form,{name:'Legacy',config:legacy}).syllabus_id,null);
});
