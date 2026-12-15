import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import OmrCanvas from "../src/omrStudio/OmrCanvas";
import { mappingFromGeometry } from "../src/omrStudio/exportMapping";
import { cloneGeometry, columnWidth, cellOrigin, fiducialKeepout } from "../src/omrStudio/geometry";
import { buildStudioExportJson, parseStudioImportJson } from "../src/omrStudio/importStudioJson";
import { applyBlockType, blockWidthCells, buildDefaultBlocks, defaultConfig } from "../src/omrStudio/layoutEngine";
import { validateStudioLayout } from "../src/omrStudio/layoutValidation";

const g = cloneGeometry({ ...cloneGeometry(), cellWidthMm: 6, cellHeightMm: 5.5 });
const config = defaultConfig();
const [roll, subject, nameSource, answer] = buildDefaultBlocks(config, g);
const blocks = [
  { ...roll, offsetXMm: 1.25, offsetYMm: -0.75, labelAlign: "right" },
  { ...applyBlockType(subject, "GRID_DATE"), col0: 14, offsetXMm: -0.85, offsetYMm: 1.5 },
  { ...applyBlockType(nameSource, "GRID_NAME"), offsetXMm: -.95, offsetYMm: 1.7 },
  { ...answer, offsetXMm: 2.75, offsetYMm: -1.25 },
];

test("block offsets translate each kind of grid in the preview and mapping, then survive JSON import", () => {
  const typography = { labelAlign: "center" };
  const svg = renderToStaticMarkup(createElement(OmrCanvas, {
    title: "Test", geometry: g, blocks, typography, decorations: { responseLabel: "Response" },
    showGrid: false, selectedId: null, onSelect: () => {}, onMove: () => {},
  }));
  const zeroed = blocks.map(({ offsetXMm, offsetYMm, ...block }) => block);
  const before = mappingFromGeometry(zeroed, g);
  const after = mappingFromGeometry(blocks, g);
  blocks.forEach(({ offsetXMm, offsetYMm, blockId }, i) => {
    const tag = svg.match(/<g\b[^>]+>/g).find(group => group.includes(`data-block-id="${blockId}"`));
    assert.ok(tag?.includes(`transform="translate(${offsetXMm} ${offsetYMm})"`));
    assert.ok(tag.includes('role="button"'));
    const old = before.dataBlocks[i];
    const moved = after.dataBlocks[i];
    assert.equal(moved.targets.length, old.targets.length);
    moved.targets.forEach((t, j) => {
      assert.deepEqual(t.gridPosition, old.targets[j].gridPosition);
      assert.equal(t.value, old.targets[j].value);
      assert.ok(Math.abs((t.centerRelative.xPct - old.targets[j].centerRelative.xPct) * g.pageWidthMm / 100 - offsetXMm) < 1e-8);
      assert.ok(Math.abs((t.centerRelative.yPct - old.targets[j].centerRelative.yPct) * g.pageHeightMm / 100 - offsetYMm) < 1e-8);
    });
  });
  const headingX = cellOrigin(roll.col0, roll.row0, g).xMm + blockWidthCells(roll) * columnWidth(g);
  assert.ok(svg.includes(`<text data-block-heading="" x="${headingX}" text-anchor="end"`));
  assert.match(svg, /data-question-header=""[^>]+text-anchor="middle"[^>]+>Response<\/text>/);
  const full = parseStudioImportJson(JSON.parse(JSON.stringify(buildStudioExportJson({ ...config, typography }, g, blocks, after))));
  assert.deepEqual(full.config.typography, typography);
  assert.deepEqual(full.blocks, blocks);
  const mappingOnly = parseStudioImportJson(after);
  assert.deepEqual(mappingFromGeometry(mappingOnly.blocks, mappingOnly.geometry), after);
});

test("offsets that push a block off the page or overlap another block are rejected", () => {
  assert.ok(validateStudioLayout(g, [{ ...roll, offsetXMm: -g.pageWidthMm }])
    .some(({ code }) => code === "block_offset"));
  const near = { ...subject, col0: roll.col0 + roll.cols, row0: roll.row0 };
  assert.equal(validateStudioLayout(g, [roll, near]).length, 0);
  assert.ok(validateStudioLayout(g, [roll, { ...near, offsetXMm: -0.25 }])
    .some(({ code }) => code === "block_overlap"));
});

test("corner guides use the current keep-out rectangles without changing any print artwork", () => {
  const geometry = { ...g, pageWidthMm: 212, pageHeightMm: 300, fiducialMm: 9, fiducialInsetMm: 7, fiducialKeepoutMm: 4 };
  const preview = (showMarkerGuides) => renderToStaticMarkup(createElement(OmrCanvas, {
    geometry, blocks, showGrid: false, showMarkerGuides, title: "Test", selectedId: null,
    onSelect: () => {}, onMove: () => {},
  }));
  const withGuides = preview(true);
  const overlay = withGuides.match(/<g class="omr-marker-guides no-print"[^>]+>.*?<\/g>/);
  assert.ok(overlay);
  assert.match(overlay[0], /pointer-events="none"/);
  const outlines = [...overlay[0].matchAll(/data-corner-guide="([^"]+)" x="([^"]+)" y="([^"]+)" width="([^"]+)" height="([^"]+)"/g)];
  assert.deepEqual(outlines.map(([, id]) => id), ["TL", "TR", "BL", "BR"]);
  for (const [, id, ...values] of outlines) {
    const { x0, y0, x1, y1 } = fiducialKeepout(id, geometry);
    assert.deepEqual(values.map(Number), [x0, y0, x1 - x0, y1 - y0]);
  }
  const lines = [...overlay[0].matchAll(/data-corner-alignment="([^"]+)" x1="([^"]+)" y1="([^"]+)" x2="([^"]+)" y2="([^"]+)"/g)];
  assert.deepEqual(lines.map(([, side, ...values]) => [side, ...values.map(Number)]), [
    ["left", 11.5, 0, 11.5, 300],
    ["right", 200.5, 0, 200.5, 300],
    ["top", 0, 11.5, 212, 11.5],
    ["bottom", 0, 288.5, 212, 288.5],
  ]);
  assert.ok(withGuides.indexOf(overlay[0]) < withGuides.indexOf('data-fiducial="TL"'));
  assert.equal(withGuides.replace(overlay[0], ""), preview(false));
});
