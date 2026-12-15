import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, Layout } from "../api";
import { DeleteButton } from "../components/ActionButtons";
import { useConfirm } from "../components/ConfirmProvider";
import { TaskProgress } from "../components/TaskProgress";
import OmrCanvas from "../omrStudio/OmrCanvas";
import { mappingFromDom, mappingFromGeometry } from "../omrStudio/exportMapping";
import { cloneGeometry, columnWidth, rowHeight, updateGeometrySpacing, gridBounds, moveGridTo, setGridEnd, resizeGrid, centerGrid, type GridResizeAnchor, type SheetGeometry } from "../omrStudio/geometry";
import {
  StudioBlock,
  BLOCK_TYPES,
  STUDIO_OPTION_PRESETS,
  addDigitBlock,
  applyBlockType,
  applyMcqOptions,
  applyMcqRange,
  applyStudioOptionSet,
  blockWidthCells,
  buildDefaultBlocks,
  defaultConfig,
  isBlockOffset,
  isGroupedDate,
  isMcqOptionLabels,
  isQuestionBlockGap,
  MAX_QUESTION_BLOCK_GAP_CELLS,
  spaceQuestionBlocks,
  StudioConfig,
} from "../omrStudio/layoutEngine";
import { qualitySummary, runQualityCheck } from "../omrStudio/qualityCheck";
import { buildStudioExportJson, parseStudioImportJson } from "../omrStudio/importStudioJson";
import { initialStudioState, hydrateStudioState, saveStudioDefault } from "../omrStudio/studioDefaults";
import { BAND_FILL, DEFAULT_FRAME_BOTTOM_GAP_MM, DEFAULT_SHEET_DECORATIONS, DIGIT_BOX_MIN_MM, MAX_HEADING_SPACING_MM, digitBoxHeight, frameBottomGapMm, isDigitBoxSize, isFrameBottomGap, isHeadingSpacing, isShadingTransparency, studioFramePadding, studioShadingFill, type SheetDecorations } from "../omrStudio/sheetDecorations";
import { captureSheetThumbnail } from "../omrStudio/thumbnail";
import {
  DEFAULT_LABEL_SIZE_MM,
  DEFAULT_QUESTION_SIZE_MM,
  MAX_QUESTION_OFFSET_MM,
  MIN_QUESTION_OFFSET_MM,
  STUDIO_FONT_NAMES,
  STUDIO_TEXT_ALIGNMENTS,
  STUDIO_TEXT_STYLES,
  TYPOGRAPHY_MAX_MM,
  TYPOGRAPHY_MIN_MM,
  isStudioFont,
  isStudioTextAlignment,
  isStudioTextStyle,
  isQuestionOffset,
  isStudioTextSize,
  normalizeStudioTypography,
  type StudioFont,
  type StudioTextAlignment,
  type StudioTextStyle,
  type StudioTypography,
} from "../omrStudio/typography";
import "./omrStudio.css";

const BLOCK_NAMES: Record<StudioBlock["blockType"], string> = {
  GRID_MCQ: "Answers", GRID_DIGIT: "Number grid", GRID_DATE: "Date", GRID_NAME: "Name grid",
};

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="omr-field">
      {label}
      {children}
    </label>
  );
}

function FontSelect({ value, onChange, fallback = "Default" }: {
  value?: StudioFont;
  onChange: (value?: StudioFont) => void;
  fallback?: string;
}) {
  return (
    <select value={value ?? ""} onChange={(e) => {
      const font = e.currentTarget.value;
      onChange(isStudioFont(font) ? font : undefined);
    }}>
      <option value="">{fallback}</option>
      {Object.entries(STUDIO_FONT_NAMES).map(([font, label]) => <option key={font} value={font}>{label}</option>)}
    </select>
  );
}

function StyleSelect({ value, onChange, fallback = "Default" }: {
  value?: StudioTextStyle;
  onChange: (value?: StudioTextStyle) => void;
  fallback?: string;
}) {
  return (
    <select value={value ?? ""} onChange={(e) => {
      const style = e.currentTarget.value;
      onChange(isStudioTextStyle(style) ? style : undefined);
    }}>
      <option value="">{fallback}</option>
      {Object.entries(STUDIO_TEXT_STYLES).map(([style, label]) => <option key={style} value={style}>{label}</option>)}
    </select>
  );
}

function LabelAlignmentSelect({ value, fallback, onChange }: {
  value?: StudioTextAlignment;
  fallback: string;
  onChange: (value?: StudioTextAlignment) => void;
}) {
  return <select value={value ?? ""} onChange={(e) => {
    const align = e.currentTarget.value;
    onChange(isStudioTextAlignment(align) ? align : undefined);
  }}>
    <option value="">{fallback}</option>
    {Object.entries(STUDIO_TEXT_ALIGNMENTS).map(([align, label]) => <option key={align} value={align}>{label}</option>)}
  </select>;
}

function NumericSettingInput({ value, onChange, placeholder, min = TYPOGRAPHY_MIN_MM, max = TYPOGRAPHY_MAX_MM,
  isValid = isStudioTextSize }: {
  value?: number;
  onChange: (value?: number) => void;
  placeholder: number;
  min?: number;
  max?: number | null;
  isValid?: (value: number) => boolean;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <input
      type="number"
      min={min}
      max={max ?? undefined}
      step="any"
      placeholder={String(placeholder)}
      value={draft ?? value ?? ""}
      onChange={(e) => {
        const input = e.currentTarget;
        if (input.validity.badInput) return;
        setDraft(input.value);
        if (!input.value) onChange(undefined);
        else if (isValid(input.valueAsNumber)) onChange(input.valueAsNumber);
      }}
      onBlur={() => setDraft(null)}
    />
  );
}

function BlockOptionsInput({ block, disabled, onChange }: {
  block: StudioBlock;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <input
      disabled={disabled}
      aria-label={`Options for ${block.label || block.blockId}`}
      title="Enter 1234 or unique letters A–F."
      list="studio-option-sets"
      value={draft ?? block.options ?? "ABCD"}
      aria-invalid={draft !== null && draft !== "" && !isMcqOptionLabels(draft)}
      onChange={(e) => {
        const options = e.currentTarget.value.trim().toUpperCase();
        setDraft(options);
        if (isMcqOptionLabels(options)) onChange(options);
      }}
      onBlur={() => setDraft(null)}
    />
  );
}

export default function OmrStudio() {
  const { id } = useParams();
  const navigate = useNavigate();
  const pageRef = useRef<HTMLDivElement>(null);
  const importRef = useRef<HTMLInputElement>(null);
  const documentMenu = useRef<HTMLDetailsElement>(null);
  const inspectorClose = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLElement | SVGElement | null>(null);
  const printRequest = useRef<AbortController | null>(null);
  const confirm = useConfirm();
  const editing = Boolean(id);
  const [ready, setReady] = useState(!editing);
  const [layoutId, setLayoutId] = useState<number | null>(id ? Number(id) : null);
  const [config, setConfig] = useState<StudioConfig>(() => (editing ? defaultConfig() : initialStudioState().config));
  const [geometry, setGeometry] = useState<SheetGeometry>(() => (editing ? cloneGeometry() : initialStudioState().geometry));
  const [blocks, setBlocks] = useState<StudioBlock[]>(() => {
    if (editing) return [];
    const start = initialStudioState();
    return start.blocks.length ? start.blocks : buildDefaultBlocks(start.config, start.geometry);
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showGrid, setShowGrid] = useState(true);
  const [showMarkerGuides, setShowMarkerGuides] = useState(true);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [printing, setPrinting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [printFile, setPrintFile] = useState<{ url: string; filename: string } | null>(null);
  const [qaOpen, setQaOpen] = useState(false);
  const [inUse, setInUse] = useState(false);
  const [keepBubbleGap, setKeepBubbleGap] = useState(true);
  const [moveWholeGrid, setMoveWholeGrid] = useState(false);
  const [rowResizeAnchor, setRowResizeAnchor] = useState<GridResizeAnchor>("start");
  const [columnResizeAnchor, setColumnResizeAnchor] = useState<GridResizeAnchor>("center");

  const openBlock = useCallback((blockId: string | null) => {
    if (blockId && (document.activeElement instanceof HTMLElement || document.activeElement instanceof SVGElement)
        && document.activeElement !== document.body && !document.activeElement.closest(".os-inspector")) {
      returnFocus.current = document.activeElement;
    }
    setSelectedId(blockId);
  }, []);

  const closeInspector = useCallback(() => {
    setSelectedId(null);
    if (returnFocus.current?.isConnected) returnFocus.current.focus({ preventScroll: true });
    returnFocus.current = null;
  }, []);

  useEffect(() => {
    if (selectedId) inspectorClose.current?.focus({ preventScroll: true });
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || qaOpen || document.querySelector(".modal-backdrop")) return;
      closeInspector();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [selectedId, closeInspector, qaOpen]);

  useEffect(() => {
    document.documentElement.classList.add("omr-studio-active");
    return () => document.documentElement.classList.remove("omr-studio-active");
  }, []);

  useEffect(() => {
    setPrinting(false);
    setPrintFile(null);
    return () => { printRequest.current?.abort(); printRequest.current = null; };
  }, [id]);

  useEffect(() => {
    if (printFile) return () => URL.revokeObjectURL(printFile.url);
  }, [printFile]);

  useEffect(() => {
    if (!id) {
      const start = initialStudioState();
      setLayoutId(null);
      setConfig(start.config);
      setGeometry(start.geometry);
      setBlocks(start.blocks.length ? start.blocks : buildDefaultBlocks(start.config, start.geometry));
      setSelectedId(null);
      setReady(true);
      setInUse(false);
      return;
    }
    let cancelled = false;
    setReady(false);
    api.get(`/api/layouts/${id}`).then((row) => {
      const layout = row as Layout;
      if (cancelled) return;
      if (!layout.is_studio) {
        setErr("This Layout Was Not Created In OMR Studio.");
        setReady(true);
        return;
      }
      const snapshot = hydrateStudioState(
        { optionSet: layout.options, ...layout.studio_config },
        layout.studio_geometry,
        layout.studio_blocks as StudioBlock[],
      );
      setLayoutId(layout.id);
      setInUse(Boolean(layout.in_use));
      setConfig(snapshot.config);
      setGeometry(snapshot.geometry);
      setBlocks(snapshot.blocks);
      setSelectedId(null);
      setErr("");
      setReady(true);
    }).catch((error) => {
      if (cancelled) return;
      setErr(error instanceof Error ? error.message : "Could Not Load Layout");
      setReady(true);
    });
    return () => {
      cancelled = true;
    };
  }, [id]);

  const rebuild = (next: StudioConfig, nextGeo = geometry) => {
    if (inUse) return;
    setConfig(next);
    setGeometry(nextGeo);
    setBlocks(buildDefaultBlocks(next, nextGeo));
    setSelectedId(null);
    setErr("");
    setMsg("Blocks rebuilt from the current sheet settings.");
  };

  const patchConfig = (patch: Partial<StudioConfig>) => {
    if (inUse) return;
    const next = { ...config, ...patch };
    const changed = (Object.keys(patch) as (keyof StudioConfig)[]).some((key) => next[key] !== config[key]);
    if (!changed) return;
    const optionSet = patch.optionSet;
    if (optionSet && Object.keys(patch).length === 1) {
      setConfig(next);
      setBlocks((current) => applyStudioOptionSet(current, optionSet));
      return;
    }
    setConfig(next);
  };

  const patchTypography = (patch: Partial<StudioTypography>) => {
    if (inUse) return;
    setConfig((current) => ({
      ...current,
      typography: normalizeStudioTypography({ ...current.typography, ...patch }),
    }));
  };

  const patchDecorations = (patch: SheetDecorations) => {
    if (inUse) return;
    setConfig((current) => ({ ...current, decorations: { ...current.decorations, ...patch } }));
  };

  const setQuestionBlockGap = (gap?: number) => {
    if (inUse) return;
    const spaced = gap === undefined ? blocks : spaceQuestionBlocks(blocks, gap, geometry.gridCols);
    if (!spaced) {
      setErr("That gap does not fit on the grid. Try a smaller gap or move the first question block left.");
      return;
    }
    setBlocks(spaced);
    setConfig((current) => ({ ...current, questionBlockGapCells: gap }));
    setErr("");
  };

  const patchGeometry = (patch: Partial<SheetGeometry>) => {
    if (inUse) return;
    setGeometry((current) => updateGeometrySpacing(current, patch, keepBubbleGap));
  };

  const moveWholeGridTo = useCallback((xMm: number, yMm: number) => {
    if (inUse) return;
    setGeometry(current => moveGridTo(current, xMm, yMm));
  }, [inUse]);

  const changeGridCount = (axis: "x" | "y", value: string) => {
    if (inUse || !value) return;
    const count = Math.max(8, Math.min(axis === "x" ? 60 : 80, Math.round(Number(value))));
    if (!Number.isFinite(count)) return;
    setGeometry(current => resizeGrid(current, axis === "x" ? { gridCols: count } : { gridRows: count }, axis === "x" ? columnResizeAnchor : rowResizeAnchor));
  };

  const currentMapping = () => {
    const page = pageRef.current?.querySelector("[data-omr-page='a4']");
    return page ? mappingFromDom(page, blocks, geometry) : mappingFromGeometry(blocks, geometry);
  };

  const exportJson = () => {
    const doc = buildStudioExportJson(config, geometry, blocks, currentMapping());
    const text = JSON.stringify(doc, null, 2);
    const blob = new Blob([text], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${config.title.replace(/\s+/g, "-").toLowerCase() || "omr-layout"}.json`;
    a.click();
    URL.revokeObjectURL(url);
    setMsg("JSON File Downloaded.");
  };

  const importJsonFile = async (file: File | undefined) => {
    if (!file || inUse || importing) return;
    setErr("");
    setMsg("");
    setImporting(true);
    try {
      const snapshot = parseStudioImportJson(JSON.parse(await file.text()));
      setConfig(snapshot.config);
      setGeometry(snapshot.geometry);
      setBlocks(snapshot.blocks);
      setSelectedId(null);
      setMsg(`Imported “${snapshot.config.title}” from OMR JSON.`);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could not import OMR JSON");
    } finally {
      setImporting(false);
    }
  };

  const sheetPayload = () => ({
    name: config.title,
    description: "A4 OMR Studio Layout",
    total_questions: config.questionCount,
    options: config.optionSet,
    config,
    geometry,
    blocks,
  });

  const printSheet = async () => {
    if (printRequest.current || !checkLayout()) return;
    const request = new AbortController();
    printRequest.current = request;
    setPrinting(true);
    setErr("");
    setMsg("");
    setPrintFile(null);
    const payload = sheetPayload();
    try {
      const pdf = await api.postPdf("/api/layouts/studio/blank-sheet.pdf", payload, request.signal);
      if (request.signal.aborted) return;
      const url = URL.createObjectURL(pdf);
      const slug = payload.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
      setPrintFile({ url, filename: `${slug || "omr-layout"}-a4-omr.pdf` });
      try {
        window.open(url, "_blank", "noopener");
      } catch {
        // The in-app links still work if the browser blocks the automatic preview.
      }
    } catch (error) {
      if (!request.signal.aborted) {
        setErr(error instanceof Error ? `Could not create the print PDF: ${error.message}` : "Could not create the print PDF.");
      }
    } finally {
      if (printRequest.current === request) {
        printRequest.current = null;
        setPrinting(false);
      }
    }
  };

  const saveLayout = async () => {
    if (inUse) return;
    if (!checkLayout()) return;
    setErr("");
    try {
      const svg = pageRef.current?.querySelector("[data-omr-page='a4']") as SVGSVGElement | null;
      const thumbnail_base64 = svg ? await captureSheetThumbnail(svg) : "";
      const payload = {
        ...sheetPayload(),
        mapping: currentMapping(),
        thumbnail_base64,
      };
      const saved = (
        layoutId
          ? await api.put(`/api/layouts/${layoutId}/studio`, payload)
          : await api.post("/api/layouts/studio", payload)
      ) as Layout;
      setLayoutId(saved.id);
      setMsg(`Saved “${saved.name}” To Saved Layouts.`);
      navigate("/layouts");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Could Not Save Layout");
    }
  };

  const patchBlock = useCallback((id: string, patch: Partial<StudioBlock>) => {
    if (inUse) return;
    setBlocks((current) =>
      current.map((block) => {
        if (block.id !== id) return block;
        let next = { ...block, ...patch };
        if (patch.blockType && patch.blockType !== block.blockType) {
          next = applyBlockType(block, patch.blockType, config.optionSet);
        } else if (next.blockType === "GRID_MCQ") {
          if (patch.startQ != null || patch.endQ != null) {
            next = applyMcqRange(next, next.startQ || 1, next.endQ || next.startQ || 1);
          } else if (patch.rows != null) {
            const start = Math.max(1, next.startQ || 1);
            next = applyMcqRange(next, start, start + Math.max(1, next.rows) - 1);
          } else if (patch.options != null) {
            next = applyMcqOptions(block, patch.options);
          }
        }
        return next;
      }),
    );
  }, [config.optionSet, inUse]);

  const moveBlock = useCallback(
    (id: string, col0: number, row0: number) => patchBlock(id, { col0, row0 }),
    [patchBlock],
  );

  const deleteBlock = async (block: StudioBlock) => {
    if (inUse) return;
    const ok = await confirm({
      title: "Delete",
      message: `Delete “${block.label}”? This Cannot Be Undone.`,
    });
    if (!ok) return;
    setBlocks(current => current.filter((item) => item.id !== block.id));
    if (selectedId === block.id) setSelectedId(null);
    setMsg("Block Deleted.");
  };

  const addBlock = (type: "GRID_DIGIT" | "GRID_DATE") => {
    if (inUse) return;
    const next = addDigitBlock(blocks, type === "GRID_DATE" ? "Date" : "Custom ID", geometry, type);
    const added = next.length > blocks.length ? next.at(-1) : undefined;
    if (!added) {
      setErr(type === "GRID_DATE" ? "The date block needs eight grid columns. Move another block or expand the grid."
        : "There is no room for a number block. Move another block or expand the grid.");
      return;
    }
    setBlocks(next);
    setErr("");
    openBlock(added.id);
  };

  const withMenuClosed = (action: () => void) => {
    if (documentMenu.current) documentMenu.current.open = false;
    action();
  };

  const qa = useMemo(
    () => runQualityCheck(geometry, blocks, config.questionCount, config.optionSet, config.decorations, config.typography),
    [geometry, blocks, config.questionCount, config.optionSet, config.decorations, config.typography],
  );
  const summary = qualitySummary(qa);
  const checkLayout = () => {
    if (summary.passed) return true;
    setQaOpen(true);
    setErr("Fix the layout issues shown in Quality Check before saving or printing.");
    return false;
  };
  const gapX = columnWidth(geometry) - geometry.bubbleDiameterMm;
  const gapY = rowHeight(geometry) - geometry.bubbleDiameterMm;
  const bottomGapMm = frameBottomGapMm(config.decorations);
  const framePaddingByBlock = useMemo(
    () => studioFramePadding(blocks, geometry, config.typography, config.decorations),
    [blocks, geometry, config.typography, config.decorations],
  );
  const tightFrames = blocks.flatMap(block => {
    const pad = framePaddingByBlock.get(block.id);
    return pad && pad.bottomGapMm < bottomGapMm - 1e-6
      ? [`${block.label || block.blockId} (${Number(pad.bottomGapMm.toFixed(2))} mm)`]
      : [];
  });
  const grid = gridBounds(geometry);
  const selectedBlock = blocks.find((block) => block.id === selectedId);

  if (!ready) {
    return <p className="muted">Loading Layout…</p>;
  }

  return (
    <div className="os-workspace omr-studio">
      <header className="os-toolbar no-print">
        <div className="os-title">
          <Link to="/layouts">← OMR Layouts</Link>
          <h1>A4 OMR Studio</h1>
          <p>{config.title || "Untitled layout"}</p>
        </div>
        <div className="os-actions">
          <button type="button" className="secondary os-quality" onClick={() => setQaOpen(true)}>
            <span className={summary.passed ? "os-status-dot" : "os-status-dot os-status-fail"} />
            {summary.passed ? "Quality check" : `Quality check · ${summary.fail}`}
          </button>
          <details className="os-menu" ref={documentMenu}>
            <summary>File</summary>
            <div className="os-menu-items">
              <button type="button" disabled={inUse || importing} onClick={() => withMenuClosed(() => importRef.current?.click())}>Import OMR JSON</button>
              <button type="button" onClick={() => withMenuClosed(exportJson)}>Export OMR JSON</button>
              <button type="button" disabled={inUse} onClick={() => withMenuClosed(() => {
                if (!checkLayout()) return;
                saveStudioDefault({ config, geometry, blocks });
                setMsg("Saved as the default for new layouts.");
              })}>Save as default</button>
            </div>
          </details>
          <input ref={importRef} hidden type="file" accept="application/json,.json"
            onChange={(e) => {
              importJsonFile(e.target.files?.[0]);
              e.target.value = "";
            }} />
          <button type="button" className="secondary" onClick={printSheet} disabled={printing}>
            {printing ? "Generating PDF…" : "Print sheet"}
          </button>
          <button type="button" onClick={saveLayout} disabled={inUse}>Save layout</button>
        </div>
      </header>
      {(inUse || msg || err || printFile || tightFrames.length > 0) && <div className="os-feedback no-print">
        {inUse && (
          <p className="notice">
            This layout is used by an exam. Copy it from OMR Layouts to make changes.
          </p>
        )}
        {importing && <TaskProgress label="Reading OMR JSON…" />}
        {msg && <p role="status">{msg}</p>}
        {printFile && <p role="status">
          Print PDF ready. <a href={printFile.url} target="_blank" rel="noreferrer">Open PDF</a>
          {" · "}<a href={printFile.url} download={printFile.filename}>Download PDF</a>
        </p>}
        {tightFrames.length > 0 && <p className="notice" role="status">
          Not enough room for the {bottomGapMm} mm bottom frame gap on {tightFrames.slice(0, 3).join(", ")}
          {tightFrames.length > 3 ? ` and ${tightFrames.length - 3} more` : ""}. Move blocks apart or lower the gap.
        </p>}
        {err && <p className="error" role="alert">{err}</p>}
      </div>}

      <aside className="os-sidebar no-print" id="os-settings" aria-label="Studio settings">
        <details className="os-section">
          <summary><span>Sheet</span><small>Title &amp; answers</small></summary>
          <div className="os-section-body">
        <fieldset className="omr-set" disabled={inUse}>
          <legend>Sheet</legend>
          <Field label="Title">
            <input disabled={inUse} value={config.title} onChange={(e) => setConfig({ ...config, title: e.target.value })} />
          </Field>
          <div className="omr-grid-2">
            <Field label="Questions">
              <input
                disabled={inUse}
                type="number"
                min={10}
                max={200}
                value={config.questionCount}
                onChange={(e) => patchConfig({ questionCount: Number(e.target.value) })}
              />
            </Field>
            <Field label="Question Block Gap (cells)">
              <select disabled={inUse} value={config.questionBlockGapCells ?? ""} onChange={(e) => {
                const gap = e.currentTarget.value === "" ? undefined : Number(e.currentTarget.value);
                if (gap === undefined || isQuestionBlockGap(gap)) setQuestionBlockGap(gap);
              }}>
                <option value="">Keep current spacing</option>
                {Array.from({ length: MAX_QUESTION_BLOCK_GAP_CELLS + 1 }, (_, gap) =>
                  <option key={gap} value={gap}>{gap} ({Number((gap * columnWidth(geometry)).toFixed(2))} mm)</option>)}
              </select>
            </Field>
            <Field label="Options">
              <select
                disabled={inUse}
                value={config.optionSet}
                onChange={(e) => {
                  if (isMcqOptionLabels(e.currentTarget.value)) patchConfig({ optionSet: e.currentTarget.value });
                }}
              >
                {STUDIO_OPTION_PRESETS.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                {!STUDIO_OPTION_PRESETS.some(([value]) => value === config.optionSet) &&
                  <option value={config.optionSet}>{config.optionSet} (custom)</option>}
              </select>
            </Field>
          </div>
          <p className="muted omr-hint">Options apply to all answer blocks. Select a block to change just its options.</p>
        </fieldset>

        <fieldset className="omr-set" disabled={inUse}>
          <legend>Rebuild blocks</legend>
          <div className="omr-grid-2">
            <Field label="Question Columns">
              <select value={config.questionColumns} onChange={(e) => patchConfig({ questionColumns: Number(e.target.value) })}>
                {[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </Field>
            <Field label="Roll Digits">
              <input type="number" min={4} max={12} value={config.rollCols} onChange={(e) => patchConfig({ rollCols: Number(e.target.value) })} />
            </Field>
            <Field label="Subject Digits">
              <input type="number" min={2} max={6} value={config.subjectCols} onChange={(e) => patchConfig({ subjectCols: Number(e.target.value) })} />
            </Field>
            <Field label="Series Digits">
              <input type="number" min={2} max={6} value={config.seriesCols} onChange={(e) => patchConfig({ seriesCols: Number(e.target.value) })} />
            </Field>
          </div>
          <p className="muted omr-hint">Replaces the current blocks using these settings and the sheet’s question count.</p>
          <button type="button" className="secondary" disabled={!Number.isInteger(config.questionCount) || config.questionCount < 10 || config.questionCount > 200} onClick={() => rebuild(config)}>Rebuild blocks</button>
        </fieldset>
          </div>
        </details>
        <details className="os-section">
          <summary><span>Appearance</span><small>Fonts, frames &amp; shading</small></summary>
          <div className="os-section-body">
        <fieldset className="omr-set" disabled={inUse}>
          <legend>Question numbers</legend>
          <div className="omr-grid-2">
            <Field label="Question Number Font">
              <FontSelect value={config.typography?.questionFont} onChange={(questionFont) => patchTypography({ questionFont })} />
            </Field>
            <Field label="Question Number Size (mm)">
              <NumericSettingInput value={config.typography?.questionSizeMm} placeholder={DEFAULT_QUESTION_SIZE_MM}
                onChange={(questionSizeMm) => patchTypography({ questionSizeMm })} />
            </Field>
            <Field label="Question Number Style">
              <StyleSelect value={config.typography?.questionStyle} onChange={(questionStyle) => patchTypography({ questionStyle })} />
            </Field>
            <Field label="Question Number Offset (mm)">
              <NumericSettingInput value={config.typography?.questionNumberOffsetMm} placeholder={0}
                min={MIN_QUESTION_OFFSET_MM} max={MAX_QUESTION_OFFSET_MM} isValid={isQuestionOffset}
                onChange={(questionNumberOffsetMm) => patchTypography({ questionNumberOffsetMm })} />
            </Field>
            <Field label="Question Number Digits">
              <select value={config.typography?.questionNumberDigits ?? 2}
                onChange={(e) => patchTypography({ questionNumberDigits: e.target.value === "3" ? 3 : 2 })}>
                <option value={2}>2 digits (01)</option>
                <option value={3}>3 digits (001)</option>
              </select>
            </Field>
          </div>
          <p className="muted omr-hint">A positive offset adds space before the first bubble without moving it.</p>
        </fieldset>
        <fieldset className="omr-set" disabled={inUse}>
          <legend>Printed labels</legend>
          <div className="omr-grid-2">
            <Field label="Label Font">
              <FontSelect value={config.typography?.labelFont} onChange={(labelFont) => patchTypography({ labelFont })} />
            </Field>
            <Field label="Base Label Size (mm)">
              <NumericSettingInput value={config.typography?.labelSizeMm} placeholder={DEFAULT_LABEL_SIZE_MM}
                onChange={(labelSizeMm) => patchTypography({ labelSizeMm })} />
            </Field>
            <Field label="Label Style">
              <StyleSelect value={config.typography?.labelStyle} onChange={(labelStyle) => patchTypography({ labelStyle })} />
            </Field>
            <Field label="Label Alignment">
              <LabelAlignmentSelect value={config.typography?.labelAlign} fallback="Default by label"
                onChange={(labelAlign) => patchTypography({ labelAlign })} />
            </Field>
          </div>
        </fieldset>

        <fieldset className="omr-set" disabled={inUse}>
          <legend>Frames</legend>
          <Field label="Bottom frame gap (mm)">
            <NumericSettingInput value={bottomGapMm} placeholder={DEFAULT_FRAME_BOTTOM_GAP_MM}
              min={0} max={null} isValid={isFrameBottomGap}
              onChange={(frameBottomGapMm) => patchDecorations({ frameBottomGapMm })} />
          </Field>
          <p className="muted omr-hint">Space below the last bubble row in every framed block. Clear the value to restore 1.5 mm.</p>
        </fieldset>

        <fieldset className="omr-set" disabled={inUse}>
          <legend>Shading &amp; Writing Boxes</legend>
          <div className="omr-grid-2">
            <Field label="Shading colour">
              <input type="color" value={config.decorations?.shadingColor ?? BAND_FILL}
                onChange={(e) => patchDecorations({ shadingColor: e.target.value })} />
            </Field>
            <Field label="Shading transparency (%)">
              <NumericSettingInput value={config.decorations?.shadingTransparencyPct} placeholder={0}
                min={0} max={100} isValid={isShadingTransparency}
                onChange={(shadingTransparencyPct) => patchDecorations({ shadingTransparencyPct })} />
            </Field>
          </div>
          <div className="os-shading-preview">
            <span aria-hidden="true" style={{ backgroundColor: studioShadingFill(config.decorations?.shadingColor, config.decorations?.shadingTransparencyPct) }} />
            Printed tint · 100% hides shading
          </div>
          {(!config.decorations?.questionBands || !config.decorations?.digitBands || !config.decorations?.digitBoxes) &&
          <button type="button" className="secondary" onClick={() => patchDecorations(DEFAULT_SHEET_DECORATIONS)}>
            Apply Shading &amp; Writing Boxes
          </button>}
          <label className="omr-check">
            <input type="checkbox" checked={config.decorations?.questionBands ?? false}
              onChange={(e) => patchDecorations({ questionBands: e.target.checked })} />
            Shade every other group of 5 answers
          </label>
          <label className="omr-check">
            <input type="checkbox" checked={config.decorations?.digitBands ?? false}
              onChange={(e) => patchDecorations({ digitBands: e.target.checked })} />
            Shade alternating number columns
          </label>
          <label className="omr-check">
            <input type="checkbox" checked={config.decorations?.digitBoxes ?? false}
              onChange={(e) => patchDecorations({ digitBoxes: e.target.checked })} />
            Writing boxes above number blocks
          </label>
          {config.decorations?.digitBoxes && (
            <>
              <div className="omr-grid-2">
                <Field label="Writing Box Width (mm)">
                  <NumericSettingInput value={config.decorations.digitBoxWidthMm} placeholder={columnWidth(geometry)}
                    min={DIGIT_BOX_MIN_MM} max={columnWidth(geometry)}
                    isValid={(value) => isDigitBoxSize(value) && value <= columnWidth(geometry)}
                    onChange={(digitBoxWidthMm) => patchDecorations({ digitBoxWidthMm })} />
                </Field>
                <Field label="Writing Box Height (mm)">
                  <NumericSettingInput value={config.decorations.digitBoxHeightMm} placeholder={Number(digitBoxHeight(geometry).toFixed(2))}
                    min={DIGIT_BOX_MIN_MM} max={geometry.pageHeightMm}
                    isValid={(value) => isDigitBoxSize(value) && value <= geometry.pageHeightMm}
                    onChange={(digitBoxHeightMm) => patchDecorations({ digitBoxHeightMm })} />
                </Field>
              </div>
              <p className="muted omr-hint">Clear a size to use automatic sizing. Width cannot exceed the digit-column width.</p>
            </>
          )}
        </fieldset>
          </div>
        </details>

        <details className="os-section">
          <summary><span>Page &amp; grid</span><small>Size, spacing &amp; position</small></summary>
          <div className="os-section-body">
        <fieldset className="omr-set">
          <legend>Page</legend>
          <div className="omr-grid-2">
            <Field label="Width Mm">
              <input disabled={inUse} type="number" min={50} step={0.1} value={geometry.pageWidthMm} onChange={(e) => patchGeometry({ pageWidthMm: Number(e.target.value) })} />
            </Field>
            <Field label="Height Mm">
              <input disabled={inUse} type="number" min={50} step={0.1} value={geometry.pageHeightMm} onChange={(e) => patchGeometry({ pageHeightMm: Number(e.target.value) })} />
            </Field>
            <Field label="Margin Top Mm">
              <input disabled={inUse} type="number" min={0} step={0.5} value={geometry.marginTopMm} onChange={(e) => patchGeometry({ marginTopMm: Number(e.target.value) })} />
            </Field>
            <Field label="Margin Right Mm">
              <input disabled={inUse} type="number" min={0} step={0.5} value={geometry.marginRightMm} onChange={(e) => patchGeometry({ marginRightMm: Number(e.target.value) })} />
            </Field>
            <Field label="Margin Bottom Mm">
              <input disabled={inUse} type="number" min={0} step={0.5} value={geometry.marginBottomMm} onChange={(e) => patchGeometry({ marginBottomMm: Number(e.target.value) })} />
            </Field>
            <Field label="Margin Left Mm">
              <input disabled={inUse} type="number" min={0} step={0.5} value={geometry.marginLeftMm} onChange={(e) => patchGeometry({ marginLeftMm: Number(e.target.value) })} />
            </Field>
          </div>
        </fieldset>

        <fieldset className="omr-set">
          <legend>Grid spacing &amp; size</legend>
          <div className="omr-grid-2">
            <Field label="Column Width Mm">
              <input disabled={inUse} type="number" min={2} step={0.1} value={columnWidth(geometry)} onChange={(e) => patchGeometry({ cellWidthMm: Number(e.target.value) })} />
            </Field>
            <Field label="Row Height Mm">
              <input disabled={inUse} type="number" min={2} step={0.1} value={rowHeight(geometry)} onChange={(e) => patchGeometry({ cellHeightMm: Number(e.target.value) })} />
            </Field>
            <Field label="Cols">
              <input disabled={inUse} type="number" min={8} max={60} value={geometry.gridCols} onChange={(e) => changeGridCount("x", e.target.value)} />
            </Field>
            <Field label="Rows">
              <input disabled={inUse} type="number" min={8} max={80} value={geometry.gridRows} onChange={(e) => changeGridCount("y", e.target.value)} />
            </Field>
          </div>
          <Field label="When changing Rows">
            <select disabled={inUse} value={rowResizeAnchor} onChange={e=>setRowResizeAnchor(e.target.value as GridResizeAnchor)}>
              <option value="start">Keep top — resize bottom</option>
              <option value="end">Keep bottom — resize top</option>
              <option value="center">Keep centre</option>
            </select>
          </Field>
          <Field label="When changing Cols">
            <select disabled={inUse} value={columnResizeAnchor} onChange={e=>setColumnResizeAnchor(e.target.value as GridResizeAnchor)}>
              <option value="start">Keep left — resize right</option>
              <option value="end">Keep right — resize left</option>
              <option value="center">Keep centre</option>
            </select>
          </Field>
        </fieldset>

        <fieldset className="omr-set">
          <legend>Grid position</legend>
          <div className="omr-grid-2">
            <Field label="Start X Mm (left)">
              <input disabled={inUse} type="number" min={0} max={geometry.pageWidthMm} step={0.5} value={Number(grid.xMm.toFixed(3))} onChange={e=>{if(e.target.value)moveWholeGridTo(Number(e.target.value),grid.yMm);}} />
            </Field>
            <Field label="Start Y Mm (top)">
              <input disabled={inUse} type="number" min={0} max={geometry.pageHeightMm} step={0.5} value={Number(grid.yMm.toFixed(3))} onChange={e=>{if(e.target.value)moveWholeGridTo(grid.xMm,Number(e.target.value));}} />
            </Field>
            <Field label="End X Mm (right)">
              <input disabled={inUse} type="number" min={grid.xMm+geometry.gridCols*2} max={geometry.pageWidthMm} step={0.5} value={Number(grid.endXMm.toFixed(3))} onChange={e=>{if(e.target.value)setGeometry(current=>setGridEnd(current,"x",Number(e.target.value)));}} />
            </Field>
            <Field label="End Y Mm (bottom)">
              <input disabled={inUse} type="number" min={grid.yMm+geometry.gridRows*2} max={geometry.pageHeightMm} step={0.5} value={Number(grid.endYMm.toFixed(3))} onChange={e=>{if(e.target.value)setGeometry(current=>setGridEnd(current,"y",Number(e.target.value)));}} />
            </Field>
          </div>
          <p className="muted omr-hint">Start moves the grid. End resizes it without changing its row or column count. Positions are measured from the top left.</p>
          <button type="button" className="secondary" disabled={inUse} onClick={()=>setGeometry(current=>centerGrid(current))}>Centre grid on page</button>
        </fieldset>

        <fieldset className="omr-set">
          <legend>OMR Bubble</legend>
          <div className="omr-grid-2">
            <Field label="Diameter Mm">
              <input disabled={inUse} type="number" min={1} step={0.1} value={geometry.bubbleDiameterMm} onChange={(e) => patchGeometry({ bubbleDiameterMm: Number(e.target.value) })} />
            </Field>
            <Field label="Target Gap Mm">
              <input disabled={inUse} type="number" min={0} step={0.1} value={geometry.bubbleGapMm} onChange={(e) => patchGeometry({ bubbleGapMm: Number(e.target.value) })} />
            </Field>
          </div>
          <label className="omr-check"><input type="checkbox" checked={keepBubbleGap} disabled={inUse} onChange={e => setKeepBubbleGap(e.target.checked)} /> Keep gaps when changing bubble size</label>
          <p className="muted omr-hint">Actual gaps: {gapX.toFixed(2)} mm across · {gapY.toFixed(2)} mm down. Target Gap changes both row and column spacing immediately.</p>
        </fieldset>

          </div>
        </details>
        <details className="os-section">
          <summary><span>Scan marks</span><small>Timing &amp; corners</small></summary>
          <div className="os-section-body">
        <fieldset className="omr-set">
          <legend>Timing Tracks &amp; Corner Markers</legend>
          <div className="omr-grid-2">
            <Field label="Marker Size Mm">
              <input disabled={inUse} type="number" min={2} step={0.1} value={geometry.fiducialMm} onChange={(e) => patchGeometry({ fiducialMm: Number(e.target.value) })} />
            </Field>
            <Field label="Marker Inset Mm">
              <input disabled={inUse} type="number" min={0} step={0.1} value={geometry.fiducialInsetMm} onChange={(e) => patchGeometry({ fiducialInsetMm: Number(e.target.value) })} />
            </Field>
            <Field label="Keep-Out Mm">
              <input disabled={inUse} type="number" min={0} step={0.1} value={geometry.fiducialKeepoutMm} onChange={(e) => patchGeometry({ fiducialKeepoutMm: Number(e.target.value) })} />
            </Field>
            <Field label="Track Width Mm">
              <input disabled={inUse} type="number" min={1} step={0.1} value={geometry.timingWidthMm} onChange={(e) => patchGeometry({ timingWidthMm: Number(e.target.value) })} />
            </Field>
            <Field label="Track Height Mm">
              <input disabled={inUse} type="number" min={0.5} step={0.1} value={geometry.timingHeightMm} onChange={(e) => patchGeometry({ timingHeightMm: Number(e.target.value) })} />
            </Field>
            <Field label="Extra Rows">
              <input disabled={inUse} type="number" min={0} max={20} value={geometry.extraTimingRows} onChange={(e) => patchGeometry({ extraTimingRows: Number(e.target.value) })} />
            </Field>
          </div>
          <label className="omr-check">
            <input
              type="checkbox"
              disabled={inUse}
              checked={geometry.syncTimingToBubbleRows}
              onChange={(e) => patchGeometry({ syncTimingToBubbleRows: e.target.checked })}
            />
            Sync With Horizontal Bubble Rows
          </label>
        </fieldset>
          </div>
        </details>

        <section className="os-blocks" aria-labelledby="os-blocks-title">
          <div className="os-blocks-heading"><h2 id="os-blocks-title">Blocks</h2><span>{blocks.length}</span></div>
          <div className="os-add-actions">
            <button type="button" disabled={inUse} className="secondary" onClick={() => addBlock("GRID_DIGIT")}>+ Number block</button>
            <button type="button" disabled={inUse || blocks.some(block => block.blockType === "GRID_DATE")}
              className="secondary" onClick={() => addBlock("GRID_DATE")}>+ Date block</button>
          </div>
          {blocks.length ? <ul className="os-block-list">
            {blocks.map(block => (
              <li key={block.id}>
                <button type="button" aria-pressed={block.id === selectedId} onClick={() => openBlock(block.id)}>
                  <span><strong>{block.label || block.blockId || "Untitled block"}</strong>
                    <small>{BLOCK_NAMES[block.blockType]} · {blockWidthCells(block)} × {block.rows} cells</small></span>
                  <span aria-hidden="true">›</span>
                </button>
              </li>
            ))}
          </ul> : <p className="muted">No blocks yet.</p>}
        </section>
      </aside>

      <section className="os-viewer" aria-label="Sheet preview">
        <div className="os-viewer-bar no-print">
          <div><h2>Sheet preview</h2><small>{moveWholeGrid ? "Drag the grid, or move it with the arrow keys." : "Select a block to edit it, or drag it to move it."}</small></div>
          <div className="os-view-tools">
            <a className="os-settings-jump" href="#os-settings">Settings ↓</a>
            <label className="omr-check"><input type="checkbox" checked={showGrid} onChange={(e) => setShowGrid(e.target.checked)} /> Show grid</label>
            <label className="omr-check" title="Show corner marker outlines and alignment guides across the sheet preview.">
              <input type="checkbox" checked={showMarkerGuides} onChange={(e) => setShowMarkerGuides(e.target.checked)} /> Corner guides
            </label>
            <button type="button" className="secondary" aria-pressed={moveWholeGrid} disabled={inUse}
              onClick={() => { setMoveWholeGrid(!moveWholeGrid); setSelectedId(null); }}>Move grid</button>
          </div>
        </div>
        <div className="omr-studio-stage" onClick={() => setSelectedId(null)}>
        <div className="omr-a4-frame" ref={pageRef} style={{ maxWidth: `${geometry.pageWidthMm}mm`, aspectRatio: `${geometry.pageWidthMm} / ${geometry.pageHeightMm}` }}>
          <OmrCanvas
            title={config.title}
            typography={config.typography}
            decorations={config.decorations}
            blocks={blocks}
            selectedId={selectedId}
            showGrid={showGrid}
            showMarkerGuides={showMarkerGuides}
            framePaddingByBlock={framePaddingByBlock}
            geometry={geometry}
            onSelect={openBlock}
            onMove={moveBlock}
            moveWholeGrid={moveWholeGrid && !inUse}
            onMoveGrid={moveWholeGridTo}
          />
        </div>
        </div>
      </section>

      <datalist id="studio-option-sets">
        {STUDIO_OPTION_PRESETS.map(([value]) => <option key={value} value={value} />)}
      </datalist>
      {selectedBlock && (
        <aside className="os-inspector no-print" role="dialog" aria-modal="false" aria-labelledby="os-inspector-title">
          <div className="os-inspector-heading">
            <div><small>{BLOCK_NAMES[selectedBlock.blockType]} · {inUse ? "Read only" : "Block settings"}</small>
              <h2 id="os-inspector-title">{selectedBlock.label || selectedBlock.blockId || "Untitled block"}</h2></div>
            <button type="button" className="secondary os-close" aria-label="Close block settings" ref={inspectorClose}
              onClick={closeInspector}>×</button>
          </div>
          <div className="os-inspector-body" key={selectedBlock.id}>
          <fieldset className="omr-set" disabled={inUse}>
            <legend>Block details</legend>
            <Field label="Label">
              <input value={selectedBlock.label} onChange={(e) => patchBlock(selectedBlock.id, { label: e.target.value })} />
            </Field>
            <Field label="Type">
              <select value={selectedBlock.blockType} onChange={(e) => patchBlock(selectedBlock.id, { blockType: e.target.value as StudioBlock["blockType"] })}>
                {BLOCK_TYPES.map(type => <option key={type} value={type}>{BLOCK_NAMES[type]}</option>)}
              </select>
            </Field>
            <div className="omr-grid-2">
              <Field label="Block ID">
                <input value={selectedBlock.blockId} onChange={(e) => patchBlock(selectedBlock.id, { blockId: e.target.value })} />
              </Field>
              <Field label="Data binding">
                <input value={selectedBlock.dbColumnBinding} onChange={(e) => patchBlock(selectedBlock.id, { dbColumnBinding: e.target.value })} />
              </Field>
            </div>
          </fieldset>
          {selectedBlock.blockType === "GRID_MCQ" &&
            <fieldset className="omr-set" disabled={inUse}>
              <legend>Question range</legend>
              <div className="omr-grid-2">
                <Field label="First question">
                  <input type="number" min={1} value={selectedBlock.startQ || 1}
                    onChange={(e) => patchBlock(selectedBlock.id, { startQ: Number(e.target.value) })} />
                </Field>
                <Field label="Last question">
                  <input type="number" min={1} value={selectedBlock.endQ || (selectedBlock.startQ || 1) + selectedBlock.rows - 1}
                    onChange={(e) => patchBlock(selectedBlock.id, { endQ: Number(e.target.value) })} />
                </Field>
              </div>
              <Field label="Answer options">
                <BlockOptionsInput block={selectedBlock} disabled={inUse} onChange={(options) => patchBlock(selectedBlock.id, { options })} />
              </Field>
            </fieldset>}
          <fieldset className="omr-set" disabled={inUse}>
            <legend>Position &amp; size</legend>
            <div className="omr-grid-2">
              <Field label="Start column">
                <input type="number" min={0} value={selectedBlock.col0} onChange={(e) => patchBlock(selectedBlock.id, { col0: Number(e.target.value) })} />
              </Field>
              <Field label="Start row">
                <input type="number" min={0} value={selectedBlock.row0} onChange={(e) => patchBlock(selectedBlock.id, { row0: Number(e.target.value) })} />
              </Field>
              <Field label="Block X Offset (mm)">
                <NumericSettingInput value={selectedBlock.offsetXMm} placeholder={0}
                  min={-geometry.pageWidthMm} max={geometry.pageWidthMm}
                  isValid={(value) => isBlockOffset(value) && Math.abs(value) <= geometry.pageWidthMm}
                  onChange={(offsetXMm) => patchBlock(selectedBlock.id, { offsetXMm })} />
              </Field>
              <Field label="Block Y Offset (mm)">
                <NumericSettingInput value={selectedBlock.offsetYMm} placeholder={0}
                  min={-geometry.pageHeightMm} max={geometry.pageHeightMm}
                  isValid={(value) => isBlockOffset(value) && Math.abs(value) <= geometry.pageHeightMm}
                  onChange={(offsetYMm) => patchBlock(selectedBlock.id, { offsetYMm })} />
              </Field>
              {selectedBlock.blockType !== "GRID_MCQ" && !isGroupedDate(selectedBlock) && <>
                <Field label="Width (columns)">
                  <input type="number" min={1} value={selectedBlock.cols} onChange={(e) => patchBlock(selectedBlock.id, { cols: Number(e.target.value) })} />
                </Field>
                <Field label="Height (rows)">
                  <input type="number" min={1} value={selectedBlock.rows} onChange={(e) => patchBlock(selectedBlock.id, { rows: Number(e.target.value) })} />
                </Field>
              </>}
            </div>
            {selectedBlock.blockType === "GRID_MCQ" &&
              <p className="muted omr-hint">{blockWidthCells(selectedBlock)} columns × {selectedBlock.rows} rows, set by the options and question range.</p>}
            {selectedBlock.blockType === "GRID_DATE" && (isGroupedDate(selectedBlock)
              ? <p className="muted omr-hint">DD / MM / YY uses six digit columns and two gaps.</p>
              : <button type="button" className="secondary"
                  onClick={() => patchBlock(selectedBlock.id, applyBlockType(selectedBlock, "GRID_DATE"))}>
                  Use DD/MM/YY with gaps
                </button>)}
          </fieldset>
          <fieldset className="omr-set" disabled={inUse}>
            <legend>Frame &amp; printed labels</legend>
            <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.frame === true}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, frame: e.target.checked } })} />
              Rectangular frame
            </label>
            <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showHeading !== false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showHeading: e.target.checked } })} />
              Show block heading
            </label>
            {selectedBlock.blockType === "GRID_MCQ" && <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showAnswerHeader !== false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showAnswerHeader: e.target.checked } })} />
              Show answer header area
            </label>}
            {selectedBlock.blockType === "GRID_MCQ" &&
              <p className="muted omr-hint">Hides the built-in headers and option labels. Use Show block heading to hide a custom heading.</p>}
            <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showColumnLabels !== false}
                disabled={selectedBlock.blockType === "GRID_MCQ" && selectedBlock.presentation?.showAnswerHeader === false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showColumnLabels: e.target.checked } })} />
              {selectedBlock.blockType === "GRID_MCQ" ? "Show option labels above bubbles" : "Show labels above columns"}
            </label>
            {selectedBlock.blockType === "GRID_MCQ" && <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showResponseHeaders !== false}
                disabled={selectedBlock.presentation?.showAnswerHeader === false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showResponseHeaders: e.target.checked } })} />
              Show Q.No. / Response headers
            </label>}
            {(selectedBlock.blockType === "GRID_NAME" || selectedBlock.blockType === "GRID_MCQ") && <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showRowLabels !== false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showRowLabels: e.target.checked } })} />
              {selectedBlock.blockType === "GRID_MCQ" ? "Show question numbers" : "Show row letters"}
            </label>}
            <label className="omr-check">
              <input type="checkbox" checked={selectedBlock.presentation?.showWatermarks !== false}
                onChange={(e) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, showWatermarks: e.target.checked } })} />
              Show watermarks inside bubbles
            </label>
            <Field label="Extra Heading Spacing (mm)">
              <NumericSettingInput value={selectedBlock.presentation?.headingSpacingMm} placeholder={0}
                min={0} max={MAX_HEADING_SPACING_MM} isValid={isHeadingSpacing}
                onChange={(headingSpacingMm) => patchBlock(selectedBlock.id, { presentation: { ...selectedBlock.presentation, headingSpacingMm } })} />
            </Field>
            <p className="muted omr-hint">Adds space below the heading without moving any bubbles.</p>
          </fieldset>
          <fieldset className="omr-set" disabled={inUse}>
            <legend>Heading typography</legend>
            <div className="omr-grid-2">
              <Field label="Heading Font">
                <FontSelect value={selectedBlock.labelFont} fallback="Inherit sheet font"
                  onChange={(labelFont) => patchBlock(selectedBlock.id, { labelFont })} />
              </Field>
              <Field label="Heading Size (mm)">
                <NumericSettingInput value={selectedBlock.labelSizeMm} placeholder={config.typography?.labelSizeMm ?? DEFAULT_LABEL_SIZE_MM}
                  onChange={(labelSizeMm) => patchBlock(selectedBlock.id, { labelSizeMm })} />
              </Field>
              <Field label="Heading Style">
                <StyleSelect value={selectedBlock.labelStyle} fallback="Inherit sheet style"
                  onChange={(labelStyle) => patchBlock(selectedBlock.id, { labelStyle })} />
              </Field>
              <Field label="Heading Alignment">
                <LabelAlignmentSelect value={selectedBlock.labelAlign} fallback="Inherit sheet alignment"
                  onChange={(labelAlign) => patchBlock(selectedBlock.id, { labelAlign })} />
              </Field>
            </div>
          </fieldset>
          </div>
          {!inUse && <div className="os-inspector-footer">
            <DeleteButton onClick={() => deleteBlock(selectedBlock)}>Delete block</DeleteButton>
            <button type="button" className="secondary" onClick={closeInspector}>Done</button>
          </div>}
        </aside>
      )}

      {qaOpen && (
        <div className="modal-backdrop" onClick={() => setQaOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>Quality Check</h3>
            <p className="muted">
              {summary.passed ? "Ready To Save." : "Fix Failures Before Printing."}
              {" "}{summary.ok} Ok · {summary.warn} Warn · {summary.fail} Fail
            </p>
            <ul className="qa-list">
              {qa.map((item, index) => (
                <li key={`${item.code}-${index}`} className={`qa-${item.level}`}>
                  {item.level.toUpperCase()}: {item.message}
                </li>
              ))}
            </ul>
            <button type="button" className="secondary" onClick={() => setQaOpen(false)}>Close</button>
          </div>
        </div>
      )}
    </div>
  );
}
