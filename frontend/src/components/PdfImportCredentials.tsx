import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { TaskProgress } from "./TaskProgress";

type Provider = "mathpix" | "chatgpt" | "claude" | "cursor" | "third_party";
type ProviderStatus = Record<Provider, boolean>;
const endpoint = "/api/question-bank/import/settings";

export default function PdfImportCredentials() {
  const [status, setStatus] = useState<ProviderStatus>();
  const [mathpixId, setMathpixId] = useState("");
  const [mathpixKey, setMathpixKey] = useState("");
  const [openAiKey, setOpenAiKey] = useState("");
  const [claudeKey, setClaudeKey] = useState("");
  const [cursorKey, setCursorKey] = useState("");
  const [cursorRepository, setCursorRepository] = useState("");
  const [cursorRef, setCursorRef] = useState("");
  const [thirdPartyBaseUrl, setThirdPartyBaseUrl] = useState("https://api.groq.com/openai/v1");
  const [thirdPartyKey, setThirdPartyKey] = useState("");
  const [thirdPartyModel, setThirdPartyModel] = useState("llama-3.3-70b-versatile");
  const [thirdPartyApi, setThirdPartyApi] = useState("responses");
  const [saving, setSaving] = useState<Provider>();
  const [testing, setTesting] = useState<Provider>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api.get<ProviderStatus>(endpoint).then(
      result => { if (active) setStatus(result); },
      () => { if (active) setError("Could not load PDF import credential status."); },
    );
    api.get<{ repository: string; ref: string }>(endpoint + "/cursor").then(
      result => { if (active) { setCursorRepository(result.repository); setCursorRef(result.ref); } },
      () => { if (active) setError("Could not load Cursor repository settings. Reload settings before saving."); },
    );
    return () => { active = false; };
  }, []);

  async function save(event: FormEvent, provider: Provider) {
    event.preventDefault();
    if (saving) return;
    setSaving(provider);
    setMessage("");
    setError("");
    const credentials = provider === "mathpix" ? [mathpixId.trim(), mathpixKey.trim()] : provider === "chatgpt" ? [openAiKey.trim()] : provider === "claude" ? [claudeKey.trim()] : provider === "cursor" ? [cursorKey.trim(), cursorRepository.trim(), cursorRef.trim()] :
      [thirdPartyBaseUrl.trim(), thirdPartyKey.trim(), thirdPartyModel.trim(), thirdPartyApi.trim()];
    try {
      setStatus(await api.put<ProviderStatus>(endpoint, { provider, credentials }));
      if (provider === "mathpix") {
        setMathpixId("");
        setMathpixKey("");
      } else if (provider === "chatgpt") {
        setOpenAiKey("");
      } else if (provider === "claude") {
        setClaudeKey("");
      } else if (provider === "cursor") {
        setCursorKey("");
      } else {
        setThirdPartyKey("");
      }
      setMessage((provider === "mathpix" ? "Mathpix" : provider === "chatgpt" ? "ChatGPT" : provider === "claude" ? "Claude" : provider === "cursor" ? "Cursor" : "Third-party AI") + " credentials saved.");
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not save credentials. Check the values and try again.");
    } finally {
      setSaving(undefined);
    }
  }

  function configuration(provider: Provider) {
    return status ? (status[provider] ? "Configured" : "Not configured") : "Status unavailable";
  }

  async function testConnection(provider: Provider) {
    if (saving || testing) return;
    setTesting(provider); setError(""); setMessage("");
    try {
      await api.post(endpoint + "/test?provider=" + provider, {});
      setMessage((provider === "mathpix" ? "Mathpix" : provider === "chatgpt" ? "ChatGPT" : provider === "claude" ? "Claude" : provider === "cursor" ? "Cursor" : "Third-party AI") + " connection verified.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not verify the connection.");
    } finally { setTesting(undefined); }
  }

  return <section className="card" id="pdf-import-credentials" aria-labelledby="pdf-import-title">
    <h3 id="pdf-import-title">AI and PDF import credentials</h3>
    {(saving || testing || (!status && !error)) && <TaskProgress label={testing ? "Testing connection…" : saving ? "Saving credentials…" : "Loading credential status…"} />}
    <p className="muted">Credentials are used for Question Bank answer keys, solutions, and imports. To replace saved credentials, enter new values and save.</p>
    <form aria-label="Mathpix credentials" onSubmit={event => void save(event, "mathpix")}>
      <h4>Mathpix</h4>
      <p className="muted">{configuration("mathpix")}</p>
      <label>Mathpix App ID<input required maxLength={1024} value={mathpixId} onChange={e => setMathpixId(e.target.value)} autoComplete="off" /></label>
      <label>Mathpix App Key<input required maxLength={1024} type="password" value={mathpixKey} onChange={e => setMathpixKey(e.target.value)} autoComplete="new-password" /></label>
      <div className="row-actions"><button type="submit" disabled={!!saving || !!testing || !mathpixId.trim() || !mathpixKey.trim()}>Save Mathpix credentials</button>
        <button type="button" className="secondary" disabled={!!saving || !!testing || !status?.mathpix} onClick={() => void testConnection("mathpix")}>Test Mathpix connection</button></div>
    </form>
    <form aria-label="Claude credentials" onSubmit={event => void save(event, "claude")} className="compact-provider-form">
      <h4>Claude</h4><p className="muted">Use Claude for Question Bank answer keys and solutions.</p>
      <label>Anthropic API key<input required maxLength={2048} type="password" value={claudeKey} onChange={e => setClaudeKey(e.target.value)} autoComplete="new-password" /></label>
      <div className="row-actions"><button type="submit" disabled={!!saving || !!testing || !claudeKey.trim()}>Save Claude credentials</button><button type="button" className="secondary" disabled={!!saving || !!testing || !status?.claude} onClick={() => void testConnection("claude")}>Test Claude connection</button></div>
    </form>
    <form aria-label="Cursor credentials" onSubmit={event => void save(event, "cursor")} className="compact-provider-form">
      <h4>Cursor</h4><p className="muted">{configuration("cursor")}. Answer keys and solutions run as Cursor Cloud Agent jobs. A repository is optional. Jobs use your Cursor account usage allowance.</p>
      <label>Cursor API key<input required={!status?.cursor} maxLength={1024} type="password" value={cursorKey} onChange={e => setCursorKey(e.target.value)} autoComplete="new-password" /></label>
      <p className="muted">Leave the key blank to keep the saved key.</p>
      <div className="question-bank-grid">
        <label>Repository URL (optional)<input type="url" maxLength={1024} value={cursorRepository} onChange={e => setCursorRepository(e.target.value)} placeholder="https://github.com/your-org/question-bank" /></label>
        <label>Branch or commit (optional)<input maxLength={160} value={cursorRef} onChange={e => setCursorRef(e.target.value)} placeholder="Repository default" disabled={!cursorRepository.trim()} /></label>
      </div>
      <div className="row-actions"><button type="submit" disabled={!!saving || !!testing || (!cursorKey.trim() && !status?.cursor)}>Save Cursor credentials</button><button type="button" className="secondary" disabled={!!saving || !!testing || !status?.cursor} onClick={() => void testConnection("cursor")}>Test Cursor connection</button></div>
    </form>
    <form aria-label="ChatGPT credentials" onSubmit={event => void save(event, "chatgpt")}>
      <h4>ChatGPT</h4>
      <p className="muted">{configuration("chatgpt")}</p>
      <label>OpenAI API key<input required maxLength={1024} type="password" value={openAiKey} onChange={e => setOpenAiKey(e.target.value)} autoComplete="new-password" /></label>
      <div className="row-actions"><button type="submit" disabled={!!saving || !!testing || !openAiKey.trim()}>Save ChatGPT credentials</button>
        <button type="button" className="secondary" disabled={!!saving || !!testing || !status?.chatgpt} onClick={() => void testConnection("chatgpt")}>Test ChatGPT connection</button></div>
    </form>
    <form aria-label="Third-party AI credentials" onSubmit={event => void save(event, "third_party")} className="compact-provider-form">
      <h4>Third-party AI</h4>
      <p className="muted">OpenAI-compatible provider for Question Bank answer keys and solutions.</p>
      <div className="question-bank-grid">
        <label>Base URL<input required maxLength={512} value={thirdPartyBaseUrl} onChange={e => setThirdPartyBaseUrl(e.target.value)} placeholder="https://api.groq.com/openai/v1" /></label>
        <label>Model<input required maxLength={160} value={thirdPartyModel} onChange={e => setThirdPartyModel(e.target.value)} placeholder="llama-3.3-70b-versatile" /></label>
        <label>API path<input required maxLength={80} value={thirdPartyApi} onChange={e => setThirdPartyApi(e.target.value)} placeholder="responses" /></label>
      </div>
      <label>API token<input required maxLength={2048} type="password" value={thirdPartyKey} onChange={e => setThirdPartyKey(e.target.value)} autoComplete="new-password" /></label>
      <div className="row-actions"><button type="submit" disabled={!!saving || !!testing || !thirdPartyBaseUrl.trim() || !thirdPartyKey.trim() || !thirdPartyModel.trim() || !thirdPartyApi.trim()}>Save third-party AI</button>
        <button type="button" className="secondary" disabled={!!saving || !!testing || !status?.third_party} onClick={() => void testConnection("third_party")}>Test third-party connection</button></div>
    </form>
    {message && <p role="status">{message}</p>}
    {error && <p role="alert" className="error">{error}</p>}
  </section>;
}
