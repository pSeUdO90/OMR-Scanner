import { columnWidth, rowHeight, gridBounds, BUBBLE_STROKE_PT, fiducialKeepout, timingMark, timingRows, type SheetGeometry } from "./geometry";
import { DATE_DIGIT_COUNT, blockPositionMm, blockTargetMm, blockWidthCells, bubbleRowsForBlocks, digitColumnOffset, isBlockOffset, isGroupedDate, isMcqOptionLabels, type StudioBlock } from "./layoutEngine";
import { BLOCK_PRESENTATION_FLAGS, DIGIT_BOX_GAP_MM, DIGIT_BOX_MIN_MM, DIGIT_BOX_STROKE_MM, MAX_HEADING_SPACING_MM, blockDecorationLayout, digitBoxHeight, digitBoxWidth, isDigitBoxSize, isFrameBottomGap, isHeadingSpacing, isShadingColor, isShadingTransparency, type SheetDecorations } from "./sheetDecorations";
import type { StudioTypography } from "./typography";

export type LayoutProblem = { code: string; message: string };
type Rect = { x0: number; y0: number; x1: number; y1: number };
type Bubble = { x: number; y: number; block: number };

function intersects(x: number, y: number, radius: number, rect: Rect) {
  const dx = x - Math.max(rect.x0, Math.min(x, rect.x1));
  const dy = y - Math.max(rect.y0, Math.min(y, rect.y1));
  return dx * dx + dy * dy <= radius * radius;
}

/** Validate printed positions, including stroke width, before saving or printing. */
export function validateStudioLayout(g: SheetGeometry, blocks: StudioBlock[], expectedQuestions?: number, decorations?: SheetDecorations, typography?: StudioTypography): LayoutProblem[] {
  const problems: LayoutProblem[] = [];
  const seen = new Set<string>();
  const add = (code: string, key: string, message: string) => {
    if (!seen.has(`${code}:${key}`)) problems.push({ code, message });
    seen.add(`${code}:${key}`);
  };
  const positive = [g.pageWidthMm, g.pageHeightMm, g.cellMm, columnWidth(g), rowHeight(g), g.bubbleDiameterMm, g.fiducialMm, g.timingWidthMm, g.timingHeightMm];
  const nonnegative = [g.marginLeftMm, g.marginRightMm, g.marginTopMm, g.marginBottomMm, g.fiducialInsetMm, g.fiducialKeepoutMm, g.extraTimingRows];
  if (positive.some((n) => !Number.isFinite(n) || n <= 0) || nonnegative.some((n) => !Number.isFinite(n) || n < 0)
      || [g.gridOriginXMm,g.gridOriginYMm].some(n=>n !== undefined && (!Number.isFinite(n) || n < 0))
      || !Number.isInteger(g.extraTimingRows)
      || ![g.gridCols, g.gridRows].every((n) => Number.isInteger(n) && n > 0 && n <= 1000)) {
    return [{ code: "geometry", message: "Use finite, positive page, grid, bubble, and marker sizes with nonnegative margins." }];
  }
  if (blocks.length > 500) return [{ code: "layout_size", message: "Layout contains too many blocks (maximum 500)." }];
  if (decorations?.shadingColor !== undefined && !isShadingColor(decorations.shadingColor)) {
    add("decorations", "shadingColor", "Shading colour must be a six-digit hex colour.");
  }
  if (decorations?.shadingTransparencyPct !== undefined && !isShadingTransparency(decorations.shadingTransparencyPct)) {
    add("decorations", "shadingTransparencyPct", "Shading transparency must be between 0 and 100 percent.");
  }
  if (decorations?.frameBottomGapMm !== undefined && !isFrameBottomGap(decorations.frameBottomGapMm)) {
    add("decorations", "frameBottomGapMm", "Bottom frame gap must be a nonnegative number in millimetres.");
  }
  const bounds = gridBounds(g);
  if ((g.gridOriginXMm !== undefined || g.gridOriginYMm !== undefined)
      && (bounds.endXMm > g.pageWidthMm+1e-6 || bounds.endYMm > g.pageHeightMm+1e-6)) {
    add("grid_bounds", "", "The positioned grid must fit on the page. Move its start or reduce its end, rows, or columns.");
  }
  if (g.fiducialInsetMm + g.fiducialMm > Math.min(g.pageWidthMm, g.pageHeightMm) / 2
      || g.fiducialInsetMm + g.timingWidthMm > g.pageWidthMm / 2) {
    add("marker_geometry", "", "Corner markers and timing tracks must fit inside the page without crossing each other.");
  }
  if (g.bubbleDiameterMm >= Math.min(columnWidth(g), rowHeight(g))) add("bubble_size", "", "Bubbles must be smaller than their grid cells.");
  const radius = g.bubbleDiameterMm / 2 + BUBBLE_STROKE_PT * 25.4 / 72 / 2;
  const bubbles: Bubble[] = [];
  const rects: (Rect & { index: number })[] = [];
  const writingBoxes: typeof rects = [];
  const frames: (typeof rects[number] & { bodyX: number; bodyY: number })[] = [];
  const valid: StudioBlock[] = [];
  const ids = new Set<string>();
  const bindings = new Set<string>();
  const questions = new Set<number>();
  let targetCount = 0;
  blocks.forEach((block, index) => {
    const name = block.label || block.blockId || `Block ${index + 1}`;
    if (block.presentation !== undefined) {
      const style = block.presentation;
      if (!style || typeof style !== "object" || Array.isArray(style)
          || BLOCK_PRESENTATION_FLAGS.some((key) => style[key] !== undefined && typeof style[key] !== "boolean")) {
        add("block_presentation", String(index), `${name}: frame and label visibility must be on or off.`);
      }
      if (style?.headingSpacingMm !== undefined && !isHeadingSpacing(style.headingSpacingMm)) {
        add("heading_spacing", String(index), `${name}: heading spacing must be between 0 and ${MAX_HEADING_SPACING_MM} mm.`);
      }
    }
    if (!block.blockId?.trim() || ids.has(block.blockId)) add("block_id", String(index), `${name}: block IDs must be nonempty and unique.`);
    ids.add(block.blockId);
    if (block.dbColumnBinding && bindings.has(block.dbColumnBinding)) add("binding", String(index), `${name}: column binding is already used.`);
    if (block.dbColumnBinding) bindings.add(block.dbColumnBinding);
    const width = blockWidthCells(block);
    if (![block.col0, block.row0, block.cols, block.rows].every(Number.isInteger)
        || block.col0 < 0 || block.row0 < 0 || block.cols < 1 || block.rows < 1
        || block.col0 + width > g.gridCols || block.row0 + block.rows > g.gridRows
        || !["GRID_MCQ", "GRID_DIGIT", "GRID_DATE", "GRID_NAME"].includes(block.blockType)) {
      add("block_geometry", String(index), `${name}: use whole cell positions and positive dimensions within the grid.`);
      return;
    }
    if (isGroupedDate(block) && (block.cols !== DATE_DIGIT_COUNT || block.rows !== 10)) {
      add("block_geometry", String(index), `${name}: a grouped date needs six digit columns and ten rows.`);
      return;
    }
    if ([block.offsetXMm, block.offsetYMm].some((value) => value !== undefined && !isBlockOffset(value))) {
      add("block_offset", String(index), `${name}: use finite X and Y offsets in millimetres.`);
      return;
    }
    let firstCol = 0;
    let cols = block.cols;
    if (block.blockType === "GRID_MCQ") {
      const options = block.options || "ABCD";
      const start = block.startQ ?? 1;
      const end = block.endQ ?? start + block.rows - 1;
      if (!isMcqOptionLabels(options) || block.cols !== options.length + 1
          || !Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end - start + 1 !== block.rows) {
        add("question_geometry", String(index), `${name}: question range, rows, and option columns must agree.`);
        return;
      }
      firstCol = 1;
      cols = options.length;
      for (let q = start; q <= end; q++) {
        if (questions.has(q)) add("question_overlap", String(q), `Question ${q} appears in more than one block.`);
        questions.add(q);
      }
    }
    targetCount += cols * block.rows;
    if (targetCount > 20000) {
      add("layout_size", "", "Layout contains too many bubbles (maximum 20,000).");
      return;
    }
    const origin = blockPositionMm(block, g);
    const right = origin.xMm + width * columnWidth(g);
    const bottom = origin.yMm + block.rows * rowHeight(g);
    if ((block.offsetXMm || block.offsetYMm) && (origin.xMm < -1e-6 || origin.yMm < -1e-6
        || right > g.pageWidthMm + 1e-6 || bottom > g.pageHeightMm + 1e-6)) {
      add("block_offset", String(index), `${name}: the offset moves this block off the page.`);
      return;
    }
    valid.push(block);
    rects.push({ index, x0: origin.xMm, y0: origin.yMm, x1: right, y1: bottom });
    const design = blockDecorationLayout(block, g, typography, decorations);
    if (design.frame) frames.push({
      index, x0: origin.xMm + design.left, y0: origin.yMm + design.top, x1: right, y1: bottom,
      bodyX: origin.xMm, bodyY: origin.yMm,
    });
    if (decorations?.digitBoxes && (block.blockType === "GRID_DIGIT" || block.blockType === "GRID_DATE")) {
      const boxWidth = digitBoxWidth(g, decorations);
      const boxHeight = digitBoxHeight(g, decorations);
      if (!isDigitBoxSize(boxWidth) || !isDigitBoxSize(boxHeight) || boxWidth > columnWidth(g) || boxHeight > g.pageHeightMm) {
        add("writing_box_size", "", `Use writing box sizes of at least ${DIGIT_BOX_MIN_MM} mm. Width cannot exceed the digit-column width.`);
      } else {
        const top = origin.yMm - DIGIT_BOX_GAP_MM - boxHeight - DIGIT_BOX_STROKE_MM / 2;
        const inset = (columnWidth(g) - boxWidth) / 2;
        writingBoxes.push({ index, x0: origin.xMm + inset, y0: top, x1: right - inset, y1: origin.yMm - DIGIT_BOX_GAP_MM });
      }
    }
    for (let col = 0; col < cols; col++) {
      for (let row = 0; row < block.rows; row++) {
        const center = blockTargetMm(block, firstCol + digitColumnOffset(block, col), row, g);
        bubbles.push({ x: center.xMm, y: center.yMm, block: index });
      }
    }
  });
  if (expectedQuestions !== undefined && (!Number.isInteger(expectedQuestions) || expectedQuestions < 1
      || questions.size !== expectedQuestions || [...questions].some((q) => q > expectedQuestions))) {
    add("question_coverage", "", `Question blocks must cover questions 1–${expectedQuestions} exactly once.`);
  }
  for (let i = 0; i < rects.length; i++) {
    const a = rects[i];
    for (const b of rects.slice(i + 1)) {
      if (a.x0 < b.x1 - 1e-6 && a.x1 > b.x0 + 1e-6 && a.y0 < b.y1 - 1e-6 && a.y1 > b.y0 + 1e-6) {
        add("block_overlap", `${a.index}:${b.index}`, `${blocks[a.index].label} overlaps ${blocks[b.index].label}. Move one block.`);
      }
    }
  }
  const marks = timingRows(g, bubbleRowsForBlocks(valid)).flatMap((row) => (["left", "right"] as const).map((side) => {
    const r = timingMark(side, row, g);
    return { x0: r.xMm, y0: r.yMm, x1: r.xMm + r.widthMm, y1: r.yMm + r.heightMm };
  }));
  const keepouts = (["TL", "TR", "BL", "BR"] as const).map((id) => fiducialKeepout(id, g));
  const overlap = (a: Rect, b: Rect) => a.x0 < b.x1 - 1e-6 && a.x1 > b.x0 + 1e-6 && a.y0 < b.y1 - 1e-6 && a.y1 > b.y0 + 1e-6;
  for (const box of writingBoxes) {
    if (box.y0 < 0 || rects.some((body) => body.index !== box.index && overlap(box, body))
        || marks.some((mark) => overlap(box, mark)) || keepouts.some((zone) => overlap(box, zone))) {
      add("writing_boxes", String(box.index), `${blocks[box.index].label}: leave clear space above the number block for its writing boxes.`);
    }
  }
  for (const frame of frames) {
    const wings = [{ ...frame, y1: frame.bodyY }];
    if (frame.x0 < frame.bodyX) wings.push({ ...frame, y0: frame.bodyY, x1: frame.bodyX });
    if (Math.min(frame.x0, frame.y0) < 0 || frame.x1 > g.pageWidthMm + 1e-6 || frame.y1 > g.pageHeightMm + 1e-6
        || marks.some((mark) => overlap(frame, mark)) || keepouts.some((zone) => overlap(frame, zone))
        || rects.some((body) => body.index !== frame.index && wings.some((wing) => overlap(wing, body)))
        || [...writingBoxes, ...frames].some((other) => other.index !== frame.index && overlap(frame, other))) {
      const block = blocks[frame.index];
      add("block_frame", String(frame.index), `${block.label || block.blockId}: leave clear space for the frame. Move the block or reduce heading spacing.`);
    }
  }
  if (marks.some((mark) => keepouts.some((zone) => mark.x0 <= zone.x1 && mark.x1 >= zone.x0 && mark.y0 <= zone.y1 && mark.y1 >= zone.y0))) {
    add("timing_fiducial_overlap", "", "Timing tracks enter a corner marker's safety area. Move blocks away from the top and bottom edges or disable timing synchronization.");
  }
  const buckets = new Map<string, Bubble[]>();
  const diameter = radius * 2;
  for (const bubble of bubbles) {
    const name = blocks[bubble.block].label || blocks[bubble.block].blockId;
    if (bubble.x - radius < 0 || bubble.x + radius > g.pageWidthMm || bubble.y - radius < 0 || bubble.y + radius > g.pageHeightMm) {
      add("page_overflow", String(bubble.block), `${name}: bubbles extend beyond the printed page.`);
    }
    if (marks.some((r) => intersects(bubble.x, bubble.y, radius, r))) add("timing_overlap", String(bubble.block), `${name}: bubbles touch a timing track. Move the block inward.`);
    if (keepouts.some((r) => intersects(bubble.x, bubble.y, radius, r))) add("fiducial_overlap", String(bubble.block), `${name}: bubbles enter a corner marker's safety area.`);
    const bx = Math.floor(bubble.x / diameter), by = Math.floor(bubble.y / diameter);
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
      for (const other of buckets.get(`${bx + dx}:${by + dy}`) || []) {
        if ((bubble.x - other.x) ** 2 + (bubble.y - other.y) ** 2 <= diameter ** 2) {
          add("bubble_overlap", [bubble.block, other.block].sort().join(":"), `${name}: bubbles touch or overlap another bubble.`);
        }
      }
    }
    const key = `${bx}:${by}`;
    buckets.set(key, [...(buckets.get(key) || []), bubble]);
  }
  return problems;
}
