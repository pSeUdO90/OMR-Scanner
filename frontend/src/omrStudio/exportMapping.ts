import { blockPositionMm, blockTargetMm, blockWidthCells, digitColumnOffset, isGroupedDate, type StudioBlock } from "./layoutEngine";
import {
  DEFAULT_GEOMETRY,
  columnWidth,
  rowHeight,
  gridOrigin,
  fiducialRect,
  mmToPct,
  sizeToPct,
  type SheetGeometry,
} from "./geometry";

export type MappingTarget = {
  targetId: number;
  gridPosition: { row: number; col: number };
  value: string;
  centerRelative: { xPct: number; yPct: number };
};

export type MappingBlock = {
  blockId: string;
  dbColumnBinding: string;
  blockType: "GRID_MCQ" | "GRID_DIGIT" | "GRID_DATE" | "GRID_NAME";
  label?: string;
  labelFont?: StudioBlock["labelFont"];
  labelSizeMm?: number;
  labelStyle?: StudioBlock["labelStyle"];
  labelAlign?: StudioBlock["labelAlign"];
  presentation?: StudioBlock["presentation"];
  offsetXMm?: number;
  offsetYMm?: number;
  options?: string;
  dateGrouped?: boolean;
  dimensions: { rows: number; cols: number; isColumnMajor: boolean };
  boundsRelative: { xPct: number; yPct: number; widthPct: number; heightPct: number };
  targets: MappingTarget[];
};

export type MappingDocument = {
  documentMetadata: {
    pageSize: { widthMm: number; heightMm: number };
    referenceAnchorTopLeft: { xPct: number; yPct: number };
    grid?: { cellMm: number; cellWidthMm?: number; cellHeightMm?: number; originXMm?: number; originYMm?: number; columns: number; rows: number; bubbleDiameterMm: number };
  };
  dataBlocks: MappingBlock[];
};

export function blockBoundsMm(block: StudioBlock, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const origin = blockPositionMm(block, g);
  return {
    xMm: origin.xMm,
    yMm: origin.yMm,
    widthMm: blockWidthCells(block) * columnWidth(g),
    heightMm: block.rows * rowHeight(g),
  };
}

export function nameTargets(block: StudioBlock, g: SheetGeometry = DEFAULT_GEOMETRY): MappingTarget[] {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  const targets: MappingTarget[] = [];
  let targetId = 1;
  for (let col = 0; col < block.cols; col++) {
    for (let row = 0; row < block.rows; row++) {
      const center = blockTargetMm(block, col, row, g);
      targets.push({
        targetId: targetId++,
        gridPosition: { row: row + 1, col: col + 1 },
        value: letters[row % 26],
        centerRelative: mmToPct(center.xMm, center.yMm, g),
      });
    }
  }
  return targets;
}

export function digitTargets(block: StudioBlock, g: SheetGeometry = DEFAULT_GEOMETRY): MappingTarget[] {
  const targets: MappingTarget[] = [];
  let targetId = 1;
  for (let col = 0; col < block.cols; col++) {
    for (let row = 0; row < block.rows; row++) {
      const center = blockTargetMm(block, digitColumnOffset(block, col), row, g);
      targets.push({
        targetId: targetId++,
        gridPosition: { row: row + 1, col: col + 1 },
        value: String(row % 10),
        centerRelative: mmToPct(center.xMm, center.yMm, g),
      });
    }
  }
  return targets;
}

export function mcqTargets(block: StudioBlock, g: SheetGeometry = DEFAULT_GEOMETRY): MappingTarget[] {
  const options = block.options || "ABCD";
  const startQ = block.startQ || 1;
  const endQ = block.endQ || startQ + block.rows - 1;
  const rowCount = Math.min(block.rows, Math.max(1, endQ - startQ + 1));
  const targets: MappingTarget[] = [];
  let targetId = 1;
  for (let r = 0; r < rowCount; r++) {
    for (let c = 0; c < options.length; c++) {
      const center = blockTargetMm(block, 1 + c, r, g);
      targets.push({
        targetId: targetId++,
        gridPosition: { row: r + 1, col: c + 1 },
        value: options[c],
        centerRelative: mmToPct(center.xMm, center.yMm, g),
      });
    }
  }
  return targets;
}

export function mappingFromGeometry(blocks: StudioBlock[], g: SheetGeometry = DEFAULT_GEOMETRY): MappingDocument {
  const tl = fiducialRect("TL", g);
  const dataBlocks: MappingBlock[] = blocks.map((block) => {
    const bounds = blockBoundsMm(block, g);
    const size = sizeToPct(bounds.widthMm, bounds.heightMm, g);
    const origin = mmToPct(bounds.xMm, bounds.yMm, g);
    const isMcq = block.blockType === "GRID_MCQ";
    return {
      blockId: block.blockId,
      dbColumnBinding: block.dbColumnBinding,
      blockType: block.blockType,
      label: block.label,
      ...(block.labelFont ? { labelFont: block.labelFont } : {}),
      ...(block.labelSizeMm !== undefined ? { labelSizeMm: block.labelSizeMm } : {}),
      ...(block.labelStyle ? { labelStyle: block.labelStyle } : {}),
      ...(block.labelAlign ? { labelAlign: block.labelAlign } : {}),
      ...(block.presentation ? { presentation: block.presentation } : {}),
      ...(block.offsetXMm !== undefined ? { offsetXMm: block.offsetXMm } : {}),
      ...(block.offsetYMm !== undefined ? { offsetYMm: block.offsetYMm } : {}),
      ...(isMcq ? { options: block.options || "ABCD" } : {}),
      ...(isGroupedDate(block) ? { dateGrouped: true } : {}),
      dimensions: {
        rows: block.rows,
        cols: isMcq ? (block.options || "ABCD").length : block.cols,
        isColumnMajor: !isMcq,
      },
      boundsRelative: {
        xPct: origin.xPct,
        yPct: origin.yPct,
        widthPct: size.widthPct,
        heightPct: size.heightPct,
      },
      targets:
        block.blockType === "GRID_MCQ"
          ? mcqTargets(block, g)
          : block.blockType === "GRID_NAME"
            ? nameTargets(block, g)
            : digitTargets(block, g),
    };
  });
  return {
    documentMetadata: {
      pageSize: { widthMm: g.pageWidthMm, heightMm: g.pageHeightMm },
      referenceAnchorTopLeft: mmToPct(tl.xMm, tl.yMm, g),
      grid: {
        cellMm: g.cellMm,
        cellWidthMm: columnWidth(g),
        cellHeightMm: rowHeight(g),
        originXMm: gridOrigin(g).xMm,
        originYMm: gridOrigin(g).yMm,
        columns: g.gridCols,
        rows: g.gridRows,
        bubbleDiameterMm: g.bubbleDiameterMm,
      },
    },
    dataBlocks,
  };
}

export function mappingFromDom(
  pageEl: Element,
  blocks: StudioBlock[],
  g: SheetGeometry = DEFAULT_GEOMETRY,
): MappingDocument {
  const page = pageEl.getBoundingClientRect();
  const width = Math.max(page.width, 1);
  const height = Math.max(page.height, 1);
  const toPct = (rect: DOMRect) => ({
    xPct: ((rect.left + rect.width / 2 - page.left) / width) * 100,
    yPct: ((rect.top + rect.height / 2 - page.top) / height) * 100,
  });
  const base = mappingFromGeometry(blocks, g);
  const tl = pageEl.querySelector("[data-fiducial='TL']")?.getBoundingClientRect();
  if (tl) {
    base.documentMetadata.referenceAnchorTopLeft = {
      xPct: ((tl.left - page.left) / width) * 100,
      yPct: ((tl.top - page.top) / height) * 100,
    };
  }
  base.dataBlocks = base.dataBlocks.map((block) => {
    const group = pageEl.querySelector(`[data-block-id="${CSS.escape(block.blockId)}"]`);
    // The group also contains labels above/left of its cells. Export the cell
    // rectangle so importing the mapping does not move the block up a row.
    const box = group?.querySelector(".omr-block-hit")?.getBoundingClientRect();
    if (box) {
      block.boundsRelative = {
        xPct: ((box.left - page.left) / width) * 100,
        yPct: ((box.top - page.top) / height) * 100,
        widthPct: (box.width / width) * 100,
        heightPct: (box.height / height) * 100,
      };
    }
    block.targets = block.targets.map((target) => {
      const el = pageEl.querySelector(
        `[data-block-id="${CSS.escape(block.blockId)}"] [data-target-id="${target.targetId}"]`,
      );
      // Measure the bubble outline, not the group containing its printed text.
      const circle = el?.matches("circle") ? el : el?.querySelector("circle");
      const rect = circle?.getBoundingClientRect();
      if (rect) target.centerRelative = toPct(rect);
      return target;
    });
    return block;
  });
  return base;
}
