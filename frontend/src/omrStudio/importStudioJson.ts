import { cloneGeometry, mmToCell, type SheetGeometry } from "./geometry";
import { DATE_DIGIT_COUNT, defaultConfig, isBlockOffset, isMcqOptionLabels, type StudioBlock, type StudioConfig } from "./layoutEngine";
import { hydrateStudioState, type StudioDefault } from "./studioDefaults";
import type { MappingDocument } from "./exportMapping";
import { isStudioFont, isStudioTextAlignment, isStudioTextSize, isStudioTextStyle } from "./typography";

export const STUDIO_JSON_KIND = "gyana-omr-studio";

export type StudioExportDocument = {
  kind: typeof STUDIO_JSON_KIND;
  version: 1;
  config: StudioConfig;
  geometry: SheetGeometry;
  blocks: StudioBlock[];
  mapping: MappingDocument;
};

const VALID_TYPES = new Set(["GRID_MCQ", "GRID_DIGIT", "GRID_DATE", "GRID_NAME"]);

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

function geometryFromMapping(mapping: MappingDocument): SheetGeometry {
  const geo = cloneGeometry();
  const page = mapping.documentMetadata?.pageSize;
  const grid = mapping.documentMetadata?.grid;
  if (page?.widthMm) geo.pageWidthMm = Number(page.widthMm);
  if (page?.heightMm) geo.pageHeightMm = Number(page.heightMm);
  if (grid?.cellMm) geo.cellMm = Number(grid.cellMm);
  if (grid?.cellWidthMm != null) geo.cellWidthMm = Number(grid.cellWidthMm);
  if (grid?.cellHeightMm != null) geo.cellHeightMm = Number(grid.cellHeightMm);
  if (grid?.originXMm != null) geo.gridOriginXMm = Number(grid.originXMm);
  if (grid?.originYMm != null) geo.gridOriginYMm = Number(grid.originYMm);
  if (grid?.columns) geo.gridCols = Number(grid.columns);
  if (grid?.rows) geo.gridRows = Number(grid.rows);
  if (grid?.bubbleDiameterMm) geo.bubbleDiameterMm = Number(grid.bubbleDiameterMm);
  return geo;
}

function readOptionLabels(value: unknown): string | undefined {
  const labels = (typeof value === "string" ? value : Array.isArray(value) ? value.join("") : "").trim().toUpperCase();
  return isMcqOptionLabels(labels) ? labels : undefined;
}

function optionsFromTargets(item: MappingDocument["dataBlocks"][number], optionCount?: number): string | undefined {
  if (!Array.isArray(item.targets)) return undefined;
  const byColumn = new Map<number, string>();
  for (const target of item.targets) {
    const column = target?.gridPosition?.col;
    const label = String(target?.value ?? "").trim().toUpperCase();
    if (!Number.isInteger(column) || !/^[A-F1-4]$/.test(label)) continue;
    if (byColumn.has(column) && byColumn.get(column) !== label) return undefined;
    byColumn.set(column, label);
  }
  const columns = [...byColumn.keys()].sort((a, b) => a - b);
  if (optionCount !== undefined && columns.length !== optionCount) return undefined;
  if (columns.some((column, i) => column !== columns[0] + i)) return undefined;
  return readOptionLabels(columns.map((column) => byColumn.get(column)).join(""));
}

function blocksFromMapping(mapping: MappingDocument, geometry: SheetGeometry, defaultOptions?: string): StudioBlock[] {
  const pageW = geometry.pageWidthMm;
  const pageH = geometry.pageHeightMm;
  let nextQ = 1;
  return (mapping.dataBlocks || []).map((item, index) => {
    const metadata = asRecord(item);
    const bounds = item.boundsRelative || { xPct: 0, yPct: 0, widthPct: 0, heightPct: 0 };
    const { offsetXMm, offsetYMm } = item;
    if ((offsetXMm !== undefined && (!isBlockOffset(offsetXMm) || Math.abs(offsetXMm) > pageW))
        || (offsetYMm !== undefined && (!isBlockOffset(offsetYMm) || Math.abs(offsetYMm) > pageH))) {
      throw new Error("Block offsets must be finite and within the page dimensions.");
    }
    const x = (bounds.xPct / 100) * pageW - (offsetXMm ?? 0);
    const y = (bounds.yPct / 100) * pageH - (offsetYMm ?? 0);
    const origin = mmToCell(x, y, geometry);
    const size = mmToCell(
      x + (bounds.widthPct / 100) * pageW,
      y + (bounds.heightPct / 100) * pageH,
      geometry,
    );
    const col0 = Math.max(0, Math.round(origin.col));
    const row0 = Math.max(0, Math.round(origin.row));
    let cols = Math.max(1, Math.round(size.col - origin.col) || Number(item.dimensions?.cols) || 1);
    let rows = Math.max(1, Math.round(size.row - origin.row) || Number(item.dimensions?.rows) || 1);
    rows = Math.max(1, Number(item.dimensions?.rows) || rows);
    const dimCols = Number(item.dimensions?.cols) || cols;
    const blockType = VALID_TYPES.has(item.blockType) ? item.blockType : "GRID_DIGIT";
    const dateGrouped = blockType === "GRID_DATE" && item.dateGrouped === true;
    const blockId = item.blockId || `block_${index + 1}`;
    let options: string | undefined;
    let startQ: number | undefined;
    let endQ: number | undefined;
    let dbColumnBinding = item.dbColumnBinding || "";
    if (blockType === "GRID_MCQ") {
      const dimOptionCount = Number(item.dimensions?.cols);
      const optionCount = Number.isInteger(dimOptionCount) && dimOptionCount > 0 ? dimOptionCount : undefined;
      const boundedCount = Math.round(size.col - origin.col) - 1;
      const explicit = [item.options, metadata?.optionSet, metadata?.optionLabels, metadata?.optionHeaders, metadata?.headers]
        .map(readOptionLabels)
        .find((labels) => labels && (optionCount === undefined || labels.length === optionCount));
      options = explicit
        ?? optionsFromTargets(item, optionCount)
        ?? (defaultOptions && (optionCount === undefined || defaultOptions.length === optionCount) ? defaultOptions : undefined)
        ?? "ABCDEF".slice(0, Math.min(6, optionCount ?? (boundedCount > 0 ? boundedCount : 4)));
      cols = 1 + options.length;
      startQ = nextQ;
      endQ = nextQ + rows - 1;
      nextQ = endQ + 1;
      if (!dbColumnBinding) dbColumnBinding = `student_responses.q_${String(startQ).padStart(2, "0")}_to_${String(endQ).padStart(2, "0")}`;
    } else {
      cols = dateGrouped ? Number(item.dimensions?.cols) || DATE_DIGIT_COUNT : Math.max(1, dimCols);
    }
    return {
      id: blockId,
      blockId,
      dbColumnBinding,
      blockType,
      ...(dateGrouped ? { dateGrouped } : {}),
      label: typeof metadata?.label === "string" ? metadata.label : blockId.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase()),
      ...(isStudioFont(metadata?.labelFont) ? { labelFont: metadata.labelFont } : {}),
      ...(isStudioTextSize(metadata?.labelSizeMm) ? { labelSizeMm: metadata.labelSizeMm } : {}),
      ...(isStudioTextStyle(metadata?.labelStyle) ? { labelStyle: metadata.labelStyle } : {}),
      ...(isStudioTextAlignment(item.labelAlign) ? { labelAlign: item.labelAlign } : {}),
      presentation: item.presentation,
      ...(offsetXMm !== undefined ? { offsetXMm } : {}),
      ...(offsetYMm !== undefined ? { offsetYMm } : {}),
      col0,
      row0,
      cols,
      rows,
      options,
      startQ,
      endQ,
    };
  });
}

export function parseStudioImportJson(raw: unknown): StudioDefault {
  const root = asRecord(raw);
  if (!root) throw new Error("OMR JSON must be an object");
  const data = asRecord(root.layout) || root;
  const mapping = (asRecord(data.mapping) ||
    (data.documentMetadata && data.dataBlocks ? data : null)) as MappingDocument | null;

  const mappingRaw = asRecord(mapping);
  const meta = asRecord(mapping?.documentMetadata);
  const configRaw = {
    ...(asRecord(mappingRaw?.config) || asRecord(mappingRaw?.studio_config)),
    ...(asRecord(data.config) || asRecord(data.studio_config)),
  };
  const defaultOptions = [
    configRaw.optionSet, data.options, configRaw.options, data.optionSet,
    mappingRaw?.optionSet, mappingRaw?.options, meta?.optionSet, meta?.options,
  ].map(readOptionLabels).find((labels) => labels !== undefined);
  if (defaultOptions) configRaw.optionSet = defaultOptions;
  const geometryRaw = asRecord(data.geometry) || asRecord(data.studio_geometry);
  let blocks = Array.isArray(data.blocks)
    ? (data.blocks as StudioBlock[])
    : Array.isArray(data.studio_blocks)
      ? (data.studio_blocks as StudioBlock[])
      : [];

  if (!blocks.length) {
    if (!mapping?.dataBlocks?.length) {
      throw new Error("Unrecognized OMR JSON. Export from OMR Studio or include config, geometry, and blocks.");
    }
    const geometry = geometryRaw ? ({ ...cloneGeometry(), ...geometryRaw } as SheetGeometry) : geometryFromMapping(mapping);
    blocks = blocksFromMapping(mapping, geometry, defaultOptions);
    const mcq = blocks.filter((b) => b.blockType === "GRID_MCQ");
    const title = String(configRaw.title || data.name || "Imported OMR");
    const config = {
      ...configRaw,
      title,
      questionCount: mcq.length ? Math.max(10, Math.max(...mcq.map((b) => Number(b.endQ) || 0))) : defaultConfig().questionCount,
      questionColumns: mcq.length ? Math.min(6, mcq.length) : defaultConfig().questionColumns,
    };
    return hydrateStudioState(config, geometry, blocks);
  }
  return hydrateStudioState(configRaw, geometryRaw, blocks);
}

export function buildStudioExportJson(
  config: StudioConfig,
  geometry: SheetGeometry,
  blocks: StudioBlock[],
  mapping: MappingDocument,
): StudioExportDocument {
  return { kind: STUDIO_JSON_KIND, version: 1, config, geometry, blocks, mapping };
}
