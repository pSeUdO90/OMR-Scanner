/** Physical A4 OMR geometry. 1 SVG unit = 1 millimetre. */

export type SheetGeometry = {
  pageWidthMm: number;
  pageHeightMm: number;
  cellMm: number;
  cellWidthMm?: number;
  cellHeightMm?: number;
  gridCols: number;
  gridRows: number;
  gridOriginXMm?: number;
  gridOriginYMm?: number;
  bubbleDiameterMm: number;
  bubbleGapMm: number;
  fiducialMm: number;
  fiducialInsetMm: number;
  fiducialKeepoutMm: number;
  timingWidthMm: number;
  timingHeightMm: number;
  syncTimingToBubbleRows: boolean;
  extraTimingRows: number;
  marginTopMm: number;
  marginRightMm: number;
  marginBottomMm: number;
  marginLeftMm: number;
  contentCol0: number;
  contentCol1: number;
  contentRow0: number;
  contentRow1: number;
};

export const DEFAULT_GEOMETRY: SheetGeometry = {
  pageWidthMm: 210,
  pageHeightMm: 297,
  cellMm: 6.5,
  gridCols: 32,
  gridRows: 45,
  bubbleDiameterMm: 4.5,
  bubbleGapMm: 1,
  fiducialMm: 8,
  fiducialInsetMm: 5,
  fiducialKeepoutMm: 5,
  timingWidthMm: 5,
  timingHeightMm: 2.5,
  syncTimingToBubbleRows: true,
  extraTimingRows: 0,
  marginTopMm: 8,
  marginRightMm: 8,
  marginBottomMm: 8,
  marginLeftMm: 8,
  contentCol0: 3,
  contentCol1: 28,
  contentRow0: 3,
  contentRow1: 41,
};

export function cloneGeometry(g: SheetGeometry = DEFAULT_GEOMETRY): SheetGeometry {
  return { ...g };
}

export const PAGE_WIDTH_MM = 210;
export const PAGE_HEIGHT_MM = 297;
export const CELL_MM = 6.5;
export const GRID_COLS = 32;
export const GRID_ROWS = 45;
export const BUBBLE_DIAMETER_MM = 4.5;
export const BUBBLE_RADIUS_MM = BUBBLE_DIAMETER_MM / 2;
export const BUBBLE_CELL_MARGIN_MM = (CELL_MM - BUBBLE_DIAMETER_MM) / 2;
export const FIDUCIAL_MM = 8;
export const FIDUCIAL_INSET_MM = 5;
export const FIDUCIAL_KEEPOUT_MM = 5;
export const TIMING_WIDTH_MM = 5;
export const TIMING_HEIGHT_MM = 2.5;
export const SAFETY_BUFFER_MM = 12;
export const BUBBLE_STROKE_PT = 0.75;

export const GRID_WIDTH_MM = GRID_COLS * CELL_MM;
export const GRID_HEIGHT_MM = GRID_ROWS * CELL_MM;
export const GRID_ORIGIN_X_MM = (PAGE_WIDTH_MM - GRID_WIDTH_MM) / 2;
export const GRID_ORIGIN_Y_MM = (PAGE_HEIGHT_MM - GRID_HEIGHT_MM) / 2;

export const CONTENT_COL0 = DEFAULT_GEOMETRY.contentCol0;
export const CONTENT_COL1 = DEFAULT_GEOMETRY.contentCol1;
export const CONTENT_ROW0 = DEFAULT_GEOMETRY.contentRow0;
export const CONTENT_ROW1 = DEFAULT_GEOMETRY.contentRow1;

export type PointMm = { xMm: number; yMm: number };

// Older saved layouts have one square cell size. Do not change them on load.
export const columnWidth = (g: SheetGeometry) => g.cellWidthMm ?? g.cellMm;
export const rowHeight = (g: SheetGeometry) => g.cellHeightMm ?? g.cellMm;

export function updateGeometrySpacing(current: SheetGeometry, patch: Partial<SheetGeometry>, keepGap = true): SheetGeometry {
  const next = { ...current, ...patch };
  let width = patch.cellWidthMm ?? columnWidth(current);
  let height = patch.cellHeightMm ?? rowHeight(current);
  if (patch.cellMm != null) width = height = patch.cellMm;
  if (patch.bubbleGapMm != null) {
    width = height = next.bubbleDiameterMm + patch.bubbleGapMm;
  } else if (patch.bubbleDiameterMm != null && keepGap) {
    const change = patch.bubbleDiameterMm - current.bubbleDiameterMm;
    width += change;
    height += change;
  }
  width = Math.round(width * 1e6) / 1e6;
  height = Math.round(height * 1e6) / 1e6;
  return { ...next, cellWidthMm: width, cellHeightMm: height, cellMm: Math.min(width, height) };
}

/** Where a run of `usedMm` sits: centred in the margins, or on the page if too wide.
 *
 * Pinning it to the near margin instead is what pushed the default 208 mm grid
 * 6 mm off the right edge of the paper, where a printer drops it.
 */
function centredStart(usedMm: number, pageMm: number, startMarginMm: number, endMarginMm: number) {
  const innerMm = Math.max(0, pageMm - startMarginMm - endMarginMm);
  if (usedMm <= innerMm) return startMarginMm + (innerMm - usedMm) / 2;
  return (pageMm - usedMm) / 2;
}

export function gridOrigin(g: SheetGeometry) {
  return {
    xMm: g.gridOriginXMm ?? centredStart(g.gridCols * columnWidth(g), g.pageWidthMm, g.marginLeftMm ?? 0, g.marginRightMm ?? 0),
    yMm: g.gridOriginYMm ?? centredStart(g.gridRows * rowHeight(g), g.pageHeightMm, g.marginTopMm ?? 0, g.marginBottomMm ?? 0),
  };
}

const precisionMm = (value: number) => Math.round(value * 1e6) / 1e6;
export type GridResizeAnchor = "start" | "center" | "end";

export function gridBounds(g: SheetGeometry) {
  const start = gridOrigin(g);
  const widthMm = g.gridCols * columnWidth(g), heightMm = g.gridRows * rowHeight(g);
  return { ...start, widthMm, heightMm, endXMm: start.xMm + widthMm, endYMm: start.yMm + heightMm };
}

/** Move the entire grid, preserving cell sizes and every block's cell positions. */
export function moveGridTo(g: SheetGeometry, xMm: number, yMm: number): SheetGeometry {
  return { ...g, gridOriginXMm: precisionMm(xMm), gridOriginYMm: precisionMm(yMm) };
}

/** Set the far edge without moving the start or changing the row/column count. */
export function setGridEnd(g: SheetGeometry, axis: "x" | "y", endMm: number): SheetGeometry {
  const start = gridOrigin(g);
  const patch = axis === "x" ? { cellWidthMm: (endMm-start.xMm)/g.gridCols } : { cellHeightMm: (endMm-start.yMm)/g.gridRows };
  return updateGeometrySpacing(moveGridTo(g, start.xMm, start.yMm), patch, false);
}

/** Keep the chosen edge fixed when rows or columns are added/removed. */
export function resizeGrid(g: SheetGeometry, counts: { gridCols?: number; gridRows?: number }, anchor: GridResizeAnchor): SheetGeometry {
  const before = gridBounds(g), next = { ...g, ...counts };
  const fraction = anchor === "start" ? 0 : anchor === "end" ? 1 : .5;
  return moveGridTo(next, before.xMm + (g.gridCols-next.gridCols)*columnWidth(g)*fraction,
    before.yMm + (g.gridRows-next.gridRows)*rowHeight(g)*fraction);
}

export function centerGrid(g: SheetGeometry): SheetGeometry {
  const { gridOriginXMm: _x, gridOriginYMm: _y, ...automatic } = g;
  return automatic;
}

export function cellOrigin(col: number, row: number, g: SheetGeometry = DEFAULT_GEOMETRY): PointMm {
  const origin = gridOrigin(g);
  return {
    xMm: origin.xMm + col * columnWidth(g),
    yMm: origin.yMm + row * rowHeight(g),
  };
}

export function mmToCell(xMm: number, yMm: number, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const origin = gridOrigin(g);
  return {
    col: (xMm - origin.xMm) / columnWidth(g),
    row: (yMm - origin.yMm) / rowHeight(g),
  };
}

export function cellCenter(col: number, row: number, g: SheetGeometry = DEFAULT_GEOMETRY): PointMm {
  const origin = cellOrigin(col, row, g);
  return { xMm: origin.xMm + columnWidth(g) / 2, yMm: origin.yMm + rowHeight(g) / 2 };
}

export function mmToPct(xMm: number, yMm: number, g: SheetGeometry = DEFAULT_GEOMETRY) {
  return {
    xPct: (xMm / g.pageWidthMm) * 100,
    yPct: (yMm / g.pageHeightMm) * 100,
  };
}

export function sizeToPct(widthMm: number, heightMm: number, g: SheetGeometry = DEFAULT_GEOMETRY) {
  return {
    widthPct: (widthMm / g.pageWidthMm) * 100,
    heightPct: (heightMm / g.pageHeightMm) * 100,
  };
}

export type FiducialId = "TL" | "TR" | "BL" | "BR";

export function fiducialRect(id: FiducialId, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const x = id === "TL" || id === "BL" ? g.fiducialInsetMm : g.pageWidthMm - g.fiducialInsetMm - g.fiducialMm;
  const y = id === "TL" || id === "TR" ? g.fiducialInsetMm : g.pageHeightMm - g.fiducialInsetMm - g.fiducialMm;
  return { xMm: x, yMm: y, widthMm: g.fiducialMm, heightMm: g.fiducialMm };
}

export function fiducialKeepout(id: FiducialId, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const box = fiducialRect(id, g);
  return {
    x0: box.xMm - g.fiducialKeepoutMm,
    y0: box.yMm - g.fiducialKeepoutMm,
    x1: box.xMm + box.widthMm + g.fiducialKeepoutMm,
    y1: box.yMm + box.heightMm + g.fiducialKeepoutMm,
  };
}

export function timingMark(side: "left" | "right", row: number, g: SheetGeometry = DEFAULT_GEOMETRY) {
  const center = cellCenter(side === "left" ? 0 : g.gridCols - 1, row, g);
  const xMm = side === "left" ? g.fiducialInsetMm : g.pageWidthMm - g.fiducialInsetMm - g.timingWidthMm;
  return {
    xMm,
    yMm: center.yMm - g.timingHeightMm / 2,
    widthMm: g.timingWidthMm,
    heightMm: g.timingHeightMm,
  };
}

function rectsOverlap(
  a: { x0: number; y0: number; x1: number; y1: number },
  b: { xMm: number; yMm: number; widthMm: number; heightMm: number },
) {
  return !(
    b.xMm + b.widthMm < a.x0 ||
    b.xMm > a.x1 ||
    b.yMm + b.heightMm < a.y0 ||
    b.yMm > a.y1
  );
}

export function timingRowsFromKeepout(g: SheetGeometry = DEFAULT_GEOMETRY): number[] {
  const keepouts = (["TL", "TR", "BL", "BR"] as FiducialId[]).map((id) => fiducialKeepout(id, g));
  const rows: number[] = [];
  for (let row = 0; row < g.gridRows; row++) {
    const left = timingMark("left", row, g);
    const blocked = keepouts.some((zone) => rectsOverlap(zone, left));
    if (!blocked) rows.push(row);
  }
  return rows;
}

export function timingRows(
  g: SheetGeometry = DEFAULT_GEOMETRY,
  bubbleRows?: number[],
): number[] {
  if (g.syncTimingToBubbleRows && bubbleRows && bubbleRows.length) {
    const unique = [...new Set(bubbleRows)].filter((r) => r >= 0 && r < g.gridRows).sort((a, b) => a - b);
    const extra = Math.max(0, Math.round(g.extraTimingRows));
    const last = unique[unique.length - 1] ?? 0;
    const extras = Array.from({ length: extra }, (_, i) => last + i + 1).filter((r) => r < g.gridRows);
    return [...unique, ...extras];
  }
  return timingRowsFromKeepout(g);
}
