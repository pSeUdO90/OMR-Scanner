import { CONTENT_COL0, CONTENT_COL1, CONTENT_ROW0, CONTENT_ROW1, cellCenter, cellOrigin, columnWidth, rowHeight, type SheetGeometry, DEFAULT_GEOMETRY } from "./geometry";
import type { BlockPresentation, SheetDecorations } from "./sheetDecorations";
import type { StudioFont, StudioTextAlignment, StudioTextStyle, StudioTypography } from "./typography";

export type BlockType = "GRID_MCQ" | "GRID_DIGIT" | "GRID_DATE" | "GRID_NAME";

export const BLOCK_TYPES: BlockType[] = ["GRID_MCQ", "GRID_DIGIT", "GRID_DATE", "GRID_NAME"];
export const STUDIO_OPTION_PRESETS = [["ABCD", "A–D"], ["1234", "1–4"], ["ABCDE", "A–E"]] as const;
export const MAX_QUESTION_BLOCK_GAP_CELLS = 8;
export const DATE_DIGIT_COUNT = 6;
export const DATE_GROUP_BOUNDARIES = [2, 4] as const;

export type StudioBlock = {
  id: string;
  blockId: string;
  dbColumnBinding: string;
  blockType: BlockType;
  label: string;
  col0: number;
  row0: number;
  cols: number;
  rows: number;
  dateGrouped?: boolean;
  labelFont?: StudioFont;
  labelSizeMm?: number;
  labelStyle?: StudioTextStyle;
  labelAlign?: StudioTextAlignment;
  presentation?: BlockPresentation;
  offsetXMm?: number;
  offsetYMm?: number;
  options?: string;
  startQ?: number;
  endQ?: number;
};

type BlockWidth = Pick<StudioBlock, "blockType" | "cols" | "dateGrouped">;

export function isBlockOffset(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function blockPositionMm(block: StudioBlock, g: SheetGeometry) {
  const origin = cellOrigin(block.col0, block.row0, g);
  return { xMm: origin.xMm + (block.offsetXMm ?? 0), yMm: origin.yMm + (block.offsetYMm ?? 0) };
}

export function blockTargetMm(block: StudioBlock, col: number, row: number, g: SheetGeometry) {
  const center = cellCenter(block.col0 + col, block.row0 + row, g);
  return { xMm: center.xMm + (block.offsetXMm ?? 0), yMm: center.yMm + (block.offsetYMm ?? 0) };
}

export function isGroupedDate(block: Pick<BlockWidth, "blockType" | "dateGrouped">) {
  return block.blockType === "GRID_DATE" && block.dateGrouped === true;
}

export function blockWidthCells(block: BlockWidth) {
  return block.cols + (isGroupedDate(block) ? DATE_GROUP_BOUNDARIES.length : 0);
}

/** Digit indices stay contiguous in the scan map; only their printed positions skip cells. */
export function digitColumnOffset(block: BlockWidth, digitCol: number) {
  return digitCol + (isGroupedDate(block) ? DATE_GROUP_BOUNDARIES.filter((col) => col <= digitCol).length : 0);
}

export type StudioConfig = {
  title: string;
  questionCount: number;
  questionColumns: number;
  questionBlockGapCells?: number;
  optionSet: string;
  rollCols: number;
  subjectCols: number;
  seriesCols: number;
  typography?: StudioTypography;
  decorations?: SheetDecorations;
};

export function isMcqOptionLabels(value: unknown): value is string {
  return typeof value === "string" && (value === "1234" || (/^[A-F]+$/.test(value) && new Set(value).size === value.length));
}

export function isQuestionBlockGap(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= MAX_QUESTION_BLOCK_GAP_CELLS;
}

/** Re-space existing question columns without rebuilding their blocks or touching other grids. */
export function spaceQuestionBlocks(blocks: StudioBlock[], gap: number, gridCols: number): StudioBlock[] | null {
  const widthByCol = new Map<number, number>();
  for (const block of blocks) {
    if (block.blockType === "GRID_MCQ") {
      widthByCol.set(block.col0, Math.max(widthByCol.get(block.col0) ?? 0, block.cols));
    }
  }
  const columns = [...widthByCol.keys()].sort((a, b) => a - b);
  if (columns.length < 2) return blocks;
  let nextCol = columns[0];
  const positions = new Map<number, number>();
  for (const col of columns) {
    const width = widthByCol.get(col)!;
    if (nextCol + width > gridCols) return null;
    positions.set(col, nextCol);
    nextCol += width + gap;
  }
  return blocks.map(block => block.blockType === "GRID_MCQ" ? { ...block, col0: positions.get(block.col0)! } : block);
}

export function applyMcqOptions(block: StudioBlock, options: string): StudioBlock {
  if (!isMcqOptionLabels(options) || (block.options === options && block.cols === options.length + 1)) return block;
  return { ...block, options, cols: 1 + options.length };
}

export function applyStudioOptionSet(blocks: StudioBlock[], options: string): StudioBlock[] {
  return blocks.map((block) => block.blockType === "GRID_MCQ" ? applyMcqOptions(block, options) : block);
}

function uid(prefix: string) {
  return `${prefix}-${Math.random().toString(36).slice(2, 8)}`;
}

export function defaultConfig(): StudioConfig {
  return {
    title: "Gyana Vikash OMR",
    questionCount: 100,
    questionColumns: 4,
    optionSet: "ABCD",
    rollCols: 8,
    subjectCols: 3,
    seriesCols: 3,
  };
}

function contentBounds(g: SheetGeometry = DEFAULT_GEOMETRY) {
  return {
    col0: g.contentCol0 ?? CONTENT_COL0,
    col1: g.contentCol1 ?? CONTENT_COL1,
    row0: g.contentRow0 ?? CONTENT_ROW0,
    row1: g.contentRow1 ?? CONTENT_ROW1,
  };
}

function fits(col0: number, row0: number, cols: number, rows: number, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const b = contentBounds(g);
  return col0 >= b.col0 && row0 >= b.row0 && col0 + cols - 1 <= b.col1 && row0 + rows - 1 <= b.row1;
}

export function buildDefaultBlocks(config: StudioConfig, g: SheetGeometry = DEFAULT_GEOMETRY): StudioBlock[] {
  const questionCount = Math.max(10, Math.min(200, Math.round(config.questionCount)));
  const questionColumns = Math.max(1, Math.min(6, Math.round(config.questionColumns)));
  const options = config.optionSet;
  const rollCols = Math.max(4, Math.min(12, Math.round(config.rollCols)));
  const subjectCols = Math.max(2, Math.min(6, Math.round(config.subjectCols)));
  const seriesCols = Math.max(2, Math.min(6, Math.round(config.seriesCols)));
  const b = contentBounds(g);

  const blocks: StudioBlock[] = [];
  let cursor = b.col0;
  const metaRow = b.row0;

  const digitSpecs: Array<Omit<StudioBlock, "id" | "col0" | "row0" | "rows">> = [
    {
      blockId: "roll_number_grid",
      dbColumnBinding: "candidates.roll_number",
      blockType: "GRID_DIGIT",
      label: "Roll Number",
      cols: rollCols,
    },
    {
      blockId: "subject_code_grid",
      dbColumnBinding: "exams.subject_code",
      blockType: "GRID_DIGIT",
      label: "Subject Code",
      cols: subjectCols,
    },
    {
      blockId: "test_series_grid",
      dbColumnBinding: "exams.test_series",
      blockType: "GRID_DIGIT",
      label: "Test Series",
      cols: seriesCols,
    },
  ];

  for (const spec of digitSpecs) {
    if (!fits(cursor, metaRow, spec.cols, 10, g)) break;
    blocks.push({
      ...spec,
      id: uid(spec.blockId),
      col0: cursor,
      row0: metaRow,
      rows: 10,
    });
    cursor += spec.cols + 1;
  }

  const mcqRow0 = metaRow + 12;
  const available = b.col1 - b.col0 + 1;
  const optionCount = options.length;
  const unit = 1 + optionCount;
  let gap = config.questionBlockGapCells ?? 1;
  if (config.questionBlockGapCells === undefined) {
    while (questionColumns * unit + (questionColumns - 1) * gap > available && gap > 0) gap -= 1;
  }

  const perCol = Math.ceil(questionCount / questionColumns);
  let q = 1;
  for (let i = 0; i < questionColumns; i++) {
    const endQ = Math.min(questionCount, q + perCol - 1);
    const rows = endQ - q + 1;
    const col0 = b.col0 + i * (unit + gap);
    if (!fits(col0, mcqRow0, unit, rows, g)) break;
    blocks.push({
      id: uid("mcq"),
      blockId: `mcq_column_${i + 1}`,
      dbColumnBinding: `student_responses.q_${String(q).padStart(2, "0")}_to_${String(endQ).padStart(2, "0")}`,
      blockType: "GRID_MCQ",
      label: `Questions ${q}–${endQ}`,
      col0,
      row0: mcqRow0,
      cols: unit,
      rows,
      options,
      startQ: q,
      endQ,
    });
    q = endQ + 1;
    if (q > questionCount) break;
  }
  return blocks;
}

export function isDigitLike(blockType: BlockType) {
  return blockType === "GRID_DIGIT" || blockType === "GRID_DATE" || blockType === "GRID_NAME";
}

export function applyBlockType(block: StudioBlock, blockType: BlockType, optionSet = "ABCD"): StudioBlock {
  if (blockType === "GRID_DATE") {
    return { ...block, blockType, rows: 10, cols: DATE_DIGIT_COUNT, dateGrouped: true };
  }
  const { dateGrouped: _dateGrouped, ...base } = block;
  if (blockType === "GRID_MCQ") {
    const startQ = Math.max(1, Math.round(Number(block.startQ) || 1));
    const endQ = Math.max(startQ, Math.round(Number(block.endQ) || startQ + Math.max(0, block.rows - 1)));
    const options = block.options && isMcqOptionLabels(block.options) ? block.options : optionSet;
    return {
      ...base,
      blockType,
      startQ,
      endQ,
      options,
      rows: endQ - startQ + 1,
      cols: Math.max(2, 1 + options.length),
    };
  }
  if (blockType === "GRID_NAME") {
    return { ...base, blockType, rows: block.rows >= 26 ? block.rows : 26, cols: Math.max(1, block.cols) };
  }
  return { ...base, blockType, rows: block.rows >= 10 ? Math.min(block.rows, 10) : 10 };
}

export function applyMcqRange(block: StudioBlock, startQ: number, endQ: number): StudioBlock {
  const start = Math.max(1, Math.round(startQ) || 1);
  const end = Math.max(start, Math.round(endQ) || start);
  return { ...block, startQ: start, endQ: end, rows: end - start + 1 };
}

export function addDigitBlock(
  blocks: StudioBlock[], label = "Custom ID", g: SheetGeometry = DEFAULT_GEOMETRY, blockType: "GRID_DIGIT" | "GRID_DATE" = "GRID_DIGIT",
): StudioBlock[] {
  const date = blockType === "GRID_DATE";
  const spec = { blockType, cols: date ? DATE_DIGIT_COUNT : 4, ...(date ? { dateGrouped: true } : {}) };
  const width = blockWidthCells(spec);
  const rows = 10;
  const b = contentBounds(g);
  const existing = blocks.map((block) => ({
    col: block.col0 + (block.offsetXMm ?? 0) / columnWidth(g),
    row: block.row0 + (block.offsetYMm ?? 0) / rowHeight(g),
    width: blockWidthCells(block),
    rows: block.rows,
  }));
  for (let row = b.row0; row <= b.row1 - rows + 1; row++) {
    for (let col = b.col0; col <= b.col1 - width + 1; col++) {
      const overlap = existing.some(
        (block) =>
          col < block.col + block.width + 1 &&
          col + width + 1 > block.col &&
          row < block.row + block.rows + 1 &&
          row + rows + 1 > block.row,
      );
      if (overlap) continue;
      const slug = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "custom_id";
      return [
        ...blocks,
        {
          id: uid("meta"),
          blockId: `${slug}_grid`,
          dbColumnBinding: date ? "exams.exam_date" : `candidates.${slug}`,
          ...spec,
          label,
          col0: col,
          row0: row,
          rows,
        },
      ];
    }
  }
  return blocks;
}

export function bubbleRowsForBlocks(blocks: StudioBlock[]): number[] {
  const rows = new Set<number>();
  for (const block of blocks) {
    for (let r = 0; r < block.rows; r++) rows.add(block.row0 + r);
  }
  return [...rows].sort((a, b) => a - b);
}

export function clampBlockOrigin(
  col0: number,
  row0: number,
  cols: number,
  rows: number,
  g: SheetGeometry = DEFAULT_GEOMETRY,
) {
  const maxCol = Math.max(0, g.gridCols - cols);
  const maxRow = Math.max(0, g.gridRows - rows);
  return {
    col0: Math.max(0, Math.min(maxCol, Math.round(col0))),
    row0: Math.max(0, Math.min(maxRow, Math.round(row0))),
  };
}
