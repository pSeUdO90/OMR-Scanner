export const STUDIO_FONTS = {
  sans: "Arial, Liberation Sans, DejaVu Sans, sans-serif",
  serif: "Times New Roman, Liberation Serif, DejaVu Serif, serif",
  mono: "Courier New, Liberation Mono, DejaVu Sans Mono, monospace",
  switzerland: '"Switzerland Condensed", "Switzerland", "Switzerland Family", "Switzerland Regular", Arial, Liberation Sans, sans-serif',
  georgia: "Georgia, Times New Roman, Liberation Serif, serif",
  verdana: "Verdana, DejaVu Sans, Arial, sans-serif",
  calibri: "Calibri, Carlito, Arial, Liberation Sans, sans-serif",
} as const;

export type StudioFont = keyof typeof STUDIO_FONTS;
export const STUDIO_FONT_NAMES: Record<StudioFont, string> = {
  sans: "Arial / Sans serif",
  serif: "Times New Roman / Serif",
  mono: "Courier New / Monospace",
  switzerland: "Switzerland Family",
  georgia: "Georgia",
  verdana: "Verdana",
  calibri: "Calibri",
};
export const STUDIO_TEXT_STYLES = {
  regular: "Regular",
  bold: "Bold",
  italic: "Italic",
  "bold-italic": "Bold Italic",
} as const;
export type StudioTextStyle = keyof typeof STUDIO_TEXT_STYLES;
export const STUDIO_TEXT_ALIGNMENTS = { left: "Left", center: "Center", right: "Right" } as const;
export type StudioTextAlignment = keyof typeof STUDIO_TEXT_ALIGNMENTS;

export type StudioTypography = {
  questionFont?: StudioFont;
  questionSizeMm?: number;
  questionStyle?: StudioTextStyle;
  questionNumberOffsetMm?: number;
  questionNumberDigits?: 2 | 3;
  labelFont?: StudioFont;
  labelSizeMm?: number;
  labelStyle?: StudioTextStyle;
  labelAlign?: StudioTextAlignment;
};

export const TYPOGRAPHY_MIN_MM = 0.8;
export const TYPOGRAPHY_MAX_MM = 8;
export const DEFAULT_QUESTION_SIZE_MM = 1.7;
export const DEFAULT_LABEL_SIZE_MM = 2.2;
export const MIN_QUESTION_OFFSET_MM = -2;
export const MAX_QUESTION_OFFSET_MM = 8;

export function isStudioFont(value: unknown): value is StudioFont {
  return typeof value === "string" && Object.hasOwn(STUDIO_FONTS, value);
}

export function isStudioTextStyle(value: unknown): value is StudioTextStyle {
  return typeof value === "string" && Object.hasOwn(STUDIO_TEXT_STYLES, value);
}

export function isStudioTextAlignment(value: unknown): value is StudioTextAlignment {
  return typeof value === "string" && Object.hasOwn(STUDIO_TEXT_ALIGNMENTS, value);
}

export function alignedStudioText(left: number, width: number, align: StudioTextAlignment) {
  return align === "right" ? { x: left + width, textAnchor: "end" as const }
    : align === "center" ? { x: left + width / 2, textAnchor: "middle" as const }
    : { x: left, textAnchor: "start" as const };
}

export function isQuestionOffset(value: unknown): value is number {
  return typeof value === "number" && value >= MIN_QUESTION_OFFSET_MM && value <= MAX_QUESTION_OFFSET_MM;
}

export function svgTextStyle(style?: StudioTextStyle) {
  if (!style) return {};
  return {
    fontWeight: style === "bold" || style === "bold-italic" ? 700 : 400,
    fontStyle: style === "italic" || style === "bold-italic" ? "italic" : "normal",
  };
}

export function isStudioTextSize(value: unknown): value is number {
  return typeof value === "number" && value >= TYPOGRAPHY_MIN_MM && value <= TYPOGRAPHY_MAX_MM;
}

export function normalizeStudioTypography(value: unknown): StudioTypography | undefined {
  if (!value || typeof value !== "object") return undefined;
  const { questionFont, questionSizeMm, questionStyle, questionNumberOffsetMm, questionNumberDigits, labelFont, labelSizeMm, labelStyle, labelAlign } =
    value as Record<string, unknown>;
  const typography: StudioTypography = {};
  if (isStudioFont(questionFont)) typography.questionFont = questionFont;
  if (isStudioTextSize(questionSizeMm)) typography.questionSizeMm = questionSizeMm;
  if (isStudioTextStyle(questionStyle)) typography.questionStyle = questionStyle;
  if (isQuestionOffset(questionNumberOffsetMm)) typography.questionNumberOffsetMm = questionNumberOffsetMm;
  if (questionNumberDigits === 2 || questionNumberDigits === 3) typography.questionNumberDigits = questionNumberDigits;
  if (isStudioFont(labelFont)) typography.labelFont = labelFont;
  if (isStudioTextSize(labelSizeMm)) typography.labelSizeMm = labelSizeMm;
  if (isStudioTextStyle(labelStyle)) typography.labelStyle = labelStyle;
  if (isStudioTextAlignment(labelAlign)) typography.labelAlign = labelAlign;
  return Object.keys(typography).length ? typography : undefined;
}

export function printedLabelSize(legacySizeMm: number, labelSizeMm?: number) {
  return legacySizeMm * ((labelSizeMm ?? DEFAULT_LABEL_SIZE_MM) / DEFAULT_LABEL_SIZE_MM);
}
