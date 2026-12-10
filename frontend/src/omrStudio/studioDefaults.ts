import { cloneGeometry, type SheetGeometry } from "./geometry";
import { defaultConfig, isBlockOffset, isMcqOptionLabels, isQuestionBlockGap, type StudioBlock, type StudioConfig } from "./layoutEngine";
import { DEFAULT_SHEET_DECORATIONS, normalizeBlockPresentation, normalizeSheetDecorations } from "./sheetDecorations";
import { isStudioFont, isStudioTextAlignment, isStudioTextSize, isStudioTextStyle, normalizeStudioTypography } from "./typography";

const STORAGE_KEY = "gyana.omrStudio.default";

export type StudioDefault = {
  config: StudioConfig;
  geometry: SheetGeometry;
  blocks: StudioBlock[];
};

export function loadStudioDefault(): StudioDefault | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw) as StudioDefault;
    if (!data?.config || !data?.geometry || !Array.isArray(data.blocks)) return null;
    return {
      config: { ...defaultConfig(), ...data.config },
      geometry: { ...cloneGeometry(), ...data.geometry },
      blocks: data.blocks,
    };
  } catch {
    return null;
  }
}

export function saveStudioDefault(value: StudioDefault) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(value));
}

export function hydrateStudioState(
  configRaw?: Record<string, unknown> | StudioConfig | null,
  geometryRaw?: Record<string, unknown> | SheetGeometry | null,
  blocksRaw?: StudioBlock[] | null,
): StudioDefault {
  const sourceBlocks = Array.isArray(blocksRaw) ? blocksRaw : [];
  const config = { ...defaultConfig(), ...(configRaw || {}) } as StudioConfig;
  config.questionCount = Number(config.questionCount);
  config.questionColumns = Number(config.questionColumns);
  if (!isQuestionBlockGap(config.questionBlockGapCells)) delete config.questionBlockGapCells;
  config.rollCols = Number(config.rollCols);
  config.subjectCols = Number(config.subjectCols);
  config.seriesCols = Number(config.seriesCols);
  config.optionSet = isMcqOptionLabels(configRaw?.optionSet)
    ? configRaw.optionSet
    : sourceBlocks.filter((block) => block?.blockType === "GRID_MCQ").map((block) => block.options).find(isMcqOptionLabels)
      ?? defaultConfig().optionSet;
  const typography = normalizeStudioTypography(config.typography);
  if (typography) config.typography = typography;
  else delete config.typography;
  const decorations = normalizeSheetDecorations(config.decorations);
  if (decorations) config.decorations = decorations;
  else delete config.decorations;
  const geometry = { ...cloneGeometry(), ...(geometryRaw || {}) } as SheetGeometry;
  for (const key of Object.keys(geometry) as (keyof SheetGeometry)[]) {
    if (typeof geometry[key] === "number" || typeof (geometryRaw as Record<string, unknown> | null)?.[key] === "number") {
      (geometry as unknown as Record<string, unknown>)[key as string] = Number(geometry[key]);
    }
  }
  const blocks = sourceBlocks.map((raw) => {
    const block = { ...raw };
    if (!isStudioFont(block.labelFont)) delete block.labelFont;
    if (!isStudioTextSize(block.labelSizeMm)) delete block.labelSizeMm;
    if (!isStudioTextStyle(block.labelStyle)) delete block.labelStyle;
    if (!isStudioTextAlignment(block.labelAlign)) delete block.labelAlign;
    const presentation = normalizeBlockPresentation(block.presentation);
    if (presentation) block.presentation = presentation;
    else delete block.presentation;
    if (!isBlockOffset(block.offsetXMm)) delete block.offsetXMm;
    if (!isBlockOffset(block.offsetYMm)) delete block.offsetYMm;
    if (block.blockType === "GRID_MCQ" && !block.options && block.cols === config.optionSet.length + 1) {
      block.options = config.optionSet;
    }
    return block;
  });
  return { config, geometry, blocks };
}

export function initialStudioState() {
  const saved = typeof localStorage !== "undefined" ? loadStudioDefault() : null;
  if (saved) return hydrateStudioState(saved.config, saved.geometry, saved.blocks);
  return hydrateStudioState({ decorations: DEFAULT_SHEET_DECORATIONS });
}
