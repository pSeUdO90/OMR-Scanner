import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Layout } from "../api";
import PageTitle from "../components/PageTitle";

type Imported = { id: number; project: Record<string, unknown>; in_use: boolean };

export default function PdfLayoutImport() {
  const { id } = useParams();
  const navigate = useNavigate();
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef(crypto.randomUUID());
  const loaded = useRef<Imported | null>(null);
  const saving = useRef(false);
  const [error, setError] = useState("");
  const sendInit = () => frame.current?.contentWindow?.postMessage({ type: "omr:init", channel: channel.current, ...loaded.current }, window.location.origin);
  useEffect(() => {
    let cancelled = false;
    loaded.current = null;
    if (id) api.get<Imported>(`/api/layouts/${id}/pdf-project`).then(value => {
      if (!cancelled) { loaded.current = value; sendInit(); }
    }).catch(e => { if (!cancelled) setError(e instanceof Error ? e.message : "Could not open this PDF layout"); });
    return () => { cancelled = true; };
  }, [id]);
  useEffect(() => {
    const receive = async (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow || !event.data || event.data.channel !== channel.current) return;
      if (event.data.type === "omr:ready") { sendInit(); return; }
      if (event.data.type !== "omr:save" || saving.current) return;
      saving.current = true; setError("");
      try {
        const body = { project: event.data.project };
        const result = id && !loaded.current?.in_use
          ? await api.put<Layout>(`/api/layouts/${id}/pdf`, body)
          : await api.post<Layout>("/api/layouts/pdf", body);
        frame.current?.contentWindow?.postMessage({ type: "omr:save-result", channel: channel.current, ok: true, name: result.name }, window.location.origin);
        if (!id || loaded.current?.in_use) navigate(`/layouts/pdf-import/${result.id}`, { replace: true });
      } catch (e) {
        const message = e instanceof Error ? e.message : "The layout could not be saved";
        setError(message);
        frame.current?.contentWindow?.postMessage({ type: "omr:save-result", channel: channel.current, ok: false, error: message }, window.location.origin);
      } finally { saving.current = false; }
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [id, navigate]);
  return <>
    <p className="muted"><Link to="/layouts">OMR layouts</Link></p>
    <PageTitle icon="layouts" subtitle="Upload a blank PDF, review its measured bubbles and save an editable OMR layout.">{id ? "Edit imported PDF layout" : "Import layout from PDF"}</PageTitle>
    {error && <p role="alert" className="error">{error}</p>}
    <iframe ref={frame} title="PDF OMR Layout Editor" src={`/layout-lab/index.html?embedded=1&channel=${channel.current}`}
      onLoad={sendInit} style={{ width: "100%", height: "max(850px, calc(100vh - 180px))", border: "1px solid #dce6e7", borderRadius: 10, background: "white" }} />
  </>;
}
