import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import OmrCanvas from "../src/omrStudio/OmrCanvas";
import { mappingFromGeometry } from "../src/omrStudio/exportMapping";
import { BUBBLE_STROKE_PT, cellOrigin, cloneGeometry, columnWidth, rowHeight } from "../src/omrStudio/geometry";
import { buildStudioExportJson, parseStudioImportJson } from "../src/omrStudio/importStudioJson";
import { addDigitBlock, buildDefaultBlocks, defaultConfig } from "../src/omrStudio/layoutEngine";
import { validateStudioLayout } from "../src/omrStudio/layoutValidation";
import { DEFAULT_SHEET_DECORATIONS, DIGIT_BOX_STROKE_MM, FRAME_SIDE_PADDING_MM, RESPONSE_BUBBLE_CLEARANCE_MM, RESPONSE_DIVIDER_MM, RESPONSE_FRAME_STROKE_MM, blockDecorationLayout, questionShadeRuns, studioFramePadding, studioShadingFill } from "../src/omrStudio/sheetDecorations";
import { initialStudioState } from "../src/omrStudio/studioDefaults";

const geometry = cloneGeometry();
const config = defaultConfig();
const [roll, , , first] = buildDefaultBlocks(config, geometry);
const answer = { ...first, rows: 13, endQ: 13 };
const [date] = addDigitBlock([], "Date", geometry, "GRID_DATE").map(b => ({ ...b, col0: 14 }));
const name = { ...roll, id: "name", blockId: "name", blockType: "GRID_NAME", col0: 24, cols: 2, rows: 26 };
const blocks = [roll, date, name, answer];

const render = (decorations, sheetBlocks = blocks) => renderToStaticMarkup(createElement(OmrCanvas, {
  title: "Test", geometry, blocks: sheetBlocks, decorations, showGrid: false, selectedId: null,
  onSelect: () => {}, onMove: () => {},
}));

test("bands follow question numbers across blocks and leave questions 1–5 plain", () => {
  assert.deepEqual(questionShadeRuns(1, 21), [{ row: 5, count: 5 }, { row: 15, count: 5 }]);
  assert.deepEqual(questionShadeRuns(9, 8), [{ row: 0, count: 2 }, { row: 7, count: 1 }]);
  const [band] = render({ questionBands: true }).match(/<rect data-question-band=""[^>]+>/g);
  const { xMm, yMm } = cellOrigin(answer.col0 + 1, answer.row0 + 5, geometry);
  assert.match(band, new RegExp(`x="${xMm}" y="${yMm}"`));
  assert.ok(band.includes(`height="${5 * rowHeight(geometry)}"`));
});

test("number boxes sit above digit columns only; date gaps and scan targets stay unchanged", () => {
  const plain = render();
  const decorated = render({ ...DEFAULT_SHEET_DECORATIONS, questionNumberLabel: "Q No.", responseLabel: "Response" });
  assert.doesNotMatch(plain, /data-(digit-box|question-band|question-header)/);
  assert.equal((decorated.match(/data-digit-box=/g) || []).length, roll.cols + date.cols);
  assert.equal((decorated.match(/data-digit-band=/g) || []).length, roll.cols / 2 + date.cols / 2);
  const boxTags = [...decorated.matchAll(/<rect data-digit-box="" x="([^"]+)" y="([^"]+)"[^>]+>/g)];
  assert.deepEqual(boxTags.slice(-6).map(([, x]) => Number(x)), [0, 1, 3, 4, 6, 7].map(offset =>
    cellOrigin(date.col0 + offset, date.row0, geometry).xMm));
  assert.ok(Number(boxTags[0][2]) < cellOrigin(roll.col0, roll.row0, geometry).yMm);
  assert.match(decorated, /data-question-header=""[^>]+>Q No\.<\/text>/);
  assert.match(decorated, /data-question-header=""[^>]+>Response<\/text>/);
  const circles = svg => [...svg.matchAll(/<circle[^>]+>/g)].map(([circle]) => circle);
  assert.deepEqual(circles(decorated), circles(plain));
});

test("decorations save and reopen, while legacy snapshots stay plain", () => {
  const mapping = mappingFromGeometry(blocks, geometry);
  assert.equal(initialStudioState().config.decorations.digitBoxes, true);
  const saved = buildStudioExportJson({ ...config, decorations: {
    questionBands: true, digitBands: false, digitBoxes: true, responseLabel: "Answers",
    digitBoxWidthMm: 4.5, digitBoxHeightMm: 4.2,
  } }, geometry, blocks, mapping);
  assert.deepEqual(parseStudioImportJson(JSON.parse(JSON.stringify(saved))).config.decorations, saved.config.decorations);
  delete saved.config.decorations;
  assert.equal(parseStudioImportJson(saved).config.decorations, undefined);
  assert.deepEqual(validateStudioLayout(geometry, buildDefaultBlocks(config, geometry), config.questionCount, DEFAULT_SHEET_DECORATIONS), []);
  const stacked = { ...date, col0: roll.col0, row0: roll.row0 + roll.rows };
  assert.ok(validateStudioLayout(geometry, [roll, stacked], undefined, { digitBoxes: true })
    .some(problem => problem.code === "writing_boxes"));
});

test("custom writing-box sizes stay centered and do not move their digit bubbles", () => {
  const width = 4;
  const height = 5.2;
  const custom = { digitBoxes: true, digitBoxWidthMm: width, digitBoxHeightMm: height };
  const preview = render(custom);
  const firstBox = preview.match(/<rect data-digit-box="" x="([^"]+)" y="([^"]+)" width="([^"]+)" height="([^"]+)"/);
  assert.ok(firstBox);
  const origin = cellOrigin(roll.col0, roll.row0, geometry);
  assert.ok(Math.abs(Number(firstBox[1]) - (origin.xMm + (columnWidth(geometry) - width) / 2)) < 1e-8);
  assert.ok(Math.abs(Number(firstBox[2]) - (origin.yMm - .25 - height)) < 1e-8);
  assert.equal(Number(firstBox[3]), width);
  assert.equal(Number(firstBox[4]), height);
  const circles = svg => svg.match(/<circle[^>]+>/g);
  assert.deepEqual(circles(preview), circles(render({ digitBoxes: true })));
  assert.deepEqual(validateStudioLayout(geometry, [roll], undefined, custom), []);
  assert.ok(validateStudioLayout(geometry, [roll], undefined, { ...custom, digitBoxWidthMm: columnWidth(geometry) + .1 })
    .some(problem => problem.code === "writing_box_size"));
  assert.ok(validateStudioLayout(geometry, [roll], undefined, { ...custom, digitBoxHeightMm: origin.yMm })
    .some(problem => problem.code === "writing_boxes"));
});

test("frames and label switches render independently without moving any bubbles", () => {
  const decorated = { ...DEFAULT_SHEET_DECORATIONS, shadingColor: "#0044aa" };
  const framed = blocks.map(block => ({ ...block, presentation: { frame: true, headingSpacingMm: 2 } }));
  const svg = render(decorated, framed);
  assert.equal((svg.match(/data-block-frame=/g) || []).length, 4);
  assert.equal((svg.match(/data-response-divider=/g) || []).length, 1);
  const design = blockDecorationLayout(framed[3], geometry, undefined, decorated);
  assert.ok(design.answerFrameTop < design.splitY && design.splitY < design.answerHeaderRule);
  assert.ok(design.answerFrameTop < design.answerDividerTop && design.answerDividerTop < design.splitY);
  assert.ok(svg.includes(`data-response-divider="" x="${design.dividerX - RESPONSE_DIVIDER_MM}" y="${design.answerDividerTop}"`));
  assert.match(svg, /data-answer-header-rule=""/);
  assert.match(svg, /data-question-header=""[^>]+>Q\.No\.<\/text>/);
  assert.match(svg, /data-question-header=""[^>]+>Response<\/text>/);
  assert.match(svg, /data-column-label=""[^>]+>A<\/text>/);
  assert.match(svg, /data-row-label=""[^>]+>01<\/text>/);
  assert.match(svg, /data-question-band=""[^>]+fill="#e4ebf6"/);
  assert.match(svg, /data-digit-band=""[^>]+fill="#e4ebf6"/);
  assert.equal(studioShadingFill("#f5eaf0"), "#f5eaf0");
  assert.doesNotMatch(render(undefined, [roll, date]), /data-row-label=""/);
  assert.equal((render(undefined, [roll, date]).match(/data-option-watermark=/g) || []).length, (roll.cols + date.cols) * 10);

  const hidden = { ...framed[3], presentation: {
    frame: true, showHeading: false, showColumnLabels: false,
    showResponseHeaders: false, showRowLabels: false, showWatermarks: false,
  } };
  const withoutText = render(decorated, [hidden]);
  assert.match(withoutText, /data-block-frame=""/);
  assert.doesNotMatch(withoutText, /data-(block-heading|column-label|row-label|question-header|option-watermark)=/);
  assert.deepEqual(withoutText.match(/<circle[^>]+>/g), render(decorated, [answer]).match(/<circle[^>]+>/g));
  const noGap = blockDecorationLayout({ ...hidden, presentation: { frame: true } }, geometry);
  const withGap = blockDecorationLayout(framed[3], geometry);
  assert.ok(Math.abs(withGap.headingY - (noGap.headingY - 2)) < 1e-8);
  assert.ok(Math.abs(withGap.splitY - (noGap.splitY - 2)) < 1e-8);
  assert.equal(withGap.captionY, noGap.captionY);
});

test("presentation survives JSON export/import and frame clearance is checked", () => {
  const styled = { ...roll, presentation: { frame: true, showHeading: false, showWatermarks: true, headingSpacingMm: 4 } };
  const settings = { shadingColor: "#eeddee" };
  const mapping = mappingFromGeometry([styled], geometry);
  assert.deepEqual(mapping.dataBlocks[0].targets, mappingFromGeometry([roll], geometry).dataBlocks[0].targets);
  assert.deepEqual(parseStudioImportJson(mapping).blocks[0].presentation, styled.presentation);
  const imported = parseStudioImportJson(buildStudioExportJson({ ...config, decorations: settings }, geometry, [styled], mapping));
  assert.deepEqual(imported.blocks[0].presentation, styled.presentation);
  assert.deepEqual(imported.config.decorations, settings);
  assert.deepEqual(validateStudioLayout(geometry, [styled]), []);
  const stacked = { ...styled, id: "lower", blockId: "lower", row0: roll.row0 + roll.rows,
    presentation: { frame: true, headingSpacingMm: 3 } };
  assert.ok(validateStudioLayout(geometry, [styled, stacked]).some(problem => problem.code === "block_frame"));
});

test("the frame encloses offset question numbers and the header area can be hidden as a unit", () => {
  const styled = { ...answer, presentation: { frame: true, showAnswerHeader: false } };
  const typography = { questionSizeMm: 4.4, questionNumberDigits: 3, questionNumberOffsetMm: 3.25 };
  const svg = renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test", geometry, blocks: [styled], typography, showGrid: false, selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const frame = svg.match(/data-block-frame="" x="([^"]+)"/);
  const row = svg.match(/data-row-label="" x="([^"]+)"[^>]+>001<\/text>/);
  assert.ok(frame && row);
  const left = cellOrigin(styled.col0, styled.row0, geometry).xMm + Number(frame[1]);
  assert.ok(left < Number(row[1]) - 4.4, "left border clears a wide three-digit label");
  assert.doesNotMatch(svg, /data-(column-label|question-header)=""/);
  assert.match(svg, /data-block-heading=""/);
  assert.match(svg, /data-option-watermark=""/);
  const mapping = mappingFromGeometry([styled], geometry);
  assert.deepEqual(mapping.dataBlocks[0].targets, mappingFromGeometry([answer], geometry).dataBlocks[0].targets);
  assert.equal(parseStudioImportJson(mapping).blocks[0].presentation.showAnswerHeader, false);
  const noNumbers = { ...styled, presentation: { ...styled.presentation, showRowLabels: false } };
  assert.equal(blockDecorationLayout(noNumbers, geometry, typography).left, 0);
});

test("the response divider spans every row even with the outer frame or headers off", () => {
  const decorations = { questionBands: true };
  for (const frame of [false, true]) {
    const styled = { ...answer, presentation: { frame, showHeading: false, showAnswerHeader: false } };
    const design = blockDecorationLayout(styled, geometry);
    const bottom = design.bottom + (studioFramePadding([styled], geometry).get(styled.id)?.bottom ?? 0);
    const divider = `data-response-divider="" x="${design.dividerX - RESPONSE_DIVIDER_MM}" y="0" width="${RESPONSE_DIVIDER_MM}" height="${bottom}"`;
    const svg = render(decorations, [styled]);
    assert.ok(svg.includes(divider));
    assert.ok(svg.indexOf("data-question-band") < svg.indexOf("data-response-divider"));
    assert.doesNotMatch(svg, /data-answer-header-(band|rule)=/);
    if (frame) assert.match(svg, /data-block-frame=""[^>]+ y="0"/);
    else assert.doesNotMatch(svg, /data-block-frame=/);
  }
  const typography = { questionSizeMm: 5, questionNumberDigits: 3, questionNumberOffsetMm: -2 };
  const design = blockDecorationLayout({ ...answer, presentation: { frame: true } }, geometry, typography, decorations);
  assert.ok(design.questionNumberShift > 0);
  assert.ok(design.left < 0);
});

test("a saved combined answer heading becomes one shaded row inside the frame", () => {
  for (const showAnswerHeader of [false, true]) {
    const styled = { ...answer, label: "Q. No. . Responses", presentation: { frame: true, showAnswerHeader, showColumnLabels: false } };
    const svg = render(undefined, [styled]);
    const design = blockDecorationLayout(styled, geometry);
    const pad = studioFramePadding([styled], geometry).get(styled.id);
    assert.ok(svg.includes(`data-block-frame="" x="${design.left - pad.left}" y="${design.answerFrameTop}"`));
    assert.match(svg, /data-answer-header-band=""/);
    assert.match(svg, /data-question-header=""[^>]+>Q\. No\.<\/text>/);
    assert.match(svg, /data-question-header=""[^>]+>Responses<\/text>/);
    assert.doesNotMatch(svg, /data-block-heading=|data-column-label=/);
    assert.ok(design.answerFrameTop < design.splitY && design.splitY < design.answerHeaderRule);
    assert.equal(design.answerDividerTop, design.answerFrameTop);
  }
});

test("all framed grids clear their final bubbles without shifting them or occupying neighbors' space", () => {
  const examples = [roll, date, name, answer].map(block => ({ ...block, presentation: { frame: true } }));
  for (const block of examples) {
    const design = blockDecorationLayout(block, geometry);
    const pad = studioFramePadding([block], geometry).get(block.id);
    assert.equal(pad.left, FRAME_SIDE_PADDING_MM);
    if (block.blockType === "GRID_MCQ") {
      const inkRadius = geometry.bubbleDiameterMm / 2 + BUBBLE_STROKE_PT * 25.4 / 72 / 2;
      const startClearance = 1.5 * columnWidth(geometry) - inkRadius - design.dividerX;
      const endClearance = columnWidth(geometry) / 2 - inkRadius + pad.right - RESPONSE_FRAME_STROKE_MM / 2;
      assert.ok(Math.abs(startClearance - RESPONSE_BUBBLE_CLEARANCE_MM) < 1e-8);
      assert.ok(Math.abs(endClearance - RESPONSE_BUBBLE_CLEARANCE_MM) < 1e-8);
    } else assert.equal(pad.right, FRAME_SIDE_PADDING_MM);
    const svg = render({ digitBands: true }, [block]);
    assert.ok(svg.includes(`data-block-frame="" x="${design.left - pad.left}"`));
    assert.ok(svg.includes(`width="${design.right + pad.right - (design.left - pad.left)}"`));
    const frame = svg.match(/data-block-frame=""[^>]+ y="([^"]+)"[^>]+height="([^"]+)"/);
    const stroke = block.blockType === "GRID_MCQ" ? RESPONSE_FRAME_STROKE_MM : DIGIT_BOX_STROKE_MM;
    const bottom = Number(frame[1]) + Number(frame[2]) - stroke / 2;
    const lastBubbleEdge = design.bottom - rowHeight(geometry) / 2 + geometry.bubbleDiameterMm / 2 + BUBBLE_STROKE_PT * 25.4 / 72 / 2;
    assert.ok(Math.abs(bottom - lastBubbleEdge - 1.5) < 1e-8, block.blockType);
    if (block === examples[0] || block === examples[1]) {
      const band = svg.match(/data-digit-band=""[^>]+height="([^"]+)"/);
      assert.equal(Number(band[1]), design.bottom + pad.bottom - stroke / 2);
    }
    const bubbles = markup => markup.match(/<circle[^>]+>/g);
    assert.deepEqual(bubbles(svg), bubbles(render(undefined, [{ ...block, presentation: undefined }])));
  }
  const first = examples[0];
  const second = { ...first, id: "next", blockId: "next", col0: first.col0 + first.cols, offsetXMm: 1 };
  const adjacent = studioFramePadding([first, second], geometry);
  assert.ok(Math.abs(adjacent.get(first.id).right - 0.325) < 1e-8);
  assert.ok(Math.abs(adjacent.get(second.id).left - 0.325) < 1e-8);
  const touching = studioFramePadding([first, { ...second, offsetXMm: 0 }], geometry);
  assert.equal(touching.get(first.id).right, 0);
  assert.equal(touching.get(second.id).left, 0);
});

test("the frame and divider clear the final response by 1.5 mm without moving bubbles", () => {
  const styled = { ...answer, startQ: 41, endQ: 50, rows: 10, presentation: { frame: true, showHeading: false, showAnswerHeader: false } };
  const design = blockDecorationLayout(styled, geometry);
  const pad = studioFramePadding([styled], geometry).get(styled.id);
  const inkRadius = geometry.bubbleDiameterMm / 2 + BUBBLE_STROKE_PT * 25.4 / 72 / 2;
  assert.ok(Math.abs(rowHeight(geometry) / 2 + pad.bottom - inkRadius - RESPONSE_FRAME_STROKE_MM / 2 - 1.5) < 1e-8);
  const svg = render({ questionBands: true }, [styled]);
  const frame = svg.match(/data-block-frame=""[^>]+height="([^"]+)"/);
  const divider = svg.match(/data-response-divider=""[^>]+height="([^"]+)"/);
  const band = svg.match(/data-question-band=""[^>]+height="([^"]+)"/);
  assert.equal(Number(frame[1]), design.bottom + pad.bottom);
  assert.equal(Number(divider[1]), design.bottom + pad.bottom);
  assert.equal(Number(band[1]), 5 * rowHeight(geometry) + pad.bottom);
  assert.deepEqual(svg.match(/<circle[^>]+>/g), render(undefined, [{ ...styled, presentation: undefined }]).match(/<circle[^>]+>/g));

  const below = { ...styled, id: "below", blockId: "below", row0: styled.row0 + styled.rows, offsetYMm: 0.75 };
  assert.ok(Math.abs(studioFramePadding([styled, below], geometry).get(styled.id).bottom - 0.4) < 1e-8);
  assert.equal(studioFramePadding([styled, { ...below, offsetYMm: 0 }], geometry).get(styled.id).bottom, 0);
});

test("the sheet-wide frame gap can grow, shrink to zero, and survive JSON round-trip", () => {
  const framed = blocks.map(block => ({ ...block, presentation: { frame: true, showHeading: false } }));
  const centered = { ...geometry, cellHeightMm: 7.5 };
  for (const gap of [0, 0.5, 1.5, 2.75]) {
    const decorations = { frameBottomGapMm: gap };
    for (const block of framed) {
      const { bottomGapMm } = studioFramePadding([block], centered, undefined, decorations).get(block.id);
      assert.ok(Math.abs(bottomGapMm - gap) < 1e-8, block.blockType);
    }
    const document = buildStudioExportJson({ ...config, decorations }, geometry, framed, mappingFromGeometry(framed, geometry));
    assert.equal(parseStudioImportJson(JSON.parse(JSON.stringify(document))).config.decorations.frameBottomGapMm, gap);
  }
  for (const value of [-1, "1.5", true, Infinity]) {
    assert.ok(validateStudioLayout(geometry, framed, undefined, { frameBottomGapMm: value })
      .some(({ message }) => message.includes("Bottom frame gap")));
  }
  assert.equal(studioFramePadding(blocks, geometry, undefined, { frameBottomGapMm: 2 }).size, 0);
});

test("bottom rules can meet the standard gap alongside the outer corner guides", () => {
  const g = {
    ...geometry, cellWidthMm: 5, cellHeightMm: 5, gridCols: 36, gridRows: 50,
    gridOriginXMm: 15.36, gridOriginYMm: 32, bubbleDiameterMm: 4, fiducialMm: 6,
    fiducialKeepoutMm: 4, timingWidthMm: 4, timingHeightMm: 1.5,
  };
  const sheet = [
    { ...roll, cols: 4, col0: 0, row0: 40, presentation: { frame: true } },
    { ...answer, cols: 5, col0: 31, row0: 40, rows: 10, startQ: 1, endQ: 10, presentation: { frame: true } },
  ];
  assert.deepEqual(validateStudioLayout(g, sheet, 10), []);
  const padding = studioFramePadding(sheet, g);
  assert.deepEqual(sheet.map(block => padding.get(block.id).bottomGapMm), [1.5, 1.5]);
});

test("the framed headings share a readable font size and shading transparency persists", () => {
  const styled = { ...answer, label: "Q. No. . Responses", presentation: { frame: true, showAnswerHeader: false } };
  const decorations = { questionBands: true, shadingColor: "#0044aa", shadingTransparencyPct: 50 };
  const svg = render(decorations, [styled]);
  const headings = [...svg.matchAll(/data-question-header=""[^>]+font-size="([^"]+)"[^>]*>([^<]+)<\/text>/g)];
  assert.equal(headings.length, 2);
  assert.deepEqual(headings.map(match => match[2]), ["Q. No.", "Responses"]);
  assert.equal(headings[0][1], "2.2");
  assert.equal(headings[0][1], headings[1][1]);
  assert.match(svg, /data-question-band=""[^>]+fill="#e4ebf6" fill-opacity="0.5"/);
  assert.match(svg, /data-answer-header-band=""[^>]+fill="#e4ebf6" fill-opacity="0.5"/);
  assert.match(render({ ...decorations, shadingTransparencyPct: 100 }, [styled]), /data-question-band=""[^>]+fill-opacity="0"/);
  assert.equal(studioShadingFill("#0044aa", 0), "#e4ebf6");
  assert.equal(studioShadingFill("#0044aa", 50), "#f1f5fa");
  assert.equal(studioShadingFill("#0044aa", 100), "#ffffff");
  const document = buildStudioExportJson({ ...config, decorations }, geometry, [styled], mappingFromGeometry([styled], geometry));
  assert.equal(parseStudioImportJson(document).config.decorations.shadingTransparencyPct, 50);
  for (const invalid of [-1, 101, true, "50"]) {
    assert.ok(validateStudioLayout(geometry, [styled], undefined, { ...decorations, shadingTransparencyPct: invalid })
      .some(problem => problem.code === "decorations"));
  }
});
