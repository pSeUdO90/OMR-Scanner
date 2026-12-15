import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import PageTitle from "../components/PageTitle";
import { ScorecardDocument, scorecardPdfTitle, type PrintSection, type Scorecard } from "./StudentScorecard";
import "./studentScorecard.css";

export const BULK_SCORECARD_STORAGE_KEY = "omr-bulk-scorecards";

type BulkPayload = {
  examId?: string;
  examName?: string;
  cards: Scorecard[];
  sections?: string;
};

function parseSheetIds(raw: string | null): number[] {
  if (!raw) return [];
  return raw
    .split(",")
    .map((part) => Number(part.trim()))
    .filter((id) => Number.isInteger(id) && id > 0);
}

function readStoredPayload(examId?: string, sheetIds?: number[]): BulkPayload | null {
  try {
    const raw = localStorage.getItem(BULK_SCORECARD_STORAGE_KEY) ?? sessionStorage.getItem(BULK_SCORECARD_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as BulkPayload;
    if (!parsed?.cards?.length) return null;
    if (examId && parsed.examId && parsed.examId !== examId) return null;
    if (sheetIds?.length) {
      const have = new Set(parsed.cards.map((card) => card.sheet_id));
      if (!sheetIds.every((id) => have.has(id))) return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export default function BulkScorecardPrint() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const [payload, setPayload] = useState<BulkPayload | null>(null);
  const [error, setError] = useState("");

  const sheetsParam = searchParams.get("sheets") || "";
  const sectionFlags = searchParams.get("sections") || undefined;
  const sheetIds = useMemo(() => parseSheetIds(sheetsParam), [sheetsParam]);

  useEffect(() => {
    let active = true;
    const stored = readStoredPayload(id, sheetIds.length ? sheetIds : undefined);
    if (stored) {
      setPayload({
        ...stored,
        sections: sectionFlags || stored.sections,
      });
      setError("");
      return () => {
        active = false;
      };
    }

    if (!id || !sheetIds.length) {
      setError("No bulk export payload was found. Open Bulk Export from Results again.");
      return;
    }

    setError("");
    setPayload(null);
    void (async () => {
      try {
        const cards: Scorecard[] = [];
        for (const sheetId of sheetIds) {
          cards.push(await api.get<Scorecard>(`/api/exams/${id}/scorecards/${sheetId}`));
        }
        if (!active) return;
        const next: BulkPayload = {
          examId: id,
          examName: cards[0]?.exam?.name,
          cards,
          sections: sectionFlags,
        };
        localStorage.setItem(BULK_SCORECARD_STORAGE_KEY, JSON.stringify(next));
        setPayload(next);
      } catch (failure) {
        if (!active) return;
        setError(failure instanceof Error ? failure.message : "Could not load scorecards for bulk export.");
      }
    })();

    return () => {
      active = false;
    };
  }, [id, sheetsParam, sectionFlags, sheetIds]);

  const sections = useMemo(() => {
    const flags = payload?.sections || sectionFlags;
    if (!flags) return null;
    return new Set(
      flags
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean) as PrintSection[],
    );
  }, [payload, sectionFlags]);

  const pdfTitle = useMemo(() => {
    if (!payload?.cards.length) return "";
    if (payload.cards.length === 1) return scorecardPdfTitle(payload.cards[0].student);
    const exam = (payload.examName || "").replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();
    return exam || "Bulk Scorecards";
  }, [payload]);

  useEffect(() => {
    if (!pdfTitle) return;
    const previousTitle = document.title;
    document.title = pdfTitle;
    return () => {
      document.title = previousTitle;
    };
  }, [pdfTitle]);

  function handlePrint() {
    if (!payload?.cards.length) return;
    if (pdfTitle) document.title = pdfTitle;
    document.querySelectorAll<HTMLDetailsElement>(".student-scorecard-document details").forEach((el) => {
      el.open = true;
    });
    window.setTimeout(() => window.print(), 150);
  }

  return (
    <div className="student-scorecard-page bulk-scorecard-print">
      <div className="no-print">
        <PageTitle
          icon="results"
          actions={
            <>
              {id && (
                <Link className="btn secondary" to={`/exams/${id}/results`}>
                  Back To Results
                </Link>
              )}
              <button type="button" disabled={!payload?.cards?.length} onClick={handlePrint}>
                Print / Save PDF
              </button>
            </>
          }
        >
          Bulk Scorecard Export{payload?.examName ? ` — ${payload.examName}` : ""}
        </PageTitle>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!error && !payload && <p role="status">Preparing bulk print…</p>}
        {payload && (
          <p className="muted">
            {payload.cards.length} scorecard{payload.cards.length === 1 ? "" : "s"} ready. Use the browser print dialog to
            save as PDF.
          </p>
        )}
      </div>
      {payload?.cards.map((card, index) => (
        <div className="bulk-scorecard-sheet" key={card.sheet_id || index}>
          <ScorecardDocument data={card} sections={sections} expandAll />
        </div>
      ))}
    </div>
  );
}
