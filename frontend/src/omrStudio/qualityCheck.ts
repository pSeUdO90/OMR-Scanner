import { columnWidth, rowHeight, DEFAULT_GEOMETRY, gridOrigin, type SheetGeometry } from "./geometry";
import { blockWidthCells, bubbleRowsForBlocks, type StudioBlock } from "./layoutEngine";
import { validateStudioLayout } from "./layoutValidation";
import type { SheetDecorations } from "./sheetDecorations";
import type { StudioTypography } from "./typography";

export type QualityItem = { level: "ok" | "warn" | "fail"; code: string; message: string };

export function runQualityCheck(g: SheetGeometry, blocks: StudioBlock[], expectedQuestions?: number, optionSet = "ABCD", decorations?: SheetDecorations, typography?: StudioTypography): QualityItem[] {
  const items: QualityItem[] = [];
  const push = (level: QualityItem["level"], code: string, message: string) =>
    items.push({ level, code, message });
  const problems = validateStudioLayout(g, blocks, expectedQuestions, decorations, typography);
  problems.forEach(({ code, message }) => push("fail", code, message));
  if (problems.some((item) => ["geometry", "block_geometry", "layout_size"].includes(item.code))) return items;

  if (g.pageWidthMm <= 0 || g.pageHeightMm <= 0) {
    push("fail", "page", "Page width and height must be greater than 0 mm.");
  } else if (Math.abs(g.pageWidthMm - 210) > 0.5 || Math.abs(g.pageHeightMm - 297) > 0.5) {
    push("warn", "page", `Page is ${g.pageWidthMm}×${g.pageHeightMm} mm (A4 is 210×297).`);
  } else {
    push("ok", "page", "Page size is A4 (210×297 mm).");
  }

  if (g.cellMm <= 0 || g.gridCols < 1 || g.gridRows < 1) {
    push("fail", "grid", "Grid cell size, columns, and rows must be positive.");
  } else {
    const usedW = g.gridCols * columnWidth(g);
    const usedH = g.gridRows * rowHeight(g);
    const innerW = g.pageWidthMm - g.marginLeftMm - g.marginRightMm;
    const innerH = g.pageHeightMm - g.marginTopMm - g.marginBottomMm;
    // Where the grid lands, not just how big it is: a grid that is smaller than
    // the paper still runs off it if it is placed badly.
    const start = gridOrigin(g);
    const size = `Grid ${g.gridCols}×${g.gridRows} at ${columnWidth(g)} × ${rowHeight(g)} mm is ${usedW.toFixed(1)}×${usedH.toFixed(1)} mm`;
    if (start.xMm < -1e-6 || start.yMm < -1e-6 || start.xMm + usedW > g.pageWidthMm+1e-6 || start.yMm + usedH > g.pageHeightMm+1e-6) {
      push("fail", "grid", `${size} and runs off the ${g.pageWidthMm}×${g.pageHeightMm} mm page.`);
    } else if (start.xMm < g.marginLeftMm-1e-6 || start.yMm < g.marginTopMm-1e-6
      || start.xMm+usedW > g.pageWidthMm-g.marginRightMm+1e-6 || start.yMm+usedH > g.pageHeightMm-g.marginBottomMm+1e-6) {
      push("warn", "grid", `${size} and reaches into the margin: the printable area is ${innerW.toFixed(1)}×${innerH.toFixed(1)} mm.`);
    } else {
      push("ok", "grid", `${size} and fits inside the margins.`);
    }
  }

  if (g.bubbleDiameterMm <= 0) {
    push("fail", "bubble", "Bubble diameter must be greater than 0.");
  } else if (g.bubbleDiameterMm >= Math.min(columnWidth(g), rowHeight(g))) {
    push("fail", "bubble", "Bubble diameter must be smaller than the grid cell.");
  } else {
    const gapX = columnWidth(g) - g.bubbleDiameterMm;
    const gapY = rowHeight(g) - g.bubbleDiameterMm;
    if (Math.abs(gapX - g.bubbleGapMm) > 0.15 || Math.abs(gapY - g.bubbleGapMm) > 0.15) {
      push("warn", "bubble", `Actual cell gap is ${gapX.toFixed(2)} × ${gapY.toFixed(2)} mm (target ${g.bubbleGapMm} mm).`);
    } else {
      push("ok", "bubble", `Bubbles ${g.bubbleDiameterMm} mm with ${gapX.toFixed(2)} × ${gapY.toFixed(2)} mm cell gaps.`);
    }
  }

  if (g.fiducialMm < 4) {
    push("fail", "fiducial", "Corner markers should be at least 4 mm.");
  } else {
    push("ok", "fiducial", `Four ${g.fiducialMm} mm fiducials with ${g.fiducialKeepoutMm} mm keep-out.`);
  }

  const questions = blocks.filter((b) => b.blockType === "GRID_MCQ");
  const answerOptions = new Set(questions.map((b) => b.options ?? optionSet));
  if ((optionSet === "1234" || answerOptions.has("1234"))
      && (answerOptions.size !== 1 || !answerOptions.has("1234"))) {
    push("fail", "numeric_options", "Use 1234 for every question block in a numbered layout.");
  }
  if (!questions.length) {
    push("fail", "questions", "Add at least one question block.");
  } else {
    push("ok", "questions", `${questions.length} question column block(s) on the sheet.`);
  }

  const ids = blocks.map((b) => b.blockId.trim()).filter(Boolean);
  if (new Set(ids).size !== ids.length) {
    push("fail", "ids", "blockId values must be unique.");
  } else {
    push("ok", "ids", "Block IDs are unique.");
  }

  const binds = blocks.map((b) => b.dbColumnBinding.trim()).filter(Boolean);
  if (new Set(binds).size !== binds.length) {
    push("fail", "bind", "Database column bindings must be unique.");
  } else {
    push("ok", "bind", "Database bindings are unique.");
  }

  for (const block of blocks) {
    const overflow =
      block.col0 < 0 ||
      block.row0 < 0 ||
      block.col0 + blockWidthCells(block) > g.gridCols ||
      block.row0 + block.rows > g.gridRows;
    if (overflow) {
      push("fail", "overflow", `${block.label} has bubbles outside the grid.`);
    }
  }

  const rowCount = bubbleRowsForBlocks(blocks).length;
  if (g.syncTimingToBubbleRows) {
    if (rowCount < 1) {
      push("fail", "timing", "No bubble rows to synchronize timing tracks with.");
    } else {
      push("ok", "timing", `Timing tracks synchronized to ${rowCount} bubble row(s).`);
    }
  } else {
    push("warn", "timing", "Timing sync is off; marks follow keep-out rows instead of bubble rows.");
  }

  return items;
}

export function qualitySummary(items: QualityItem[]) {
  const fail = items.filter((i) => i.level === "fail").length;
  const warn = items.filter((i) => i.level === "warn").length;
  const ok = items.filter((i) => i.level === "ok").length;
  return { fail, warn, ok, passed: fail === 0 };
}

export function defaultGeometryForCheck() {
  return DEFAULT_GEOMETRY;
}
