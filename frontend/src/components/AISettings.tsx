import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { TaskProgress } from "./TaskProgress";

type Provider = "chatgpt" | "claude" | "third_party";
type ProviderStatus = Partial<Record<Provider, boolean>>;
const endpoint = "/api/question-bank/import/settings";
const providers: { id: Provider; label: string }[] = [
  { id: "chatgpt", label: "ChatGPT" },
  { id: "claude", label: "Claude" },
  { id: "third_party", label: "Third-party API" },
];

export default function AISettings() {
  const [status, setStatus] = useState<ProviderStatus>();
  const [provider, setProvider] = useState<Provider>("chatgpt");
  const [key, setKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [protocol, setProtocol] = useState("chat/completions");
  const [task, setTask] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [opened, setOpened] = useState(false);

  useEffect(() => {
    if (!opened) return;
    let current = true;
    setError("");
    api.get<ProviderStatus>(endpoint).then(data => { if (current) setStatus(data); })
      .catch(cause => { if (current) setError(cause.message); });
    return () => { current = false; };
  }, [opened]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (task) return;
    setTask("Saving AI settings…"); setError(""); setMessage("");
    const credentials = provider === "third_party" ? [baseUrl, key, model, protocol] : [key];
    try {
      setStatus(await api.put<ProviderStatus>(endpoint, { provider, credentials }));
      setKey("");
      setMessage("AI configuration saved.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not save AI settings."); }
    finally { setTask(""); }
  }

  async function testConnection() {
    if (task || !status?.[provider]) return;
    setTask("Testing the saved AI connection…"); setError(""); setMessage("");
    try {
      await api.post(endpoint + "/test?provider=" + provider, {});
      setMessage("The provider accepted the saved credentials.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Connection test failed."); }
    finally { setTask(""); }
  }

  return <details className="card" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>AI Settings</summary>
    <p>Set up a provider for Question Bank. Generating a key or solution sends the selected question text, choices and question images to that provider. A connection test checks the saved credentials and sends no questions.</p>
    <form className="form-stack" onSubmit={save} autoComplete="off">
      <fieldset disabled={!!task} className="form-stack">
        <label>AI provider
          <select value={provider} onChange={event => {
            setProvider(event.target.value as Provider); setKey(""); setError(""); setMessage("");
          }}>{providers.map(item => <option key={item.id} value={item.id}>{item.label}{status?.[item.id] ? " · Configured" : ""}</option>)}</select>
        </label>
        {provider === "third_party" && <>
          <label>HTTPS API base URL<input type="url" required maxLength={1024} value={baseUrl} placeholder="https://api.example.com/v1" onChange={event => setBaseUrl(event.target.value)} /></label>
          <label>Model<input required maxLength={1024} value={model} onChange={event => setModel(event.target.value)} /></label>
          <label>API format<select value={protocol} onChange={event => setProtocol(event.target.value)}>
            <option value="chat/completions">OpenAI-compatible Chat Completions</option>
            <option value="responses">OpenAI-compatible Responses</option>
          </select></label>
        </>}
        <label>API key<input type="password" required maxLength={1024} autoComplete="new-password" spellCheck={false}
          placeholder={status?.[provider] ? "Enter a key to replace the saved configuration" : undefined}
          value={key} onChange={event => setKey(event.target.value)} /></label>
        <div className="row-actions">
          <button type="submit">Save AI settings</button>
          <button type="button" className="secondary" disabled={!status?.[provider]} onClick={() => void testConnection()}>Test saved connection</button>
        </div>
      </fieldset>
    </form>
    {task && <TaskProgress label={task} />}
    {message && <p role="status">{message}</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </details>;
}
