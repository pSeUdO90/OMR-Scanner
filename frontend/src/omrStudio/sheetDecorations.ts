import { BUBBLE_STROKE_PT, columnWidth, fiducialKeepout, rowHeight, timingMark, timingRows, type SheetGeometry } from "./geometry";
import { blockPositionMm, blockWidthCells, bubbleRowsForBlocks, type StudioBlock } from "./layoutEngine";
import { DEFAULT_LABEL_SIZE_MM, DEFAULT_QUESTION_SIZE_MM, printedLabelSize, type StudioTypography } from "./typography";

export type SheetDecorations = {
  questionBands?: boolean;
  digitBands?: boolean;
  digitBoxes?: boolean;
  digitBoxWidthMm?: number;
  digitBoxHeightMm?: number;
  questionNumberLabel?: string;
  responseLabel?: string;
  shadingColor?: string;
  shadingTransparencyPct?: number;
  frameBottomGapMm?: number;
};

export const DEFAULT_SHEET_DECORATIONS: SheetDecorations = {
  questionBands: true, digitBands: true, digitBoxes: true,
};
export const BAND_FILL = "#f5eaf0";
export const DIGIT_BOX_STROKE = "#91536f";
export const DIGIT_BOX_STROKE_MM = 0.18;
export const RESPONSE_RULE_COLOR = "#9b3774";
export const RESPONSE_FRAME_STROKE_MM = 0.3;
export const RESPONSE_DIVIDER_MM = 0.4;
export const RESPONSE_BUBBLE_CLEARANCE_MM = 1.5;
export const DEFAULT_FRAME_BOTTOM_GAP_MM = 1.5;
const BUBBLE_OUTLINE_HALF_MM = BUBBLE_STROKE_PT * 25.4 / 72 / 2;
export const FRAME_SIDE_PADDING_MM = 1;
const FRAME_NEIGHBOR_CLEARANCE_MM = 0.35;
// The thin bottom rule can use the outer guide area. Preserve the inner
// marker quiet zone (~half the scanner's 31 px threshold window at 200 dpi).
const FRAME_MARKER_QUIET_MM = 2;
export const DIGIT_BOX_MIN_MM = 0.1;
export const HEADER_LABEL_LIMIT = 32;
export const MAX_HEADING_SPACING_MM = 12;

export type BlockPresentation = {
  frame?: boolean;
  showHeading?: boolean;
  showColumnLabels?: boolean;
  showResponseHeaders?: boolean;
  showAnswerHeader?: boolean;
  showRowLabels?: boolean;
  showWatermarks?: boolean;
  headingSpacingMm?: number;
};

export const BLOCK_PRESENTATION_FLAGS = ["frame", "showHeading", "showColumnLabels", "showResponseHeaders", "showAnswerHeader", "showRowLabels", "showWatermarks"] as const;
export function isHeadingSpacing(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= MAX_HEADING_SPACING_MM;
}

export function normalizeBlockPresentation(value: unknown): BlockPresentation | undefined {
  if (!value || typeof value !== "object") return undefined;
  const raw = value as Record<string, unknown>;
  const result: BlockPresentation = {};
  for (const key of BLOCK_PRESENTATION_FLAGS) {
    if (typeof raw[key] === "boolean") result[key] = raw[key];
  }
  if (isHeadingSpacing(raw.headingSpacingMm)) result.headingSpacingMm = raw.headingSpacingMm;
  return Object.keys(result).length ? result : undefined;
}

export function isShadingColor(value: unknown): value is string {
  return typeof value === "string" && /^#[\da-f]{6}$/i.test(value);
}

export function isShadingTransparency(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100;
}

export function isFrameBottomGap(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

export function frameBottomGapMm(decorations?: SheetDecorations) {
  const gap = decorations?.frameBottomGapMm;
  return isFrameBottomGap(gap) ? gap : DEFAULT_FRAME_BOTTOM_GAP_MM;
}

/** Preserve the hue while limiting the darkest channel to a light paper tint. */
export function studioShadingFill(value: unknown, transparency?: number) {
  const color = isShadingColor(value) ? value : BAND_FILL;
  const channels = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  const amount = Math.min(1, 27 / Math.max(1, 255 - Math.min(...channels)));
  const opacity = 1 - (isShadingTransparency(transparency) ? transparency / 100 : 0);
  return `#${channels.map((c) => (255 - Math.round(Math.round((255 - c) * amount) * opacity)).toString(16).padStart(2, "0")).join("")}`;
}

export function normalizeSheetDecorations(value: unknown): SheetDecorations | undefined {
  if (!value || typeof value !== "object") return undefined;
  const raw = value as Record<string, unknown>;
  const result: SheetDecorations = {};
  for (const key of ["questionBands", "digitBands", "digitBoxes"] as const) {
    if (typeof raw[key] === "boolean") result[key] = raw[key];
  }
  for (const key of ["digitBoxWidthMm", "digitBoxHeightMm"] as const) {
    if (isDigitBoxSize(raw[key])) result[key] = raw[key];
  }
  for (const key of ["questionNumberLabel", "responseLabel"] as const) {
    if (typeof raw[key] === "string") {
      const label = raw[key].replace(/[\x00-\x1f\x7f]/g, " ").trim().slice(0, HEADER_LABEL_LIMIT);
      if (label) result[key] = label;
    }
  }
  if (isShadingColor(raw.shadingColor)) result.shadingColor = raw.shadingColor.toLowerCase();
  if (isShadingTransparency(raw.shadingTransparencyPct)) result.shadingTransparencyPct = raw.shadingTransparencyPct;
  if (isFrameBottomGap(raw.frameBottomGapMm)) result.frameBottomGapMm = raw.frameBottomGapMm;
  return Object.keys(result).length ? result : undefined;
}

// Anchor to the actual question number so bands continue through split/dragged blocks.
export function questionShadeRuns(start: number, rows: number) {
  const runs: { row: number; count: number }[] = [];
  for (let row = 0; row < rows;) {
    const index = start + row - 1;
    const count = Math.min(rows - row, 5 - index % 5);
    if (Math.floor(index / 5) % 2 === 1) runs.push({ row, count });
    row += count;
  }
  return runs;
}

export function isDigitBoxSize(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= DIGIT_BOX_MIN_MM;
}

export function digitBoxWidth(g: SheetGeometry, decorations?: SheetDecorations) {
  return decorations?.digitBoxWidthMm ?? columnWidth(g);
}

export function digitBoxHeight(g: SheetGeometry, decorations?: SheetDecorations) {
  return decorations?.digitBoxHeightMm ?? Math.min(3.2, rowHeight(g) * 0.7);
}

export const DIGIT_BOX_GAP_MM = 0.25;

/** Printed decoration coordinates; never used to place scan targets. */
export function blockDecorationLayout(
  block: StudioBlock, g: SheetGeometry, typography?: StudioTypography, decorations?: SheetDecorations,
) {
  const style = block.presentation;
  const headingVisible = style?.showHeading !== false && typeof block.label === "string" && !!block.label.trim();
  const isMcq = block.blockType === "GRID_MCQ";
  const showAnswerHeader = !isMcq || style?.showAnswerHeader !== false;
  const showColumns = showAnswerHeader && style?.showColumnLabels !== false;
  const showRows = style?.showRowLabels !== false;
  const frame = style?.frame === true;
  // Some saved layouts use the block title itself for the two column headings.
  const combinedHeading = isMcq && frame && headingVisible
    ? block.label.trim().match(/^(q(?:uestion)?[.\s]*nos?\.?)[.\s/|:·–—-]+(responses?|answers?)$/i)
    : null;
  const showHeading = headingVisible && !combinedHeading;
  const isName = block.blockType === "GRID_NAME";
  const isDate = block.blockType === "GRID_DATE";
  const boxes = decorations?.digitBoxes === true && !isMcq && !isName;
  const captionSize = printedLabelSize(1.8, typography?.labelSizeMm);
  const headerSize = Math.max(DEFAULT_LABEL_SIZE_MM, captionSize);
  const headingSize = block.labelSizeMm ?? typography?.labelSizeMm ?? DEFAULT_LABEL_SIZE_MM;
  const boxTop = boxes ? -DIGIT_BOX_GAP_MM - digitBoxHeight(g, decorations) : 0;
  const hasCaptions = showColumns && (!boxes || isDate);
  const captionY = boxes ? boxTop - 0.6 : -1;
  const spacing = style?.headingSpacingMm ?? 0;
  const showHeaders = isMcq && showAnswerHeader && style?.showResponseHeaders !== false;
  const numberLabel = showHeaders
    ? decorations?.questionNumberLabel?.trim() || combinedHeading?.[1] || (frame && showRows ? "Q.No." : "")
    : combinedHeading?.[1] || "";
  const responseLabel = showHeaders
    ? decorations?.responseLabel?.trim() || combinedHeading?.[2] || (frame ? "Response" : "")
    : combinedHeading?.[2] || "";
  const hasSplitHeader = !!(numberLabel || responseLabel);
  const splitRuleY = (hasCaptions ? captionY - captionSize - 0.45 : -0.35) - spacing;
  const splitY = splitRuleY - (0.25 + 0.32 * headerSize);
  const splitTop = splitY - headerSize * 1.15 - 0.45;
  const answerHeaderRule = frame && hasSplitHeader ? splitRuleY : null;
  const contentTop = hasCaptions ? captionY - captionSize : boxTop;
  const headingPadding = isMcq && frame ? 0.25 + 0.32 * headingSize : 0.4;
  const headingY = hasSplitHeader
    ? splitTop - headingPadding - 0.2
    : Math.min(-3.2, contentTop - 0.6) - spacing;
  const primaryRule = showHeading ? headingY + headingPadding : null;
  const headingTop = isMcq && frame ? headingY - headingSize * 1.15 - 0.45 : headingY - headingSize - 0.65;
  const answerFrameTop = isMcq && frame
    ? Math.min(answerHeaderRule === null ? 0 : splitTop, showHeading ? headingTop : 0)
    : 0;
  const answerDividerTop = isMcq && frame && primaryRule !== null ? primaryRule : answerFrameTop;
  const top = Math.min(contentTop - 0.65, hasSplitHeader ? splitTop : 0, showHeading ? headingTop : 0);
  const cellW = columnWidth(g);
  const dividerX = isMcq && frame
    ? Math.max(RESPONSE_DIVIDER_MM, Math.min(cellW, (cellW * 3 - g.bubbleDiameterMm) / 2 - RESPONSE_BUBBLE_CLEARANCE_MM - BUBBLE_OUTLINE_HALF_MM))
    : cellW;
  let left = 0;
  let questionNumberShift = 0;
  if (showRows) {
    if (frame && isName) left = -cellW * 0.5;
    if (isMcq) {
      const lastQuestion = block.endQ || (block.startQ || 1) + block.rows - 1;
      const digits = Math.max(typography?.questionNumberDigits ?? 2, String(lastQuestion).length);
      const size = typography?.questionSizeMm ?? DEFAULT_QUESTION_SIZE_MM;
      const center = cellW / 2 - (typography?.questionNumberOffsetMm ?? 0);
      // Reserve a conservative tabular digit width and a little clearance at the stroke.
      const clearance = 0.35 * digits * size + 0.5;
      questionNumberShift = Math.max(0, center + clearance - (dividerX - RESPONSE_DIVIDER_MM));
      if (frame) left = Math.min(0, center - questionNumberShift - clearance);
    }
  }
  return {
    showHeading, showColumns, showRows, showWatermarks: style?.showWatermarks !== false,
    boxes, hasCaptions, frame, numberLabel, responseLabel, splitY,
    answerFrameTop, answerHeaderRule, answerDividerTop,
    responseDivider: isMcq && (showRows || !!numberLabel), questionNumberShift,
    headingSize, headerSize, captionSize, captionY, headingY, top, left, dividerX,
    right: blockWidthCells(block) * columnWidth(g), bottom: block.rows * rowHeight(g),
    primaryRule,
  };
}

type FrameSpace = { left: number; right: number; bottom: number; bottomGapMm: number };
type FrameRect = Omit<FrameSpace, "bottomGapMm"> & { top: number; frame: boolean };

function naturalFrameGap(cellSizeMm: number, bubbleDiameterMm: number, strokeMm: number) {
  return (cellSizeMm - bubbleDiameterMm) / 2 - BUBBLE_OUTLINE_HALF_MM - strokeMm / 2;
}

/** Fit the extra border space into unused paper. The block grid stays fixed. */
export function studioFramePadding(
  blocks: StudioBlock[], g: SheetGeometry, typography?: StudioTypography, decorations?: SheetDecorations,
): Map<string, FrameSpace> {
  const padding = new Map<string, FrameSpace>();
  if (!blocks.some(block => block.presentation?.frame === true)) return padding;
  const bounds = blocks.map(block => {
    const design = blockDecorationLayout(block, g, typography, decorations);
    const { xMm, yMm } = blockPositionMm(block, g);
    const top = design.frame && block.blockType === "GRID_MCQ" ? design.answerFrameTop
      : !design.frame && !design.hasCaptions && !design.boxes && !design.showHeading && !design.numberLabel && !design.responseLabel ? 0
      : design.top;
    return { left: xMm + design.left, right: xMm + design.right, top: yMm + top, bottom: yMm + design.bottom, frame: design.frame };
  });
  const obstacle = (r: { xMm: number; yMm: number; widthMm: number; heightMm: number }): FrameRect => ({
    left: r.xMm, right: r.xMm + r.widthMm, top: r.yMm, bottom: r.yMm + r.heightMm, frame: false,
  });
  const marks = timingRows(g, bubbleRowsForBlocks(blocks)).flatMap(row =>
    (["left", "right"] as const).map(side => obstacle(timingMark(side, row, g))));
  const markerZones = (markerGeometry: SheetGeometry) => (["TL", "TR", "BL", "BR"] as const).map(id => {
    const r = fiducialKeepout(id, markerGeometry);
    return { left: r.x0, right: r.x1, top: r.y0, bottom: r.y1, frame: false };
  });
  const neighbors = [...bounds, ...marks, ...markerZones(g)];
  const bottomNeighbors = [...bounds, ...marks, ...markerZones({
    ...g, fiducialKeepoutMm: Math.min(g.fiducialKeepoutMm, FRAME_MARKER_QUIET_MM),
  })];
  bounds.forEach((rect, index) => {
    if (!rect.frame) return;
    let left = Math.min(FRAME_SIDE_PADDING_MM, rect.left - FRAME_NEIGHBOR_CLEARANCE_MM);
    const rightTarget = blocks[index].blockType === "GRID_MCQ"
      ? Math.max(0, RESPONSE_BUBBLE_CLEARANCE_MM - naturalFrameGap(columnWidth(g), g.bubbleDiameterMm, RESPONSE_FRAME_STROKE_MM))
      : FRAME_SIDE_PADDING_MM;
    let right = Math.min(rightTarget, g.pageWidthMm - rect.right - FRAME_NEIGHBOR_CLEARANCE_MM);
    for (const other of neighbors) {
      if (other === rect || rect.top >= other.bottom || rect.bottom <= other.top) continue;
      const share = other.frame ? 0.5 : 1;
      if (other.left < rect.left) left = Math.min(left, (rect.left - other.right - FRAME_NEIGHBOR_CLEARANCE_MM) * share);
      if (other.right > rect.right) right = Math.min(right, (other.left - rect.right - FRAME_NEIGHBOR_CLEARANCE_MM) * share);
    }
    padding.set(blocks[index].id, { left: Math.max(0, left), right: Math.max(0, right), bottom: 0, bottomGapMm: 0 });
  });
  const targetGap = frameBottomGapMm(decorations);
  bounds.forEach((rect, index) => {
    const block = blocks[index];
    const pad = padding.get(block.id);
    if (!pad) return;
    // Check the final horizontal span, including the side padding of neighboring frames.
    const left = rect.left - pad.left;
    const right = rect.right + pad.right;
    const stroke = block.blockType === "GRID_MCQ" ? RESPONSE_FRAME_STROKE_MM : DIGIT_BOX_STROKE_MM;
    const naturalGap = naturalFrameGap(rowHeight(g), g.bubbleDiameterMm, stroke);
    let available = g.pageHeightMm - rect.bottom - FRAME_NEIGHBOR_CLEARANCE_MM;
    for (const [otherIndex, other] of bottomNeighbors.entries()) {
      if (other === rect || other.bottom <= rect.bottom) continue;
      const otherPad = otherIndex < blocks.length ? padding.get(blocks[otherIndex].id) : undefined;
      if (right <= other.left - (otherPad?.left ?? 0) || left >= other.right + (otherPad?.right ?? 0)) continue;
      available = Math.min(available, other.top - rect.bottom - FRAME_NEIGHBOR_CLEARANCE_MM);
    }
    // A reduced target can move the border inward, without changing the last bubble's position.
    pad.bottom = Math.min(targetGap - naturalGap, Math.max(0, available));
    pad.bottomGapMm = naturalGap + pad.bottom;
  });
  return padding;
}
