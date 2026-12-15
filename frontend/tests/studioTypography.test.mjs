import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import OmrCanvas from "../src/omrStudio/OmrCanvas";
import { mappingFromGeometry } from "../src/omrStudio/exportMapping";
import { cellCenter, cloneGeometry, columnWidth } from "../src/omrStudio/geometry";
import { buildStudioExportJson, parseStudioImportJson } from "../src/omrStudio/importStudioJson";
import { addDigitBlock, applyBlockType, applyMcqOptions, applyStudioOptionSet, buildDefaultBlocks, defaultConfig, spaceQuestionBlocks } from "../src/omrStudio/layoutEngine";
import { validateStudioLayout } from "../src/omrStudio/layoutValidation";
import { hydrateStudioState } from "../src/omrStudio/studioDefaults";

test("the sheet option selector updates existing MCQs without moving a four-column bubble grid", () => {
  const config = defaultConfig();
  const geometry = cloneGeometry();
  const before = buildDefaultBlocks(config, geometry);
  const firstMcq = before.find((block) => block.blockType === "GRID_MCQ");
  firstMcq.label = "My questions";
  firstMcq.labelFont = "mono";
  const after = applyStudioOptionSet(before, "1234");

  assert.deepEqual(after, before.map((block) => block.blockType === "GRID_MCQ" ? { ...block, options: "1234" } : block));
  assert.deepEqual(validateStudioLayout(geometry, after, config.questionCount), []);
  assert.deepEqual(
    mappingFromGeometry(after, geometry).dataBlocks.map((block) => block.targets.map((target) => target.centerRelative)),
    mappingFromGeometry(before, geometry).dataBlocks.map((block) => block.targets.map((target) => target.centerRelative)),
  );
  assert.ok(buildDefaultBlocks({ ...config, optionSet: "1234" }, geometry)
    .filter((block) => block.blockType === "GRID_MCQ").every((block) => block.options === "1234"));
  assert.equal(applyBlockType(before[0], "GRID_MCQ", "1234").options, "1234");
  assert.equal(applyMcqOptions(firstMcq, "BDF").cols, 4);
  assert.equal(applyMcqOptions(firstMcq, "ABCDE").cols, 6);
  assert.equal(applyMcqOptions(firstMcq, "1243"), firstMcq);
});

test("full projects and saved layout hydration keep fractional typography and per-heading overrides", () => {
  const config = {
    ...defaultConfig(),
    optionSet: "1234",
    typography: { questionFont: "serif", questionSizeMm: 0.875, labelFont: "mono", labelSizeMm: 3.125 },
  };
  const geometry = cloneGeometry();
  const blocks = buildDefaultBlocks(config, geometry);
  blocks[0].labelFont = "sans";
  blocks[0].labelSizeMm = 8;
  const written = buildStudioExportJson(config, geometry, blocks, mappingFromGeometry(blocks, geometry));
  const reopened = parseStudioImportJson(JSON.parse(JSON.stringify(written)));
  assert.deepEqual(reopened, { config, geometry, blocks });
  assert.deepEqual(hydrateStudioState(config, geometry, blocks), reopened);
  assert.equal(hydrateStudioState().config.typography, undefined);
  assert.equal(hydrateStudioState({ typography: { labelSizeMm: 0.799, questionSizeMm: 8.001 } }).config.typography, undefined);
});

test("mapping-only imports preserve evidenced labels, never guessing numbers from width", () => {
  const geometry = cloneGeometry();
  const block = buildDefaultBlocks({ ...defaultConfig(), optionSet: "1234" }, geometry)
    .find((candidate) => candidate.blockType === "GRID_MCQ");
  block.label = "My questions";
  block.labelFont = "serif";
  block.labelSizeMm = 1.275;
  const mapping = mappingFromGeometry([block], geometry);
  const meta = mapping.dataBlocks[0];
  assert.equal(meta.options, "1234");
  assert.deepEqual(meta.targets.slice(0, 4).map((target) => target.value), ["1", "2", "3", "4"]);

  const reopen = (dataBlock, documentMetadata = mapping.documentMetadata) =>
    parseStudioImportJson({ documentMetadata, dataBlocks: [dataBlock] });
  const declared = reopen({ ...meta, targets: [] });
  assert.equal(declared.config.optionSet, "1234");
  assert.equal(declared.blocks[0].label, block.label);
  assert.equal(declared.blocks[0].labelFont, block.labelFont);
  assert.equal(declared.blocks[0].labelSizeMm, block.labelSizeMm);
  assert.equal(reopen({ ...meta, options: undefined, targets: meta.targets.toReversed() }).blocks[0].options, "1234");
  assert.equal(reopen({ ...meta, options: undefined, targets: [] }, { ...mapping.documentMetadata, optionSet: "1234" })
    .blocks[0].options, "1234");
  assert.equal(reopen({ ...meta, options: undefined, targets: [] }).blocks[0].options, "ABCD");
  const ambiguous = meta.targets.map((target, i) => i === 4 ? { ...target, value: "2" } : target);
  assert.equal(reopen({ ...meta, options: undefined, targets: ambiguous }).blocks[0].options, "ABCD");
  const legacy = mappingFromGeometry([applyMcqOptions(block, "BDAF")], geometry).dataBlocks[0];
  const reopenedLegacy = reopen({ ...legacy, options: undefined });
  assert.equal(reopenedLegacy.blocks[0].options, "BDAF");
  assert.equal(reopenedLegacy.config.optionSet, "BDAF");
  assert.equal(buildDefaultBlocks(reopenedLegacy.config, geometry).find((candidate) => candidate.blockType === "GRID_MCQ").options, "BDAF");
});

test("the printable SVG styles questions, headings, and every other kind of label independently", () => {
  const geometry = cloneGeometry();
  const config = defaultConfig();
  const [roll, subject, series, question] = buildDefaultBlocks(config, geometry);
  const blocks = [
    { ...roll, cols: 1, rows: 1, labelFont: "sans", labelSizeMm: 3.125 },
    { ...subject, cols: 1, rows: 1, blockType: "GRID_DATE" },
    { ...series, cols: 1, rows: 1, blockType: "GRID_NAME" },
    { ...question, rows: 1, endQ: 1, options: "1234" },
  ];
  const sheet = (typography) => renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test Sheet", typography, geometry, blocks, showGrid: false, selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const text = (svg) => [...svg.matchAll(/<text ([^>]+)>([^<]*)<\/text>/g)].filter(([, attrs]) => !attrs.includes("data-option-watermark")).map(([, attrs, caption]) => ({
    caption,
    size: Number(attrs.match(/font-size="([^"]+)"/)?.[1]),
    font: attrs.match(/font-family="([^"]+)"/)?.[1],
  }));
  const legacy = text(sheet());
  assert.equal(legacy.find(({ caption }) => caption === "Test Sheet").size, 4.2);
  assert.equal(legacy.find(({ caption }) => caption === "01").size, 1.7);
  assert.equal(legacy.find(({ caption }) => caption === "Subject Code").size, 2.2);
  assert.equal(legacy.find(({ caption }) => caption === "D").size, 1.8);

  const styled = text(sheet({ questionFont: "serif", questionSizeMm: 2.875, labelFont: "mono", labelSizeMm: 4.4 }));
  assert.deepEqual(styled.map(({ caption }) => caption), legacy.map(({ caption }) => caption));
  assert.ok(styled.some(({ caption }) => caption === "4"));
  styled.forEach(({ caption, size, font }, i) => {
    if (caption === "01") {
      assert.equal(size, 2.875);
      assert.match(font, /^Times New Roman/);
    } else if (caption === "Roll Number") {
      assert.equal(size, 3.125);
      assert.match(font, /^Arial/);
    } else {
      assert.equal(size, legacy[i].size * 2);
      assert.match(font, /^Courier New/);
    }
  });
});

test("the sheet prints light, centered answer, digit, and name watermarks", () => {
  const geometry = cloneGeometry();
  for (const optionSet of ["ABCD", "1234"]) {
    const config = { ...defaultConfig(), optionSet };
    const [roll, subject, series, answer] = buildDefaultBlocks(config, geometry);
    const blocks = [
      { ...roll, rows: 2, cols: 1 },
      { ...subject, blockType: "GRID_DATE", rows: 2, cols: 1 },
      { ...series, blockType: "GRID_NAME", rows: 2, cols: 1 },
      { ...answer, rows: 1, endQ: 1 },
    ];
    const svg = renderToStaticMarkup(createElement(OmrCanvas, {
      title: "Test", geometry, blocks, showGrid: false, selectedId: null,
      onSelect: () => {}, onMove: () => {},
    }));
    const stamps = [...svg.matchAll(/<text ([^>]*data-option-watermark[^>]*)>([^<]*)<\/text>/g)];
    assert.equal(stamps.map(([, , label]) => label).join(""), `0101AB${optionSet}`);
    assert.ok(stamps.every(([, attrs]) => attrs.includes('fill="#b8b8b8"') && attrs.includes('text-anchor="middle"')));
  }
});

test("re-spacing moves only question columns, preserving question ranges and split columns", () => {
  const config = defaultConfig();
  const g = cloneGeometry({ ...cloneGeometry(), gridCols: 45, contentCol1: 41 });
  const blocks = buildDefaultBlocks(config, g);
  const questions = blocks.filter(b => b.blockType === "GRID_MCQ");
  const split = { ...questions[0], id: "split", row0: 41, cols: 4, rows: 1 };
  const all = [...blocks, split];
  const spaced = spaceQuestionBlocks(all, 3, 45);
  assert.equal(spaced[0], all[0]);
  assert.equal(spaced.at(-1).col0, questions[0].col0);
  const newQuestions = spaced.slice(-5, -1);
  assert.deepEqual(newQuestions.map(b => b.col0), [3, 11, 19, 27]);
  assert.deepEqual(newQuestions.map(({ col0, ...b }) => b), questions.map(({ col0, ...b }) => b));
  assert.equal(spaceQuestionBlocks(all, 8, 32), null);
});

test("font styles, question offsets and six-digit date separators appear in the printable SVG", () => {
  const geometry = cloneGeometry();
  const config = { ...defaultConfig(), optionSet: "1234", questionBlockGapCells: 2, typography: {
    questionFont: "switzerland", questionStyle: "bold-italic", questionNumberOffsetMm: 1.25,
    labelFont: "verdana", labelStyle: "italic",
  } };
  const [roll, subject, , answer] = buildDefaultBlocks({ ...defaultConfig(), optionSet: "1234" }, geometry);
  const date = { ...applyBlockType(subject, "GRID_DATE"), label: "Date", labelStyle: "bold" };
  assert.equal(date.cols, 6);
  const blocks = [roll, date, { ...answer, rows: 1, endQ: 1 }];
  const written = buildStudioExportJson(config, geometry, blocks, mappingFromGeometry(blocks, geometry));
  assert.deepEqual(parseStudioImportJson(JSON.parse(JSON.stringify(written))).config, config);
  const svg = renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test", geometry, typography: config.typography, blocks, showGrid: false, selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const text = [...svg.matchAll(/<text ([^>]+)>([^<]*)<\/text>/g)]
    .filter(([, attrs]) => !attrs.includes("data-option-watermark"));
  const questionAttrs = text.find(([, , caption]) => caption === "01")[1];
  assert.match(questionAttrs, /font-weight="700" font-style="italic"/);
  assert.match(questionAttrs, /Switzerland/);
  assert.equal(Number(questionAttrs.match(/\bx="([^"]+)"/)[1]), cellCenter(answer.col0, answer.row0, geometry).xMm - 1.25);
  const header = text.filter(([, , caption]) => /^[DMY/]$/.test(caption))
    .map(([, attrs, caption]) => ({ x: Number(attrs.match(/\bx="([^"]+)"/)[1]), caption }))
    .sort((a, b) => a.x - b.x);
  assert.equal(header.map(({ caption }) => caption).join(""), "DD/MM/YY");
  assert.deepEqual(header.map(({ x }) => x), Array.from({ length: 8 }, (_, i) =>
    cellCenter(date.col0 + i, date.row0, geometry).xMm));
  assert.match(text.find(([, , caption]) => caption === "Date")[1], /font-weight="700" font-style="normal"/);
});

test("grouped date blocks reserve two gaps without adding scan columns", () => {
  const geometry = cloneGeometry();
  const [date] = addDigitBlock([], "Date", geometry, "GRID_DATE");
  const mapping = mappingFromGeometry([date], geometry);
  const [mapped] = mapping.dataBlocks;
  assert.equal(mapped.dimensions.cols, 6);
  assert.equal(mapped.targets.length, 60);
  assert.ok(Math.abs(mapped.boundsRelative.widthPct / 100 * geometry.pageWidthMm - 8 * columnWidth(geometry)) < 1e-8);
  const expectedOffsets = [0, 1, 3, 4, 6, 7];
  const svg = renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test", geometry, blocks: [date], showGrid: false, selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const circleXs = [...svg.matchAll(/data-target-id="\d+">(?:<text [^>]+>[^<]+<\/text>)?<circle cx="([^"]+)"/g)]
    .map(([, x]) => Number(x));
  assert.equal(circleXs.length, 60);
  for (const [i, offset] of expectedOffsets.entries()) {
    const target = mapped.targets[10 * i];
    assert.equal(target.gridPosition.col, i + 1);
    const x = cellCenter(date.col0 + offset, date.row0, geometry).xMm;
    assert.equal(circleXs[10 * i], x);
    assert.ok(Math.abs(target.centerRelative.xPct / 100 * geometry.pageWidthMm - x) < 1e-8);
  }
  const [imported] = parseStudioImportJson(mapping).blocks;
  assert.deepEqual(mappingFromGeometry([imported], geometry), mapping);
  const { dateGrouped, ...legacy } = date;
  const restored = parseStudioImportJson(mappingFromGeometry([legacy], geometry)).blocks[0];
  assert.equal(restored.dateGrouped, undefined);
  const edge = { ...date, col0: geometry.gridCols - 7 };
  assert.ok(validateStudioLayout(geometry, [edge]).some(({ code }) => code === "block_geometry"));
  const narrow = { ...geometry, contentCol1: geometry.contentCol0 + 6 };
  assert.deepEqual(addDigitBlock([], "Date", narrow, "GRID_DATE"), []);
  const adjacent = { ...date, blockType: "GRID_DIGIT", dateGrouped: undefined, blockId: "adjacent",
    dbColumnBinding: "another", col0: date.col0 + 7, cols: 1 };
  assert.ok(validateStudioLayout(geometry, [date, adjacent]).some(({ code }) => code === "block_overlap"));
});

test("question number padding survives Studio JSON and changes only the printed labels", () => {
  const geometry = cloneGeometry();
  const defaultSettings = defaultConfig();
  const [first, last] = buildDefaultBlocks(defaultSettings, geometry).filter(b => b.blockType === "GRID_MCQ");
  const blocks = [{ ...first, endQ: 10, rows: 10 }, { ...last, startQ: 99, endQ: 101, rows: 3 }];
  const mapping = mappingFromGeometry(blocks, geometry);
  const svg = (typography) => renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test", geometry, blocks, typography, showGrid: false, selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const two = svg({ questionNumberDigits: 2 });
  const three = svg({ questionNumberDigits: 3 });
  assert.equal(svg(), two);
  assert.match(two, />01<\/text>/);
  assert.match(three, />001<\/text>/);
  assert.match(three, />010<\/text>/);
  assert.match(two, />101<\/text>/);
  assert.match(three, />101<\/text>/);
  assert.equal(three.replace(/>0(\d{2})<\/text>/g, ">$1</text>"), two);
  const config = { ...defaultSettings, typography: { questionNumberDigits: 3 } };
  const imported = parseStudioImportJson(buildStudioExportJson(config, geometry, blocks, mapping));
  assert.equal(imported.config.typography.questionNumberDigits, 3);
  assert.deepEqual(mappingFromGeometry(imported.blocks, geometry), mapping);
});
