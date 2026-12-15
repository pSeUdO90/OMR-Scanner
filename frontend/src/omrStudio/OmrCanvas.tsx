import { memo, PointerEvent, useCallback, useMemo, useRef } from "react";
import {
  BUBBLE_STROKE_PT,
  columnWidth,
  rowHeight,
  gridBounds,
  cellCenter,
  cellOrigin,
  fiducialKeepout,
  fiducialRect,
  mmToCell,
  timingMark,
  timingRows,
  type SheetGeometry,
} from "./geometry";
import { DATE_DIGIT_COUNT, DATE_GROUP_BOUNDARIES, blockWidthCells, bubbleRowsForBlocks, clampBlockOrigin, digitColumnOffset, type StudioBlock } from "./layoutEngine";
import { blockDecorationLayout, DIGIT_BOX_GAP_MM, DIGIT_BOX_STROKE, DIGIT_BOX_STROKE_MM, RESPONSE_DIVIDER_MM, RESPONSE_FRAME_STROKE_MM, RESPONSE_RULE_COLOR, digitBoxHeight, digitBoxWidth, isShadingTransparency, questionShadeRuns, studioFramePadding, studioShadingFill, type SheetDecorations } from "./sheetDecorations";
import { DEFAULT_QUESTION_SIZE_MM, alignedStudioText, printedLabelSize, STUDIO_FONTS, svgTextStyle, type StudioTypography } from "./typography";

const PT_TO_MM = 25.4 / 72;
const DEFAULT_HEADING_FONT = "Roboto, Arial, sans-serif";
const CORNER_MARKERS = ["TL", "TR", "BL", "BR"] as const;

function shadingPaint(decorations?: SheetDecorations) {
  const transparency = decorations?.shadingTransparencyPct;
  return {
    fill: studioShadingFill(decorations?.shadingColor),
    fillOpacity: isShadingTransparency(transparency) ? 1 - transparency / 100 : undefined,
  };
}

function clientToMm(svg: SVGSVGElement, clientX: number, clientY: number) {
  const ctm = svg.getScreenCTM();
  if (!ctm) return { xMm: 0, yMm: 0 };
  const pt = svg.createSVGPoint();
  pt.x = clientX;
  pt.y = clientY;
  const p = pt.matrixTransform(ctm.inverse());
  return { xMm: p.x, yMm: p.y };
}

export default function OmrCanvas({
  title,
  typography,
  decorations,
  blocks,
  selectedId,
  showGrid,
  showMarkerGuides = false,
  framePaddingByBlock,
  geometry,
  onSelect,
  onMove,
  moveWholeGrid = false,
  onMoveGrid,
}: {
  title: string;
  typography?: StudioTypography;
  decorations?: SheetDecorations;
  blocks: StudioBlock[];
  selectedId: string | null;
  showGrid: boolean;
  showMarkerGuides?: boolean;
  framePaddingByBlock?: ReturnType<typeof studioFramePadding>;
  geometry: SheetGeometry;
  onSelect: (id: string | null) => void;
  onMove: (id: string, col0: number, row0: number) => void;
  moveWholeGrid?: boolean;
  onMoveGrid?: (xMm: number, yMm: number) => void;
}) {
  const g = geometry;
  const stroke = BUBBLE_STROKE_PT * PT_TO_MM;
  const radius = g.bubbleDiameterMm / 2;
  const headingFont = typography?.labelFont ? STUDIO_FONTS[typography.labelFont] : DEFAULT_HEADING_FONT;
  const markerClearance = g.fiducialInsetMm + g.fiducialMm + g.fiducialKeepoutMm;
  const titleLeft = Math.max(g.marginLeftMm, markerClearance);
  const titleRight = g.pageWidthMm - Math.max(g.marginRightMm, markerClearance);
  const titlePosition = typography?.labelAlign && titleLeft < titleRight
    ? alignedStudioText(titleLeft, titleRight - titleLeft, typography.labelAlign)
    : { x: g.pageWidthMm / 2, textAnchor: "middle" as const };
  const rows = useMemo(() => timingRows(g, bubbleRowsForBlocks(blocks)), [g, blocks]);
  const framePadding = useMemo(
    () => framePaddingByBlock ?? studioFramePadding(blocks, g, typography, decorations),
    [framePaddingByBlock, blocks, g, typography, decorations],
  );
  const drag = useRef<{
    id: string;
    pointerId: number;
    offsetCol: number;
    offsetRow: number;
    moved: boolean;
  } | null>(null);

  const onPointerDown = useCallback(
    (event: PointerEvent<SVGGElement>, block: StudioBlock) => {
      const svg = event.currentTarget.ownerSVGElement;
      if (!svg || event.button !== 0) return;
      event.stopPropagation();
      event.preventDefault();
      event.currentTarget.focus({ preventScroll: true });
      const { xMm, yMm } = clientToMm(svg, event.clientX, event.clientY);
      const cell = mmToCell(xMm, yMm, g);
      drag.current = {
        id: block.id,
        pointerId: event.pointerId,
        offsetCol: cell.col - block.col0,
        offsetRow: cell.row - block.row0,
        moved: false,
      };
      event.currentTarget.setPointerCapture(event.pointerId);
      onSelect(block.id);
    },
    [g, onSelect],
  );

  const onPointerMove = useCallback(
    (event: PointerEvent<SVGGElement>, block: StudioBlock) => {
      const session = drag.current;
      if (!session || session.id !== block.id || session.pointerId !== event.pointerId) return;
      const svg = event.currentTarget.ownerSVGElement;
      if (!svg) return;
      const { xMm, yMm } = clientToMm(svg, event.clientX, event.clientY);
      const cell = mmToCell(xMm, yMm, g);
      const next = clampBlockOrigin(cell.col - session.offsetCol, cell.row - session.offsetRow, blockWidthCells(block), block.rows, g);
      if (next.col0 === block.col0 && next.row0 === block.row0) return;
      session.moved = true;
      onMove(block.id, next.col0, next.row0);
    },
    [g, onMove],
  );

  const endDrag = useCallback((event: PointerEvent<SVGGElement>) => {
    if (drag.current?.pointerId === event.pointerId) drag.current = null;
  }, []);

  return (
    <svg
      className="omr-a4-svg"
      viewBox={`0 0 ${g.pageWidthMm} ${g.pageHeightMm}`}
      width={`${g.pageWidthMm}mm`}
      height={`${g.pageHeightMm}mm`}
      xmlns="http://www.w3.org/2000/svg"
      data-omr-page="a4"
    >
      <rect x="0" y="0" width={g.pageWidthMm} height={g.pageHeightMm} fill="#ffffff" />
      {showMarkerGuides && <CornerMarkerGuides geometry={g} />}
      <Fiducials geometry={g} />
      <TimingMarks rows={rows} geometry={g} />
      {showGrid && <GridCells geometry={g} />}
      <text {...titlePosition} y={decorations?.digitBoxes ? 12 : 18} fontSize={printedLabelSize(4.2, typography?.labelSizeMm)} fontFamily={headingFont} {...svgTextStyle(typography?.labelStyle)} fill="#000">
        {title}
      </text>
      {!decorations?.digitBoxes && <text x={g.pageWidthMm / 2} y="23" textAnchor="middle" fontSize={printedLabelSize(2.4, typography?.labelSizeMm)} fontFamily={headingFont} {...svgTextStyle(typography?.labelStyle)} fill="#000">
        {g.pageWidthMm}×{g.pageHeightMm} mm · {columnWidth(g)} × {rowHeight(g)} mm grid · {g.bubbleDiameterMm} mm bubbles
      </text>}
      {blocks.map((block) => (
        <BlockGroup
          key={block.id}
          block={block}
          selected={selectedId === block.id}
          geometry={g}
          stroke={stroke}
          radius={radius}
          typography={typography}
          decorations={decorations}
          framePadLeft={framePadding.get(block.id)?.left ?? 0}
          framePadRight={framePadding.get(block.id)?.right ?? 0}
          framePadBottom={framePadding.get(block.id)?.bottom ?? 0}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onDragEnd={endDrag}
          onActivate={onSelect}
        />
      ))}
      {moveWholeGrid && onMoveGrid && <GridMover geometry={g} onMove={onMoveGrid} />}
    </svg>
  );
}

function GridMover({ geometry: g, onMove }: { geometry: SheetGeometry; onMove: (xMm: number, yMm: number) => void }) {
  const bounds = gridBounds(g);
  const session = useRef<{ pointerId: number; startX: number; startY: number; originX: number; originY: number } | null>(null);
  const move = (x: number, y: number) => onMove(
    Math.max(0,Math.min(x,Math.max(0,g.pageWidthMm-bounds.widthMm))),
    Math.max(0,Math.min(y,Math.max(0,g.pageHeightMm-bounds.heightMm))),
  );
  const end = (event: PointerEvent<SVGGElement>) => {
    if (session.current?.pointerId === event.pointerId) session.current = null;
  };
  return <g className="omr-grid-mover" role="button" tabIndex={0} aria-label="Move whole grid" onClick={e=>e.stopPropagation()}
    onPointerDown={event=>{
      if(event.button !== 0 || !event.currentTarget.ownerSVGElement)return;
      event.preventDefault();event.stopPropagation();
      const point=clientToMm(event.currentTarget.ownerSVGElement,event.clientX,event.clientY);
      session.current={pointerId:event.pointerId,startX:point.xMm,startY:point.yMm,originX:bounds.xMm,originY:bounds.yMm};
      event.currentTarget.focus();event.currentTarget.setPointerCapture(event.pointerId);
    }}
    onPointerMove={event=>{
      const drag=session.current,svg=event.currentTarget.ownerSVGElement;
      if(!drag || drag.pointerId !== event.pointerId || !svg)return;
      const point=clientToMm(svg,event.clientX,event.clientY);
      move(drag.originX+point.xMm-drag.startX,drag.originY+point.yMm-drag.startY);
    }}
    onPointerUp={end} onPointerCancel={end} onLostPointerCapture={()=>{session.current=null;}}
    onKeyDown={event=>{
      const directions:Record<string,[number,number]>={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
      const direction=directions[event.key];if(!direction)return;
      event.preventDefault();event.stopPropagation();const step=event.shiftKey ? 0.1 : 1;
      move(bounds.xMm+direction[0]*step,bounds.yMm+direction[1]*step);
    }}>
    <rect className="omr-grid-outline" x={bounds.xMm} y={bounds.yMm} width={bounds.widthMm} height={bounds.heightMm}
      fill="rgba(0,122,133,.035)" stroke="#007a85" strokeWidth=".5" strokeDasharray="2 1" />
    <text x={bounds.xMm+2} y={Math.max(4,bounds.yMm-1.2)} fill="#007a85" fontSize="2.5">Move whole grid</text>
  </g>;
}

/**
 * The sheet holds ~2,400 SVG nodes, so each layer is memoized separately:
 * editing a title or dragging one block then leaves the other layers alone.
 */
const Fiducials = memo(function Fiducials({ geometry: g }: { geometry: SheetGeometry }) {
  return (
    <>
      {CORNER_MARKERS.map((id) => {
        const box = fiducialRect(id, g);
        return (
          <rect
            key={id}
            data-fiducial={id}
            x={box.xMm}
            y={box.yMm}
            width={box.widthMm}
            height={box.heightMm}
            fill="#000000"
          />
        );
      })}
    </>
  );
});

const CornerMarkerGuides = memo(function CornerMarkerGuides({ geometry: g }: { geometry: SheetGeometry }) {
  const tl = fiducialRect("TL", g);
  const br = fiducialRect("BR", g);
  const left = tl.xMm + tl.widthMm / 2;
  const right = br.xMm + br.widthMm / 2;
  const top = tl.yMm + tl.heightMm / 2;
  const bottom = br.yMm + br.heightMm / 2;
  const alignment = [
    { key: "left", x1: left, y1: 0, x2: left, y2: g.pageHeightMm },
    { key: "right", x1: right, y1: 0, x2: right, y2: g.pageHeightMm },
    { key: "top", x1: 0, y1: top, x2: g.pageWidthMm, y2: top },
    { key: "bottom", x1: 0, y1: bottom, x2: g.pageWidthMm, y2: bottom },
  ];
  return (
    <g className="omr-marker-guides no-print" aria-hidden="true" pointerEvents="none">
      {alignment.map(({ key, ...line }) => <line key={key} data-corner-alignment={key} {...line}
        stroke="#007a85" strokeOpacity="0.5" strokeWidth="1" strokeDasharray="6 4" vectorEffect="non-scaling-stroke" />)}
      {CORNER_MARKERS.map((id) => {
        const { x0, y0, x1, y1 } = fiducialKeepout(id, g);
        return <rect key={id} data-corner-guide={id} x={x0} y={y0} width={x1 - x0} height={y1 - y0}
          fill="none" stroke="#007a85" strokeWidth="1.25" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />;
      })}
    </g>
  );
});

const TimingMarks = memo(
  function TimingMarks({ rows, geometry: g }: { rows: number[]; geometry: SheetGeometry }) {
    return (
      <>
        {rows.map((row) =>
          (["left", "right"] as const).map((side) => {
            const mark = timingMark(side, row, g);
            return (
              <rect
                key={`${side}-${row}`}
                className="omr-timing"
                x={mark.xMm}
                y={mark.yMm}
                width={mark.widthMm}
                height={mark.heightMm}
                fill="#000000"
              />
            );
          })
        )}
      </>
    );
  },
  (prev, next) =>
    prev.geometry === next.geometry &&
    prev.rows.length === next.rows.length &&
    prev.rows.every((row, i) => row === next.rows[i]),
);

const GridCells = memo(function GridCells({ geometry: g }: { geometry: SheetGeometry }) {
  return (
    <>
      {Array.from({ length: g.gridCols * g.gridRows }, (_, i) => {
        const col = i % g.gridCols;
        const row = Math.floor(i / g.gridCols);
        const origin = cellOrigin(col, row, g);
        return (
          <rect
            key={`g-${col}-${row}`}
            className="omr-grid-cell"
            x={origin.xMm}
            y={origin.yMm}
            width={columnWidth(g)}
            height={rowHeight(g)}
            fill="none"
            stroke="#10BBC3"
            strokeWidth="0.12"
          />
        );
      })}
    </>
  );
});

type BubbleProps = {
  block: StudioBlock;
  geometry: SheetGeometry;
  stroke: number;
  radius: number;
  typography?: StudioTypography;
  decorations?: SheetDecorations;
};

type BlockBodyProps = BubbleProps & { design: ReturnType<typeof blockDecorationLayout> };

const BlockGroup = memo(function BlockGroup({
  block,
  selected,
  geometry: g,
  stroke,
  radius,
  typography,
  decorations,
  framePadLeft,
  framePadRight,
  framePadBottom,
  onPointerDown,
  onPointerMove,
  onDragEnd,
  onActivate,
}: BubbleProps & {
  selected: boolean;
  framePadLeft: number;
  framePadRight: number;
  framePadBottom: number;
  onPointerDown: (event: PointerEvent<SVGGElement>, block: StudioBlock) => void;
  onPointerMove: (event: PointerEvent<SVGGElement>, block: StudioBlock) => void;
  onDragEnd: (event: PointerEvent<SVGGElement>) => void;
  onActivate: (id: string) => void;
}) {
  const origin = cellOrigin(block.col0, block.row0, g);
  const design = blockDecorationLayout(block, g, typography, decorations);
  const { right: width, bottom, left, top, primaryRule, answerFrameTop, answerHeaderRule, answerDividerTop } = design;
  const frameLeft = left - framePadLeft;
  const frameRight = width + framePadRight;
  const frameWidth = frameRight - frameLeft;
  const frameBottom = bottom + framePadBottom;
  const headingAlign = block.labelAlign ?? typography?.labelAlign ?? (design.frame ? "center" : undefined);
  const headingPosition = headingAlign ? alignedStudioText(origin.xMm + left, width - left, headingAlign) : { x: origin.xMm };
  const labelFont = block.labelFont ?? typography?.labelFont;
  const isAnswer = block.blockType === "GRID_MCQ";
  const answerHeaderBottom = isAnswer && design.frame ? answerHeaderRule ?? primaryRule : null;
  const tint = shadingPaint(decorations);
  const handleDown = useCallback(
    (event: PointerEvent<SVGGElement>) => onPointerDown(event, block),
    [onPointerDown, block],
  );
  const handleMove = useCallback(
    (event: PointerEvent<SVGGElement>) => onPointerMove(event, block),
    [onPointerMove, block],
  );
  return (
    <g
      data-block-id={block.blockId}
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      aria-label={`Edit ${block.label || block.blockId || "block"}`}
      transform={block.offsetXMm || block.offsetYMm ? `translate(${block.offsetXMm ?? 0} ${block.offsetYMm ?? 0})` : undefined}
      className={selected ? "omr-block selected" : "omr-block"}
      onPointerDown={handleDown}
      onPointerMove={handleMove}
      onPointerUp={onDragEnd}
      onPointerCancel={onDragEnd}
      onClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        event.stopPropagation();
        onActivate(block.id);
      }}
    >
      <rect
        x={origin.xMm}
        y={origin.yMm}
        width={width}
        height={block.rows * rowHeight(g)}
        fill={selected ? "rgba(16,187,195,0.08)" : "transparent"}
        stroke={selected ? "#10BBC3" : "none"}
        strokeWidth="0.35"
        className="omr-block-hit"
      />
      {design.frame && !isAnswer && <g transform={`translate(${origin.xMm} ${origin.yMm})`} pointerEvents="none">
        {primaryRule !== null && <rect x={frameLeft} y={top} width={frameWidth} height={primaryRule - top}
          {...tint} />}
        <rect data-block-frame="" x={frameLeft} y={top} width={frameWidth} height={frameBottom - top}
          fill="none" stroke={DIGIT_BOX_STROKE} strokeWidth={DIGIT_BOX_STROKE_MM} />
        {primaryRule !== null && <line x1={frameLeft} x2={frameRight} y1={primaryRule} y2={primaryRule}
          stroke={DIGIT_BOX_STROKE} strokeWidth={DIGIT_BOX_STROKE_MM} />}
      </g>}
      {answerHeaderBottom !== null && <rect data-answer-header-band="" x={origin.xMm + frameLeft} y={origin.yMm + answerFrameTop}
        width={frameWidth} height={answerHeaderBottom - answerFrameTop} {...tint} />}
      {design.showHeading && <text
        data-block-heading=""
        {...headingPosition}
        y={origin.yMm + design.headingY}
        fontSize={design.headingSize}
        fontFamily={labelFont ? STUDIO_FONTS[labelFont] : DEFAULT_HEADING_FONT}
        {...svgTextStyle(block.labelStyle ?? typography?.labelStyle)}
        fill="#000"
      >
        {block.label}
      </text>}
      {block.blockType === "GRID_MCQ" ? (
        <McqBubbles block={block} stroke={stroke} radius={radius} geometry={g} typography={typography}
          decorations={decorations} design={design} frameLeft={frameLeft} frameRight={frameRight} framePadBottom={framePadBottom} />
      ) : block.blockType === "GRID_NAME" ? (
        <NameBubbles block={block} stroke={stroke} radius={radius} geometry={g} typography={typography} design={design} />
      ) : (
        <DigitBubbles block={block} stroke={stroke} radius={radius} geometry={g} typography={typography}
          decorations={decorations} design={design} framePadBottom={framePadBottom} />
      )}
      {isAnswer && <g transform={`translate(${origin.xMm} ${origin.yMm})`} pointerEvents="none" aria-hidden="true">
        {design.frame && <rect data-block-frame="" x={frameLeft} y={answerFrameTop} width={frameWidth} height={frameBottom - answerFrameTop}
          fill="none" stroke={RESPONSE_RULE_COLOR} strokeWidth={RESPONSE_FRAME_STROKE_MM} />}
        {design.frame && primaryRule !== null && <line x1={frameLeft} x2={frameRight} y1={primaryRule} y2={primaryRule}
          stroke={RESPONSE_RULE_COLOR} strokeWidth={RESPONSE_FRAME_STROKE_MM} />}
        {answerHeaderRule !== null && <line data-answer-header-rule="" x1={frameLeft} x2={frameRight} y1={answerHeaderRule} y2={answerHeaderRule}
          stroke={RESPONSE_RULE_COLOR} strokeWidth={RESPONSE_FRAME_STROKE_MM} />}
        {design.responseDivider && <rect data-response-divider="" x={design.dividerX - RESPONSE_DIVIDER_MM} y={answerDividerTop}
          width={RESPONSE_DIVIDER_MM} height={frameBottom - answerDividerTop} fill={RESPONSE_RULE_COLOR} />}
      </g>}
    </g>
  );
});

function BubbleWatermark({ xMm, yMm, radius, label }: { xMm: number; yMm: number; radius: number; label: string }) {
  return (
    <text data-option-watermark="" aria-hidden="true" pointerEvents="none"
      x={xMm} y={yMm + radius * 0.36} textAnchor="middle"
      fontFamily={STUDIO_FONTS.sans} fontSize={radius} fill="#b8b8b8">
      {label}
    </text>
  );
}

function DigitBubbles({
  block,
  stroke,
  radius,
  geometry: g,
  typography,
  decorations,
  design,
  framePadBottom,
}: BlockBodyProps & { framePadBottom: number }) {
  const dateHeaders = ["D", "D", "M", "M", "Y", "Y", "Y", "Y"];
  const family = typography?.labelFont ? STUDIO_FONTS[typography.labelFont] : undefined;
  const labelStyle = svgTextStyle(typography?.labelStyle);
  const { captionSize, boxes } = design;
  const originY = cellOrigin(block.col0, block.row0, g).yMm;
  const boxHeight = digitBoxHeight(g, decorations);
  const boxWidth = digitBoxWidth(g, decorations);
  const boxInset = (columnWidth(g) - boxWidth) / 2;
  const boxY = originY - DIGIT_BOX_GAP_MM - boxHeight;
  const captionY = originY + design.captionY;
  const tint = shadingPaint(decorations);
  const nodes = [];
  let targetId = 1;
  for (let col = 0; col < block.cols; col++) {
    const printedCol = block.col0 + digitColumnOffset(block, col);
    const header = cellCenter(printedCol, block.row0, g);
    const caption = block.blockType === "GRID_DATE" && col < dateHeaders.length ? dateHeaders[col] : String(col + 1);
    const columnX = cellOrigin(printedCol, block.row0, g).xMm;
    const shaded = decorations?.digitBands && col % 2 === 1;
    if (shaded) nodes.push(
      <rect key={`shade-${col}`} data-digit-band="" x={columnX + (design.frame ? DIGIT_BOX_STROKE_MM / 2 : 0)}
        y={originY} width={columnWidth(g) - (design.frame ? DIGIT_BOX_STROKE_MM : 0)}
        height={design.bottom + framePadBottom - (design.frame ? DIGIT_BOX_STROKE_MM / 2 : 0)} {...tint} />,
    );
    if (boxes) nodes.push(
      <rect key={`box-${col}`} data-digit-box="" x={columnX + boxInset} y={boxY} width={boxWidth} height={boxHeight}
        {...(shaded ? tint : { fill: "none" })} stroke={DIGIT_BOX_STROKE} strokeWidth={DIGIT_BOX_STROKE_MM} />,
    );
    if (design.hasCaptions) nodes.push(
      <text key={`h-${col}`} data-column-label="" x={header.xMm} y={captionY} textAnchor="middle" fontSize={captionSize} fontFamily={family} {...labelStyle} fill="#000">
        {caption}
      </text>
    );
    for (let row = 0; row < block.rows; row++) {
      const center = cellCenter(printedCol, block.row0 + row, g);
      const id = targetId++;
      nodes.push(
        <g key={`d-${col}-${row}`} data-target-id={id}>
          <circle cx={center.xMm} cy={center.yMm} r={radius} fill="none" stroke="#000000" strokeWidth={stroke} />
          {design.showWatermarks && <BubbleWatermark {...center} radius={radius} label={String(row % 10)} />}
        </g>
      );
    }
  }
  if (design.showColumns && block.blockType === "GRID_DATE" && block.cols === DATE_DIGIT_COUNT) {
    for (const boundary of DATE_GROUP_BOUNDARIES) {
      const left = digitColumnOffset(block, boundary - 1);
      const right = digitColumnOffset(block, boundary);
      const x = cellCenter(block.col0 + (left + right) / 2, block.row0, g).xMm;
      nodes.push(<text key={`date-sep-${boundary}`} data-column-label="" x={x} y={captionY} textAnchor="middle"
        fontSize={captionSize} fontFamily={family} {...labelStyle} fill="#000">/</text>);
    }
  }
  return <>{nodes}</>;
}

function NameBubbles({
  block,
  stroke,
  radius,
  geometry: g,
  typography,
  design,
}: BlockBodyProps) {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  const family = typography?.labelFont ? STUDIO_FONTS[typography.labelFont] : undefined;
  const labelStyle = svgTextStyle(typography?.labelStyle);
  const { captionSize } = design;
  const rowSize = printedLabelSize(1.7, typography?.labelSizeMm);
  const nodes = [];
  let targetId = 1;
  for (let col = 0; col < block.cols; col++) {
    const header = cellCenter(block.col0 + col, block.row0, g);
    if (design.showColumns) nodes.push(
      <text key={`nh-${col}`} data-column-label="" x={header.xMm} y={cellOrigin(block.col0, block.row0, g).yMm + design.captionY} textAnchor="middle" fontSize={captionSize} fontFamily={family} {...labelStyle} fill="#000">
        {col + 1}
      </text>
    );
    for (let row = 0; row < block.rows; row++) {
      const letter = letters[row % 26];
      const center = cellCenter(block.col0 + col, block.row0 + row, g);
      const id = targetId++;
      nodes.push(
        <g key={`n-${col}-${row}`} data-target-id={id}>
          {col === 0 && design.showRows && (
            <text data-row-label="" x={center.xMm - columnWidth(g) * 0.72} y={center.yMm + 0.7} fontSize={rowSize} fontFamily={family} {...labelStyle} fill="#000">
              {letter}
            </text>
          )}
          <circle cx={center.xMm} cy={center.yMm} r={radius} fill="none" stroke="#000000" strokeWidth={stroke} />
          {design.showWatermarks && <BubbleWatermark {...center} radius={radius} label={letter} />}
        </g>
      );
    }
  }
  return <>{nodes}</>;
}

function McqBubbles({
  block,
  stroke,
  radius,
  geometry: g,
  typography,
  decorations,
  design,
  frameLeft,
  frameRight,
  framePadBottom,
}: BlockBodyProps & { frameLeft: number; frameRight: number; framePadBottom: number }) {
  const options = block.options || "ABCD";
  const labelFamily = typography?.labelFont ? STUDIO_FONTS[typography.labelFont] : undefined;
  const labelStyle = svgTextStyle(typography?.labelStyle);
  const { captionSize } = design;
  const questionFamily = typography?.questionFont ? STUDIO_FONTS[typography.questionFont] : undefined;
  const questionSize = typography?.questionSizeMm ?? DEFAULT_QUESTION_SIZE_MM;
  const questionStyle = svgTextStyle(typography?.questionStyle);
  const startQ = block.startQ || 1;
  const endQ = block.endQ || startQ + block.rows - 1;
  const questionCount = Math.max(1, endQ - startQ + 1);
  const rowCount = Math.min(block.rows, questionCount);
  const nodes = [];
  const origin = cellOrigin(block.col0, block.row0, g);
  const cellW = columnWidth(g);
  const responseLeft = design.dividerX;
  const responseRight = design.frame ? frameRight : (options.length + 1) * cellW;
  if (decorations?.questionBands) {
    const tint = shadingPaint(decorations);
    for (const { row, count } of questionShadeRuns(startQ, rowCount)) {
      const extra = row + count === block.rows ? framePadBottom : 0;
      nodes.push(<rect key={`band-${row}`} data-question-band="" x={origin.xMm + responseLeft}
        y={origin.yMm + row * rowHeight(g)} width={responseRight - responseLeft}
        height={count * rowHeight(g) + extra} {...tint} />);
    }
  }
  const headerInset = design.answerHeaderRule !== null ? Math.min(0.35, cellW * 0.1) : 0;
  const dividerInset = headerInset && design.responseDivider ? RESPONSE_DIVIDER_MM : 0;
  for (const [label, x, width] of [
    [design.numberLabel, origin.xMm + frameLeft + headerInset, responseLeft - frameLeft - 2 * headerInset - dividerInset],
    [design.responseLabel, origin.xMm + responseLeft + headerInset, responseRight - responseLeft - 2 * headerInset],
  ] as const) {
    if (!label || width <= 0) continue;
    // Fit narrow headers horizontally, keeping the same letter height as their neighbor.
    const estimatedWidth = [...label].reduce((em, char) =>
      em + (/[ilI.,:\s]/.test(char) ? 0.33 : /[MWmw]|[^\x00-\x7F]/.test(char) ? 1 : /[A-Z]/.test(char) ? 0.8 : 0.68), 0);
    nodes.push(<text key={x} data-question-header="" {...alignedStudioText(x, width, typography?.labelAlign ?? "center")} y={origin.yMm + design.splitY}
      fontSize={design.headerSize}
      textLength={estimatedWidth * design.headerSize > width ? width : undefined} lengthAdjust="spacingAndGlyphs"
      fontFamily={labelFamily} {...labelStyle} fill="#000">{label}</text>);
  }
  let targetId = 1;
  for (let c = 0; design.showColumns && c < options.length; c++) {
    const header = cellCenter(block.col0 + 1 + c, block.row0, g);
    nodes.push(
      <text key={`oh-${c}`} data-column-label="" x={header.xMm} y={origin.yMm + design.captionY} textAnchor="middle" fontSize={captionSize} fontFamily={labelFamily} {...labelStyle} fill="#000">
        {options[c]}
      </text>
    );
  }
  for (let r = 0; r < rowCount; r++) {
    const label = cellCenter(block.col0, block.row0 + r, g);
    if (design.showRows) nodes.push(
      <text key={`q-${r}`} data-row-label="" x={label.xMm - (typography?.questionNumberOffsetMm ?? 0) - design.questionNumberShift} y={label.yMm + 0.7}
        textAnchor="middle" fontSize={questionSize} fontFamily={questionFamily} {...questionStyle} fill="#000">
        {String(startQ + r).padStart(typography?.questionNumberDigits ?? 2, "0")}
      </text>
    );
    for (let c = 0; c < options.length; c++) {
      const center = cellCenter(block.col0 + 1 + c, block.row0 + r, g);
      const id = targetId++;
      nodes.push(
        <circle
          key={`b-${r}-${c}`}
          data-target-id={id}
          cx={center.xMm}
          cy={center.yMm}
          r={radius}
          fill="none"
          stroke="#000000"
          strokeWidth={stroke}
        />,
      );
      if (design.showWatermarks) nodes.push(<BubbleWatermark key={`wm-${r}-${c}`} {...center} radius={radius} label={options[c]} />);
    }
  }
  return <>{nodes}</>;
}
