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
type Site = "production" | "test";
type Busy = "sync" | "save" | "pull" | null;
const siteUrls: Record<Site, string> = {
  production: "https://omr.jeeneetprep.in",
  test: "https://omrtest.jeeneetprep.in",
};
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
  const [site, setSite] = useState<Site>(() => sessionStorage.getItem("omr-tagging-site") === "test" ? "test" : "production");
  const [busy, setBusy] = useState<Busy>(null);
  return <>
    <PageTitle icon="settings" subtitle="Send catalog changes to Hostinger and bring teacher tags back into GVOMR."
      actions={<Link className="btn secondary" to="/settings">Back to Settings</Link>}>Sync</PageTitle>
    <section className="card tagging-sync">
      <label>Online tagging subdomain<select value={site} disabled={busy !== null} onChange={event => {
        const next = event.target.value as Site;
        sessionStorage.setItem("omr-tagging-site", next);
        setSite(next);
      }}>
        <option value="production">Live — omr.jeeneetprep.in</option>
        <option value="test">Test — omrtest.jeeneetprep.in</option>
      </select></label>
      {site === "test" && <p role="status">Test mode: changes go only to the test website. The live automatic pull continues as configured.</p>}
    </section>
    <SyncSite key={site} site={site} busy={busy} setBusy={setBusy} />
  </>;
}

function SyncSite({site, busy, setBusy}: {site: Site; busy: Busy; setBusy: (busy: Busy) => void}) {
  const test = site === "test";
  const endpoint = `/api/online-tagging${test ? "/test" : ""}`;
  const url = `${siteUrls[site]}/publish.php`;
  const [secret, setSecret] = useState("");
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [autoPull, setAutoPull] = useState(true);
  const [pullStatus, setPullStatus] = useState<PullStatus | null>(null);
  const [pullError, setPullError] = useState("");
  const [testResult, setTestResult] = useState<{records: number; tagged: number; suggestions: number} | null>(null);
  const [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [selected, setSelected] = useState<Component[]>(() => test ? [] : components.map(c => c.id));

  useEffect(() => {
    let cancelled = false;
    api.get<{ url: string; configured: boolean; auto_pull: boolean }>(`${endpoint}/config`)
      .then(c => { if (!cancelled) { setConfigured(c.url === url && c.configured); setAutoPull(c.auto_pull); } })
      .catch(e => { if (!cancelled) { setConfigured(false); setError(e.message); } });
    return () => { cancelled = true; };
  }, [endpoint, url]);

  useEffect(() => {
    if (test) return;
    let active = true;
    const check = () => api.get<PullStatus>("/api/online-tagging/pull/status")
      .then(status => { if (active) setPullStatus(status); })
      .catch(() => { if (active) setPullError("Could not check the online pull status."); });
    void check();
    const timer = window.setInterval(() => void check(), 10000);
    return () => { active = false; window.clearInterval(timer); };
  }, [test]);

  async function pull() {
    setBusy("pull"); setPullError("");
    try {
      if (test) {
        setTestResult(null);
        setTestResult(await api.post(`${endpoint}/preview`, {}));
      } else {
        await api.post("/api/online-tagging/pull", {});
      }
    }
    catch (e) { setPullError(e instanceof Error ? e.message : "Could not pull online tags."); }
    finally {
      if (!test) {
        try { setPullStatus(await api.get<PullStatus>("/api/online-tagging/pull/status")); }
        catch { /* The regular status check will retry. */ }
      }
      setBusy(null);
    }
  }

  async function push() {
    if (busy || !configured || !selected.length) return;
    setBusy("sync"); setError(""); setNotice("");
    try {
      const result = await api.post<Counts>(`${endpoint}/sync`, { components: selected });
      setNotice(syncSummary(result));
      if (!test) window.dispatchEvent(new Event("omr-online-synced"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sync failed");
    } finally { setBusy(null); }
  }

  return <>
    <section className="card tagging-sync">
      <h3>{test ? "Test website" : "Live website"}</h3>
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
        <a href={siteUrls[site]} target="_blank" rel="noreferrer">Open {test ? "test" : "live"} form</a>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      <details className="tagging-sync-connection">
        <summary>Connection settings</summary>
        <form onSubmit={async e => {
          e.preventDefault(); setBusy("save"); setError(""); setNotice("");
          try {
            await api.put(`${endpoint}/config`, { url, publish_secret: secret, auto_pull: test ? false : autoPull });
            setSecret(""); setConfigured(true); setNotice("Online connection saved.");
            if (!test) void api.get<PullStatus>("/api/online-tagging/pull/status").then(setPullStatus).catch(() => {});
          } catch (e) {
            setError(e instanceof Error ? e.message : "Could not save the connection");
          } finally { setBusy(null); }
        }}>
          <div className="row">
            <label>Hostinger publishing URL<input type="url" readOnly value={url} /></label>
            <label>Private publishing secret<input type="password" value={secret} autoComplete="new-password"
              disabled={busy !== null || configured === null} onChange={e => setSecret(e.target.value)}
              placeholder={configured ? "Leave blank to keep saved secret" : "At least 32 characters"}
              minLength={32} maxLength={200} required={!configured} /></label>
          </div>
          {!test && <label className="inline-check"><input type="checkbox" checked={autoPull}
            disabled={busy !== null || configured === null} onChange={e => setAutoPull(e.target.checked)} />
            Pull online teacher tags automatically on this computer</label>}
          <button disabled={busy !== null || configured === null}>{busy === "save" ? "Saving…" : "Save online connection"}</button>
        </form>
      </details>
    </section>
    <section className="card tagging-sync">
      <h3>{test ? "Preview test tags" : "Bring teacher tags into GVOMR"}</h3>
      {test ? <>
        <p>Fetches tags from the test site without changing GVOMR mappings.</p>
        {testResult && <p role="status">{testResult.tagged} tagged question(s) and {testResult.suggestions} suggestion(s) across {testResult.records} test exam/syllabus record(s).</p>}
      </> : <>
      <p>{!configured ? "Save the online connection to enable pulling tags."
        : pullStatus?.enabled ? `Checks Hostinger every ${pullStatus.interval_seconds / 60} minutes while the GVOMR server is running.`
          : pullStatus ? "Automatic pulls are paused on this computer." : "Checking automatic pull status…"}</p>
      <p className="muted">New tags fill unmapped questions. Existing mappings and suggested syllabus entries are reviewed on the exam’s Syllabus mapping tab.</p>
      {pullStatus?.last_result && <p>Last successful check: {new Date(pullStatus.last_result.at).toLocaleString()} · {pullStatus.last_result.applied} question(s) imported</p>}
      {!!pullStatus?.pending && <p><Link to="/exams">{pullStatus.pending} question(s) awaiting review across exams</Link></p>}
      </>}
      {(pullError || pullStatus?.last_error) && <p className="error" role="alert">{pullError || pullStatus?.last_error}</p>}
      <div className="row-actions"><button type="button" disabled={!configured || busy !== null || pullStatus?.running}
        onClick={() => void pull()}>{busy === "pull" || pullStatus?.running ? "Pulling tags…" : test ? "Preview test tags" : "Pull online tags now"}</button></div>
    </section>
  </>;
}
