import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import PageTitle from "../components/PageTitle";
import "./sync.css";

const components = [
  { id: "exams", label: "Exams", description: "Exam details, question ranges and teacher allotments." },
  { id: "syllabus", label: "Syllabus", description: "Chapters, topics and subtopics from active syllabuses." },
  { id: "teachers", label: "Teachers", description: "Teacher logins, passwords and subject permissions." },
] as const;
type Component = typeof components[number]["id"];
type Counts = { exams?: number; syllabi?: number; concepts?: number; teachers?: number };
type PullStatus = {
  enabled: boolean; interval_seconds: number; running: boolean; pending: number;
  last_result: { at: string; applied: number } | null; last_error: string | null;
};

function syncSummary(result: Counts) {
  const counts = [];
  if (result.exams !== undefined) counts.push(`${result.exams} ${result.exams === 1 ? "exam" : "exams"}`);
  if (result.syllabi !== undefined) counts.push(`${result.syllabi} ${result.syllabi === 1 ? "syllabus" : "syllabuses"} (${result.concepts} concepts)`);
  if (result.teachers !== undefined) counts.push(`${result.teachers} teacher ${result.teachers === 1 ? "account" : "accounts"}`);
  return counts.length ? `Synced ${new Intl.ListFormat("en").format(counts)}.` : "Sync complete.";
}

export default function Sync() {
  const [url, setUrl] = useState(""), [secret, setSecret] = useState("");
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [autoPull, setAutoPull] = useState(true);
  const [pullStatus, setPullStatus] = useState<PullStatus | null>(null);
  const [pullError, setPullError] = useState("");
  const [busy, setBusy] = useState<"sync" | "save" | "pull" | null>(null);
  const [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [selected, setSelected] = useState<Component[]>(() => components.map(c => c.id));

  useEffect(() => {
    let cancelled = false;
    api.get<{ url: string; configured: boolean; auto_pull: boolean }>("/api/online-tagging/config")
      .then(c => { if (!cancelled) { setUrl(c.url); setConfigured(c.configured); setAutoPull(c.auto_pull); } })
      .catch(e => { if (!cancelled) { setConfigured(false); setError(e.message); } });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    let active = true;
    const check = () => api.get<PullStatus>("/api/online-tagging/pull/status")
      .then(status => { if (active) { setPullStatus(status); setPullError(""); } })
      .catch(() => { if (active) setPullError("Could not check the online pull status."); });
    void check();
    const timer = window.setInterval(() => void check(), 10000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  async function pull() {
    setBusy("pull"); setPullError("");
    try { await api.post("/api/online-tagging/pull", {}); }
    catch (e) { setPullError(e instanceof Error ? e.message : "Could not pull online tags."); }
    finally {
      try { setPullStatus(await api.get<PullStatus>("/api/online-tagging/pull/status")); }
      catch { /* The regular status check will retry. */ }
      setBusy(null);
    }
  }

  async function push() {
    if (busy || !configured || !selected.length) return;
    setBusy("sync"); setError(""); setNotice("");
    try {
      const result = await api.post<Counts>("/api/online-tagging/sync", { components: selected });
      setNotice(syncSummary(result));
      window.dispatchEvent(new Event("omr-online-synced"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sync failed");
    } finally { setBusy(null); }
  }

  return <>
    <PageTitle icon="settings" subtitle="Send catalog changes to Hostinger and bring teacher tags back into GVOMR."
      actions={<Link className="btn secondary" to="/settings">Back to Settings</Link>}>Sync</PageTitle>
    <section className="card tagging-sync">
      <h3>Online question tagging</h3>
      <p>Only the selected categories are updated. Student records, results and existing online tags are not changed.</p>
      <p className="muted">{configured === null ? "Checking connection…" : configured ? "Connection configured" : "Set up the connection below to enable sync."}</p>
      <fieldset className="tagging-sync-options" disabled={busy !== null}>
        <legend>What to sync</legend>
        {components.map(({ id, label, description }) => <label key={id}>
          <input type="checkbox" checked={selected.includes(id)} onChange={e => {
            const checked = e.target.checked;
            setSelected(current => checked ? [...current, id] : current.filter(item => item !== id));
          }} />
          <span><strong>{label}</strong><small>{description}</small></span>
        </label>)}
      </fieldset>
      <div className="row-actions">
        <button type="button" aria-busy={busy === "sync"} disabled={busy !== null || !configured || !selected.length}
          onClick={() => void push()}>{busy === "sync" ? "Syncing…" : "Sync selected"}</button>
        <a href="https://omr.jeeneetprep.in" target="_blank" rel="noreferrer">Open online form</a>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      <details className="tagging-sync-connection">
        <summary>Connection settings</summary>
        <form onSubmit={async e => {
          e.preventDefault(); setBusy("save"); setError(""); setNotice("");
          try {
            await api.put("/api/online-tagging/config", { url, publish_secret: secret, auto_pull: autoPull });
            setSecret(""); setConfigured(true); setNotice("Online connection saved.");
            void api.get<PullStatus>("/api/online-tagging/pull/status").then(setPullStatus).catch(() => {});
          } catch (e) {
            setError(e instanceof Error ? e.message : "Could not save the connection");
          } finally { setBusy(null); }
        }}>
          <div className="row">
            <label>Hostinger publishing URL<input type="url" required value={url} maxLength={500}
              disabled={busy !== null || configured === null} onChange={e => setUrl(e.target.value)}
              placeholder="https://omr.jeeneetprep.in/publish.php" /></label>
            <label>Private publishing secret<input type="password" value={secret} autoComplete="new-password"
              disabled={busy !== null || configured === null} onChange={e => setSecret(e.target.value)}
              placeholder={configured ? "Leave blank to keep saved secret" : "At least 32 characters"}
              minLength={32} maxLength={200} required={!configured} /></label>
          </div>
          <label className="inline-check"><input type="checkbox" checked={autoPull}
            disabled={busy !== null || configured === null} onChange={e => setAutoPull(e.target.checked)} />
            Pull online teacher tags automatically on this computer</label>
          <button disabled={busy !== null || configured === null}>{busy === "save" ? "Saving…" : "Save online connection"}</button>
        </form>
      </details>
    </section>
    <section className="card tagging-sync">
      <h3>Bring teacher tags into GVOMR</h3>
      <p>{!configured ? "Save the online connection to enable pulling tags."
        : pullStatus?.enabled ? `Checks Hostinger every ${pullStatus.interval_seconds / 60} minutes while the GVOMR server is running.`
          : pullStatus ? "Automatic pulls are paused on this computer." : "Checking automatic pull status…"}</p>
      <p className="muted">New tags fill unmapped questions. Existing mappings and suggested syllabus entries are reviewed on the exam’s Syllabus mapping tab.</p>
      {pullStatus?.last_result && <p>Last successful check: {new Date(pullStatus.last_result.at).toLocaleString()} · {pullStatus.last_result.applied} question(s) imported</p>}
      {!!pullStatus?.pending && <p><Link to="/exams">{pullStatus.pending} question(s) awaiting review across exams</Link></p>}
      {(pullError || pullStatus?.last_error) && <p className="error" role="alert">{pullError || pullStatus?.last_error}</p>}
      <div className="row-actions"><button type="button" disabled={!configured || busy !== null || pullStatus?.running}
        onClick={() => void pull()}>{busy === "pull" || pullStatus?.running ? "Pulling tags…" : "Pull online tags now"}</button></div>
    </section>
  </>;
}
