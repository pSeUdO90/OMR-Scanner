import { useEffect, useState } from "react";

export function useAppVersion() {
  const [version, setVersion] = useState<string | null>(null);

  useEffect(() => {
    const request = new AbortController();
    void (async () => {
      try {
        const response = await fetch("/api/branding/version", { cache: "no-store", signal: request.signal });
        if (!response.ok) return;
        const metadata = await response.json();
        if (!request.signal.aborted && typeof metadata?.version === "string" && metadata.version) {
          setVersion(metadata.version);
        }
      } catch {
        // The credit still renders if the release manifest or API is unavailable.
      }
    })();
    return () => request.abort();
  }, []);
  return version;
}

export default function BrandAttribution() {
  const version = useAppVersion();
  return (
    <span className="brand-attribution">
      <span className="brand-credit">Designed by SID</span>
      {version && <span className="brand-version" title={`App version ${version}`}>v{version}</span>}
    </span>
  );
}
