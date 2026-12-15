import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import PageTitle from "../components/PageTitle";
import { ScorecardDocument, type PrintSection, type Scorecard } from "./StudentScorecard";
import "./studentScorecard.css";

type BulkPayload = {
  examName?: string;
  cards: Scorecard[];
  sections?: string;
};

export default function BulkScorecardPrint() {
  const { id } = useParams();
  const [payload, setPayload] = useState<BulkPayload | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    try {
      const raw = sessionStorage.getItem("omr-bulk-scorecards");
      if (!raw) {
        setError("No bulk export payload was found. Open Bulk Export from Results again.");
        return;
      }
      const parsed = JSON.parse(raw) as BulkPayload;
      if (!parsed?.cards?.length) {
        setError("The bulk export payload is empty.");
        return;
      }
      setPayload(parsed);
    } catch {
      setError("Could not read the bulk export payload.");
    }
  }, []);

  const sections = useMemo(() => {
    if (!payload?.sections) return null;
    return new Set(
      payload.sections
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean) as PrintSection[],
    );
  }, [payload]);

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
              <button type="button" disabled={!payload?.cards?.length} onClick={() => window.print()}>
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
          <ScorecardDocument data={card} sections={sections} />
        </div>
      ))}
    </div>
  );
}
