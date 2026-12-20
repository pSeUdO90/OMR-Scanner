import { useEffect, useState } from "react";
import { api } from "../api";
import PageTitle from "../components/PageTitle";

type Entry = {
  id: number;
  subject: string;
  topic: string;
  intervention: string;
  guidance: string;
  source: string;
  status: string;
  duplicate_of: number | null;
};

type ExportPacket = { version: number; topics: { topic: string }[]; prompt: string };

export default function GuidanceLibrary() {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [status, setStatus] = useState("pending");
  const [topic, setTopic] = useState("");
  const [subject, setSubject] = useState("Physics");
  const [packet, setPacket] = useState<ExportPacket | null>(null);
  const [importText, setImportText] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  function load(next = status) {
    api
      .get<{ entries: Entry[] }>(`/api/analytics/guidance?status=${encodeURIComponent(next)}`)
      .then((payload) => setEntries(payload.entries))
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load guidance."));
  }

  useEffect(() => {
    load(status);
  }, [status]);

  async function exportTopic() {
    setError("");
    setNote("");
    try {
      const result = await api.post<ExportPacket>("/api/analytics/guidance/export", {
        subject,
        topic: topic || "Topic",
        chapter: "",
        category: "",
        use_ollama: false,
      });
      setPacket(result);
      setNote("Copy the prompt into ChatGPT. The packet has no student name or roll number.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not export.");
    }
  }

  async function importPacket() {
    setError("");
    setNote("");
    try {
      const payload = JSON.parse(importText) as Record<string, unknown>;
      const result = await api.post<{ created: Entry[]; duplicate_ids: number[]; published: boolean }>(
        "/api/analytics/guidance/import",
        { payload },
      );
      setNote(
        `${result.created.length} row(s) queued as pending. ${result.duplicate_ids.length} duplicate(s). Nothing is published until you approve it.`,
      );
      setStatus("pending");
      load("pending");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import was not valid JSON or failed the schema.");
    }
  }

  async function decide(id: number, action: "approve" | "reject") {
    setError("");
    try {
      await api.post(`/api/analytics/guidance/${id}/${action}`, {});
      setNote(action === "approve" ? "Approved. The next student PDF can reuse it." : "Rejected. It will not be printed.");
      load(status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update that entry.");
    }
  }

  return (
    <>
      <PageTitle icon="reports" subtitle="Approved guidance is reused. Pending ChatGPT or Ollama text stays out of published reports.">
        Guidance Library
      </PageTitle>
      {error && <p className="error" role="alert">{error}</p>}
      {note && <p role="status">{note}</p>}
      <div className="card exam-form">
        <div className="row">
          <label>
            Subject
            <input value={subject} onChange={(event) => setSubject(event.target.value)} />
          </label>
          <label>
            Topic
            <input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="Aldol Condensation" />
          </label>
        </div>
        <div className="row-actions">
          <button type="button" onClick={() => void exportTopic()}>
            Export ChatGPT prompt
          </button>
        </div>
        {packet && (
          <textarea readOnly rows={8} value={`${packet.prompt}\n\n${JSON.stringify(packet, null, 2)}`} />
        )}
        <label>
          Import JSON
          <textarea rows={6} value={importText} onChange={(event) => setImportText(event.target.value)} placeholder='{"version":1,"source":"chatgpt","entries":[...]}' />
        </label>
        <div className="row-actions">
          <button type="button" className="secondary" onClick={() => void importPacket()}>
            Import for review
          </button>
        </div>
      </div>
      <div className="row-actions">
        {["pending", "approved", "rejected"].map((item) => (
          <button key={item} type="button" className={item === status ? "" : "secondary"} onClick={() => setStatus(item)}>
            {item}
          </button>
        ))}
      </div>
      <table className="analytics-table">
        <thead>
          <tr>
            <th>Topic</th>
            <th>Intervention</th>
            <th>Guidance</th>
            <th>Source</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {!entries.length && (
            <tr>
              <td colSpan={5}>No {status} entries.</td>
            </tr>
          )}
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td>
                {entry.subject} | {entry.topic}
                {entry.duplicate_of ? " · duplicate" : ""}
              </td>
              <td>{entry.intervention}</td>
              <td>{entry.guidance}</td>
              <td>{entry.source}</td>
              <td>
                {entry.status === "pending" && (
                  <>
                    <button type="button" onClick={() => void decide(entry.id, "approve")}>Approve</button>
                    <button type="button" className="secondary" onClick={() => void decide(entry.id, "reject")}>Reject</button>
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
